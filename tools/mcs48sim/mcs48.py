# SPDX-License-Identifier: MPL-2.0
"""mcs48: a small MCS-48 (Intel 8048 family) core for tests of the reliaBIOS Odyssey2 image.

Written from the public instruction set (Intel's MCS-48 user manual, the one-page instruction card, and the machine cycle counts both give).
It is not an emulator for games: no console hardware lives here. Memory and I/O are supplied by a bus object, so a test builds a tiny
machine around the image and checks registers, internal RAM and the ordered I/O writes of one routine.

Modelled: the 12-bit program counter with the memory-bank flip-flop (SEL MB0/MB1), both register banks, the 8-level stack in internal RAM at
8..23, the PSW, the 8-bit timer/event counter with its 32-cycle prescaler, the timer flag, both interrupt sources (vector 3 external,
vector 7 timer), P1 and P2 as quasi-bidirectional latches, the BUS port, the 8243 expander ports P4-P7 (through the bus object), T0 and T1.
Not modelled: external program memory timing, the 8041 (UPI-41) instructions, ENT0 CLK output, power-down.

Documented behaviours the model follows (public: MCS-48 user manual; the Odyssey2 programming guide for the interrupt/bank rule):
- a conditional jump or a MOVP/JMPP uses the page of the byte that follows the opcode (so a jump at the last bytes of a page lands in the next page);
- JMP and CALL take bit 11 of the target from the memory-bank flip-flop; RET/RETR restore the full 12-bit PC from the stack;
- an interrupt service routine runs in bank 0 (SEL MB1 is ignored while one runs) and RETR restores the previous bank;
- CALL stores PC and PSW<7:4> on the stack; RET restores only PC, RETR restores PSW<7:4> too, and clears the interrupt-in-service state;
- the timer counts one per 32 machine cycles, the counter one per falling edge of T1 (`t1_pulse(0)` after a high level), and either sets the timer
  flag and raises the timer interrupt when it rolls over from 0FFh to 0.

The bus object supplies: prog(addr) -> int (all of the 4 KiB program space, internal ROM and cartridge), xread(addr) / xwrite(addr, value)
(MOVX, 8-bit address), port_in(n, latch) -> int for P1 and P2 (the pin level; a plain bus returns `latch`), port_out(n, value),
bus_in() / bus_out(value), exp_in(n) / exp_out(n, value) for P4-P7, t0() / t1() test pins, and `int_pin` as an attribute (True = INT asserted, low).
`DefaultBus` is a ready 4 KiB machine with 256 bytes of external RAM, and a list `log` of every I/O write in order.
"""
from __future__ import annotations

from typing import Callable, List, Optional, Tuple

C_, AC_, F0_, BS_ = 0x80, 0x40, 0x20, 0x10


class DefaultBus:
    """A 4 KiB program space (`rom`), 256 bytes of external RAM, plain ports, and an ordered log of writes: ("p1", v), ("p2", v), ("bus", v), ("x", addr, v)."""

    def __init__(self, rom: bytes = b"", size: int = 4096):
        self.rom = bytearray(size)
        self.rom[:len(rom)] = rom
        self.xram = bytearray(256)
        self.log: List[tuple] = []
        self.int_pin = False
        self.t0_pin = False
        self.t1_pin = False
        self.bus_value = 0xFF
        self.exp = {4: 0x0F, 5: 0x0F, 6: 0x0F, 7: 0x0F}

    def prog(self, addr: int) -> int: return self.rom[addr & (len(self.rom) - 1)]
    def xread(self, addr: int) -> int: return self.xram[addr & 0xFF]

    def xwrite(self, addr: int, value: int) -> None:
        self.xram[addr & 0xFF] = value
        self.log.append(("x", addr & 0xFF, value))

    def port_in(self, n: int, latch: int) -> int: return latch
    def port_out(self, n: int, value: int) -> None: self.log.append(("p%d" % n, value))
    def bus_in(self) -> int: return self.bus_value

    def bus_out(self, value: int) -> None:
        self.bus_value = value
        self.log.append(("bus", value))

    def exp_in(self, n: int) -> int: return self.exp[n]

    def exp_out(self, n: int, value: int) -> None:
        self.exp[n] = value & 0x0F
        self.log.append(("p%d" % n, value & 0x0F))

    def t0(self) -> bool: return self.t0_pin
    def t1(self) -> bool: return self.t1_pin


class CPU:
    def __init__(self, bus):
        self.bus = bus
        self.reset()

    def reset(self) -> None:
        """The hardware reset state: PC 0, stack pointer 0, bank 0 registers, interrupts and the timer off, P1 and P2 and BUS high."""
        self.a = 0
        self.pc = 0
        self.c = self.ac = self.f0 = self.f1 = False
        self.bs = 0          # register bank select (PSW bit 4)
        self.sp = 0          # PSW bits 0-2
        self.mb = 0          # memory bank flip-flop (PC bit 11 of the next JMP/CALL)
        self.iram = bytearray(64)
        self.t = 0
        self.tf = False
        self.prescale = 0
        self.timer_on = False
        self.counter_on = False
        self.en_i = False
        self.en_tcnti = False
        self.in_irq = False
        self.irq_saved_mb: Optional[int] = None
        self.tcnt_pending = False
        self.p1 = 0xFF
        self.p2 = 0xFF
        self.buslatch = 0xFF
        self.cycles = 0
        self.executed = 0
        self._t1_last = False

    # --- registers -----------------------------------------------------------------------------------------------------
    def reg_addr(self, n: int) -> int: return (24 if self.bs else 0) + (n & 7)
    def reg(self, n: int) -> int: return self.iram[self.reg_addr(n)]

    def set_reg(self, n: int, v: int) -> None: self.iram[self.reg_addr(n)] = v & 0xFF

    @property
    def psw(self) -> int:
        return (C_ if self.c else 0) | (AC_ if self.ac else 0) | (F0_ if self.f0 else 0) | (BS_ if self.bs else 0) | 0x08 | self.sp

    def set_psw(self, v: int) -> None:
        self.c, self.ac, self.f0 = bool(v & C_), bool(v & AC_), bool(v & F0_)
        self.bs = 1 if v & BS_ else 0
        self.sp = v & 7

    # --- fetch, stack ----------------------------------------------------------------------------------------------------
    def fetch(self) -> int:
        v = self.bus.prog(self.pc)
        self.pc = (self.pc + 1) & 0xFFF
        return v

    def push(self) -> None:
        a = 8 + 2 * self.sp
        self.iram[a] = self.pc & 0xFF
        self.iram[a + 1] = ((self.pc >> 8) & 0x0F) | (self.psw & 0xF0)
        self.sp = (self.sp + 1) & 7

    def pop(self, restore_psw: bool) -> None:
        self.sp = (self.sp - 1) & 7
        a = 8 + 2 * self.sp
        lo, hi = self.iram[a], self.iram[a + 1]
        self.pc = ((hi & 0x0F) << 8) | lo
        if restore_psw:
            self.c, self.ac, self.f0 = bool(hi & C_), bool(hi & AC_), bool(hi & F0_)
            self.bs = 1 if hi & BS_ else 0

    # --- timer, interrupts ------------------------------------------------------------------------------------------------
    def _count(self) -> None:
        self.t = (self.t + 1) & 0xFF
        if self.t == 0:
            self.tf = True
            self.tcnt_pending = True

    def t1_pulse(self, level: bool) -> None:
        """Feed the T1 pin level: in counter mode a high-to-low edge counts."""
        if self.counter_on and self._t1_last and not level:
            self._count()
        self._t1_last = level

    def _advance(self, n: int) -> None:
        self.cycles += n
        if self.timer_on:
            self.prescale += n
            while self.prescale >= 32:
                self.prescale -= 32
                self._count()

    def _interrupt(self) -> bool:
        if self.in_irq:
            return False
        vec = None
        if self.en_i and self.bus.int_pin:
            vec = 3
        elif self.en_tcnti and self.tcnt_pending:
            vec = 7
            self.tcnt_pending = False
        if vec is None:
            return False
        self.push()
        self.irq_saved_mb = self.mb
        self.mb = 0
        self.in_irq = True
        self.pc = vec
        self._advance(2)
        return True

    # --- one instruction ---------------------------------------------------------------------------------------------------
    def step(self) -> int:
        """Executes one instruction (or takes one interrupt) and returns the machine cycles it took."""
        before = self.cycles
        if self._interrupt():
            return self.cycles - before
        op = self.fetch()
        n = self._exec(op)
        self.executed += 1
        self._advance(n)
        return n

    def run(self, max_steps: int, until: Optional[Callable[["CPU"], bool]] = None) -> int:
        """Steps until `until(cpu)` is true or max_steps instructions ran; returns the steps taken."""
        for i in range(max_steps):
            if until and until(self):
                return i
            self.step()
        return max_steps

    def _target(self, offset: int) -> int:
        return (offset & 0xFF) | (self.pc & 0xF00)

    def _jcond(self, cond: bool) -> int:
        operand_page = (self.pc & 0xF00)
        lo = self.fetch()
        if cond:
            self.pc = operand_page | lo
        return 2

    def _add(self, v: int, carry_in: int) -> None:
        s = self.a + v + carry_in
        self.ac = ((self.a & 0xF) + (v & 0xF) + carry_in) > 0xF
        self.c = s > 0xFF
        self.a = s & 0xFF

    def _port_read(self, n: int) -> int:
        return self.bus.port_in(n, self.p1 if n == 1 else self.p2) & 0xFF

    def _exec(self, op: int) -> int:
        hi, lo = op >> 4, op & 0x0F
        r = op & 7
        ri = op & 1
        # --- JMP (aaa0 0100) and CALL (aaa1 0100): 11-bit target, bit 11 from the memory-bank flip-flop ---
        if lo == 0x4:
            addr = ((op & 0xE0) << 3) | self.fetch() | (self.mb << 11)
            if hi & 1:
                self.push()
            self.pc = addr
            return 2
        # --- JBn (bbb1 0010): jump if accumulator bit n set ---
        if lo == 0x2 and hi & 1:
            return self._jcond(bool(self.a & (1 << (hi >> 1))))
        if op == 0x00: return 1
        if op == 0x03: self._add(self.fetch(), 0); return 2
        if op == 0x13: self._add(self.fetch(), 1 if self.c else 0); return 2
        if op == 0x23: self.a = self.fetch(); return 2
        if op == 0x43: self.a |= self.fetch(); return 2
        if op == 0x53: self.a &= self.fetch(); return 2
        if op == 0xD3: self.a ^= self.fetch(); return 2
        if op == 0x02: self.bus.bus_out(self.a); self.buslatch = self.a; return 2
        if op == 0x08: self.a = self.bus.bus_in() & 0xFF; return 2   # INS A,BUS
        if op == 0x09: self.a = self._port_read(1); return 2        # IN A,P1
        if op == 0x0A: self.a = self._port_read(2); return 2        # IN A,P2
        if op == 0x39: self.p1 = self.a; self.bus.port_out(1, self.p1); return 2
        if op == 0x3A: self.p2 = self.a; self.bus.port_out(2, self.p2); return 2
        if op == 0x88: v = self.buslatch | self.fetch(); self.buslatch = v; self.bus.bus_out(v); return 2
        if op == 0x89: self.p1 |= self.fetch(); self.bus.port_out(1, self.p1); return 2
        if op == 0x8A: self.p2 |= self.fetch(); self.bus.port_out(2, self.p2); return 2
        if op == 0x98: v = self.buslatch & self.fetch(); self.buslatch = v; self.bus.bus_out(v); return 2
        if op == 0x99: self.p1 &= self.fetch(); self.bus.port_out(1, self.p1); return 2
        if op == 0x9A: self.p2 &= self.fetch(); self.bus.port_out(2, self.p2); return 2
        if op & 0xFC == 0x0C: self.a = self.bus.exp_in(4 + (op & 3)) & 0x0F; return 2        # MOVD A,Pp
        if op & 0xFC == 0x3C: self.bus.exp_out(4 + (op & 3), self.a & 0x0F); return 2        # MOVD Pp,A
        if op & 0xFC == 0x8C: self.bus.exp_out(4 + (op & 3), self.bus.exp_in(4 + (op & 3)) | (self.a & 0x0F)); return 2   # ORLD
        if op & 0xFC == 0x9C: self.bus.exp_out(4 + (op & 3), self.bus.exp_in(4 + (op & 3)) & (self.a & 0x0F)); return 2  # ANLD
        # --- accumulator and flag singles ---
        if op == 0x07: self.a = (self.a - 1) & 0xFF; return 1
        if op == 0x17: self.a = (self.a + 1) & 0xFF; return 1
        if op == 0x27: self.a = 0; return 1
        if op == 0x37: self.a ^= 0xFF; return 1
        if op == 0x47: self.a = ((self.a << 4) | (self.a >> 4)) & 0xFF; return 1
        if op == 0x57: self._da(); return 1
        if op == 0x67: cin = self.c; self.c = bool(self.a & 1); self.a = (self.a >> 1) | (0x80 if cin else 0); return 1
        if op == 0x77: self.a = ((self.a >> 1) | (self.a << 7)) & 0xFF; return 1
        if op == 0xE7: self.a = ((self.a << 1) | (self.a >> 7)) & 0xFF; return 1
        if op == 0xF7: cin = self.c; self.c = bool(self.a & 0x80); self.a = ((self.a << 1) | (1 if cin else 0)) & 0xFF; return 1
        if op == 0x97: self.c = False; return 1
        if op == 0xA7: self.c = not self.c; return 1
        if op == 0x85: self.f0 = False; return 1
        if op == 0x95: self.f0 = not self.f0; return 1
        if op == 0xA5: self.f1 = False; return 1
        if op == 0xB5: self.f1 = not self.f1; return 1
        if op == 0x05: self.en_i = True; return 1
        if op == 0x15: self.en_i = False; return 1
        if op == 0x25: self.en_tcnti = True; return 1
        if op == 0x35: self.en_tcnti = False; self.tcnt_pending = False; return 1
        if op == 0x75: return 1                       # ENT0 CLK
        if op == 0x42: self.a = self.t; return 1
        if op == 0x62: self.t = self.a; self.prescale = 0; return 1
        if op == 0x55: self.timer_on, self.counter_on = True, False; self.prescale = 0; return 1
        if op == 0x45: self.counter_on, self.timer_on = True, False; return 1
        if op == 0x65: self.timer_on = self.counter_on = False; return 1
        if op == 0xC7: self.a = self.psw; return 1
        if op == 0xD7: self.set_psw(self.a); return 1
        if op == 0xC5: self.bs = 0; return 1
        if op == 0xD5: self.bs = 1; return 1
        if op == 0xE5:                                # SEL MB0 (E5) / SEL MB1 (F5)
            if not self.in_irq: self.mb = 0
            return 1
        if op == 0xF5:
            if not self.in_irq: self.mb = 1
            return 1
        if op == 0x83: self.pop(False); return 2
        if op == 0x93:
            self.pop(True)
            self.in_irq = False
            if self.irq_saved_mb is not None: self.mb = self.irq_saved_mb
            return 2
        if op == 0xA3: self.a = self.bus.prog((self.pc & 0xF00) | self.a); return 2
        if op == 0xE3: self.a = self.bus.prog(0x300 | self.a); return 2
        if op == 0xB3:
            page = self.pc & 0xF00
            self.pc = page | self.bus.prog(page | self.a)
            return 2
        # --- conditional jumps on flags and pins ---
        cond = {0xF6: lambda: self.c, 0xE6: lambda: not self.c, 0xC6: lambda: self.a == 0, 0x96: lambda: self.a != 0,
                0xB6: lambda: self.f0, 0x76: lambda: self.f1, 0x26: lambda: not self.bus.t0(), 0x36: lambda: self.bus.t0(),
                0x46: lambda: not self.bus.t1(), 0x56: lambda: self.bus.t1(), 0x86: lambda: not self.bus.int_pin}
        if op in cond:
            return self._jcond(bool(cond[op]()))
        if op == 0x16:                                # JTF
            v = self.tf
            self.tf = False
            return self._jcond(v)
        # --- register and memory arithmetic: row pattern with 4 forms (#n above), @r (r=0/1), Rr ---
        if op & 0xF8 == 0x68: self._add(self.reg(r), 0); return 1                    # ADD A,Rr
        if op & 0xFE == 0x60: self._add(self.iram[self.reg(ri) & 0x3F], 0); return 1  # ADD A,@Rr
        if op & 0xF8 == 0x78: self._add(self.reg(r), 1 if self.c else 0); return 1
        if op & 0xFE == 0x70: self._add(self.iram[self.reg(ri) & 0x3F], 1 if self.c else 0); return 1
        if op & 0xF8 == 0x58: self.a &= self.reg(r); return 1
        if op & 0xFE == 0x50: self.a &= self.iram[self.reg(ri) & 0x3F]; return 1
        if op & 0xF8 == 0x48: self.a |= self.reg(r); return 1
        if op & 0xFE == 0x40: self.a |= self.iram[self.reg(ri) & 0x3F]; return 1
        if op & 0xF8 == 0xD8: self.a ^= self.reg(r); return 1
        if op & 0xFE == 0xD0: self.a ^= self.iram[self.reg(ri) & 0x3F]; return 1
        if op & 0xF8 == 0x18: self.set_reg(r, self.reg(r) + 1); return 1             # INC Rr
        if op & 0xFE == 0x10: a = self.reg(ri) & 0x3F; self.iram[a] = (self.iram[a] + 1) & 0xFF; return 1
        if op & 0xF8 == 0xC8: self.set_reg(r, self.reg(r) - 1); return 1             # DEC Rr
        if op & 0xF8 == 0xF8: self.a = self.reg(r); return 1                         # MOV A,Rr
        if op & 0xF8 == 0xA8: self.set_reg(r, self.a); return 1                      # MOV Rr,A
        if op & 0xFE == 0xF0: self.a = self.iram[self.reg(ri) & 0x3F]; return 1       # MOV A,@Rr
        if op & 0xFE == 0xA0: self.iram[self.reg(ri) & 0x3F] = self.a; return 1       # MOV @Rr,A
        if op & 0xF8 == 0xB8: self.set_reg(r, self.fetch()); return 2                # MOV Rr,#n
        if op & 0xFE == 0xB0: self.iram[self.reg(ri) & 0x3F] = self.fetch(); return 2  # MOV @Rr,#n
        if op & 0xF8 == 0x28: v = self.reg(r); self.set_reg(r, self.a); self.a = v; return 1   # XCH A,Rr
        if op & 0xFE == 0x20:
            a = self.reg(ri) & 0x3F
            self.a, self.iram[a] = self.iram[a], self.a
            return 1
        if op & 0xFE == 0x30:                         # XCHD A,@Rr
            a = self.reg(ri) & 0x3F
            m = self.iram[a]
            self.iram[a] = (m & 0xF0) | (self.a & 0x0F)
            self.a = (self.a & 0xF0) | (m & 0x0F)
            return 1
        if op & 0xFE == 0x80: self.a = self.bus.xread(self.reg(ri)) & 0xFF; return 2   # MOVX A,@Rr
        if op & 0xFE == 0x90: self.bus.xwrite(self.reg(ri), self.a); return 2           # MOVX @Rr,A
        if op & 0xF8 == 0xE8:                         # DJNZ Rr,l
            v = (self.reg(r) - 1) & 0xFF
            self.set_reg(r, v)
            return self._jcond(v != 0)
        raise NotImplementedError("opcode %02X at %03X" % (op, (self.pc - 1) & 0xFFF))

    def _da(self) -> None:
        a = self.a
        if (a & 0x0F) > 9 or self.ac:
            a += 6
            if a > 0xFF:
                self.c = True
        if (a >> 4) > 9 or self.c:
            a += 0x60
            if a > 0xFF:
                self.c = True
        self.a = a & 0xFF
