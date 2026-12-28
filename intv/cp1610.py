# SPDX-License-Identifier: MPL-2.0
"""A CP1610 interpreter for the unit tests of the Executive's call entries: the documented instruction set, cycle counts as the pinned FreeIntv core charges them (frame interrupts come from the caller: machine.py), no peripherals.

`call` runs one Executive routine the way the call test cart's stub does (`jsr r5`, inline data, a slide of NOPs, `j` back) and returns the registers, flags, memory and cycles.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Sequence

EXEC_BASE = 0x1000
STUB = 0x5900
RETURNED = 0x5400
SLIDE = 64          # words between the stub's jsr and its jump back (testcarts/intv/layout.inc STUB_INLINE_LEN)
NOP = 0x034
STACK = 0x0F00
NARROW = range(0x0100, 0x01FE)  # the 8-bit cells: the scratch RAM, and the sound chip's registers at $01F0 to $01FD


class Fault(Exception):
    pass


class CPU:
    def __init__(self, mem: Dict[int, int]):
        self.mem = mem
        self.r = [0] * 8
        self.s = self.z = self.o = self.c = 0
        self.cycles = 0
        self.sdbd = False
        self.ie = False             # EIS / DIS
        self.interruptible = False  # the last instruction can be followed by an interrupt

    def interrupt(self) -> None:
        """The frame interrupt: the return address goes on the stack and execution continues at $1004."""
        self.write(self.r[6], self.r[7])
        self.r[6] = (self.r[6] + 1) & 0xFFFF
        self.r[7] = EXEC_BASE + 4
        self.cycles += 12

    def read(self, a: int) -> int:
        return self.mem.get(a & 0xFFFF, 0)

    def write(self, a: int, v: int) -> None:
        a &= 0xFFFF
        if EXEC_BASE <= a < 0x2000:
            return
        self.mem[a] = v & (0xFF if a in NARROW else 0xFFFF)

    def fetch(self) -> int:
        v = self.read(self.r[7])
        self.r[7] = (self.r[7] + 1) & 0xFFFF
        return v

    def sz(self, v: int) -> int:
        v &= 0xFFFF
        self.s, self.z = v >> 15, int(v == 0)
        return v

    def add(self, a: int, b: int, carry: int = 0) -> int:
        t = a + b + carry
        v = self.sz(t)
        self.c = t >> 16
        self.o = int((~(a ^ b) & (a ^ v) & 0x8000) != 0)
        return v

    def sub(self, a: int, b: int) -> int:
        return self.add(a, b ^ 0xFFFF, 1)

    def step(self) -> None:
        op = self.fetch() & 0x3FF
        sdbd, self.sdbd = self.sdbd, False
        d = op & 7
        # MVO, the shifts, SDBD and the flag instructions cannot be interrupted
        self.interruptible = not (0x240 <= op < 0x280 or 0x040 <= op < 0x080 or op in (1, 2, 3, 5, 6, 7))
        if op >= 0x240:
            self._memory(op, sdbd)
        elif op >= 0x200:
            self._branch(op)
        elif op >= 0x080:
            self._regreg(op)
        elif op >= 0x040:
            self._shift(op)
        elif op >= 0x008:
            self._single(op, d)
        elif op == 1:
            self.sdbd = True
            self.cycles += 5
        elif op == 4:
            a, b = self.fetch(), self.fetch()
            if a & 3:                       # JE and JSRE (1) enable interrupts, JD and JSRD (2) disable them
                self.ie = a & 3 == 1
            if (a >> 8) & 3 != 3:
                self.r[4 + ((a >> 8) & 3)] = self.r[7]
            self.r[7] = (((a >> 2) & 0x3F) << 10) | (b & 0x3FF)
            self.cycles += 13
        elif op in (2, 3, 5, 6, 7):
            if op in (2, 3):
                self.ie = op == 2
            elif op == 6:
                self.c = 0
            elif op == 7:
                self.c = 1
            self.cycles += 4
        else:
            raise Fault("HLT at $%04X" % (self.r[7] - 1))

    def _single(self, op: int, d: int) -> None:
        kind = op >> 3
        cost = 6
        if kind <= 5:
            v = self.r[d]
            if kind == 1:
                self.r[d] = self.sz(v + 1)
            elif kind == 2:
                self.r[d] = self.sz(v - 1)
            elif kind == 3:
                self.r[d] = self.sz(v ^ 0xFFFF)
            elif kind == 4:
                self.r[d] = self.add(0, v ^ 0xFFFF, 1)
            else:
                self.r[d] = self.add(v, 0, self.c)
            if d >= 6:
                cost = 7
        elif kind == 6:
            if d < 4:
                f = (self.s << 7) | (self.z << 6) | (self.o << 5) | (self.c << 4)
                self.r[d] = f | (f << 8)
        else:
            v = self.r[d]
            self.s, self.z, self.o, self.c = (v >> 7) & 1, (v >> 6) & 1, (v >> 5) & 1, (v >> 4) & 1
        self.cycles += cost

    def _shift(self, op: int) -> None:
        kind, two, d = (op >> 3) & 7, (op >> 2) & 1, op & 3
        n = 2 if two else 1
        v = self.r[d]
        if kind == 0:       # SWAP: the double form copies the low byte into both halves
            v = (v & 0xFF) * 0x101 if two else ((v << 8) | (v >> 8)) & 0xFFFF
        elif kind == 1:
            v = (v << n) & 0xFFFF
        elif kind in (2, 3):
            fill = 0
            if kind == 2:   # RLC: the old carry (and overflow) come in at the bottom
                fill = (self.c << 1) | self.o if two else self.c
            self.c = v >> 15
            if two:
                self.o = (v >> 14) & 1
            v = ((v << n) | fill) & 0xFFFF
        else:
            top = v >> 15
            fill = 0
            if kind in (5, 7):
                fill = (0xFFFF << (16 - n)) & 0xFFFF if top else 0
            elif kind == 6:
                fill = ((self.o << 15) | (self.c << 14)) if two else (self.c << 15)
            if kind in (6, 7):
                self.c = v & 1
                if two:
                    self.o = (v >> 1) & 1
            v = (v >> n) | fill
        self.r[d] = v
        self.z = int(v == 0)
        self.s = (v >> 15) if kind in (1, 2, 3) else (v >> 7) & 1
        self.cycles += 8 if two else 6

    def _regreg(self, op: int) -> None:
        kind, a, d = op >> 6, self.r[(op >> 3) & 7], op & 7
        if kind == 2:
            self.r[d] = self.sz(a)
        elif kind == 3:
            self.r[d] = self.add(self.r[d], a)
        elif kind == 4:
            self.r[d] = self.sub(self.r[d], a)
        elif kind == 5:
            self.sub(self.r[d], a)
        elif kind == 6:
            self.r[d] = self.sz(self.r[d] & a)
        else:
            self.r[d] = self.sz(self.r[d] ^ a)
        self.cycles += 7 if d >= 6 and kind != 5 else 6

    def _branch(self, op: int) -> None:
        off = self.fetch()
        lt = self.s ^ self.o
        cond = (True, self.c, self.o, not self.s, self.z, lt, self.z or lt, self.c ^ self.s)[op & 7]
        taken = bool(cond) != bool(op & 8)
        if op & 0x10:
            raise Fault("external branch")
        if taken:
            self.r[7] = (self.r[7] - off - 1 if op & 0x20 else self.r[7] + off) & 0xFFFF
        self.cycles += 9 if taken else 7

    def _memory(self, op: int, sdbd: bool) -> None:
        kind, m, d = op >> 6, (op >> 3) & 7, op & 7
        if kind == 9:       # MVO
            v = self.r[d]
            if m == 0:
                a, cost = self.fetch(), 11
            else:
                a, cost = self.r[m], 9
                if m >= 4:
                    self.r[m] = (self.r[m] + 1) & 0xFFFF
            self.write(a, v)
            self.cycles += cost
            return
        if m == 0:
            v, cost = self.read(self.fetch()), 10
        else:
            if m == 6:
                cost = 12 if d == 7 else 11
            elif m == 7:
                cost = (9 if kind == 10 else 10) if sdbd else (8 if kind == 10 else 9)
            else:
                cost = 10 if sdbd else 8

            def one() -> int:
                if m == 6:
                    self.r[6] = (self.r[6] - 1) & 0xFFFF
                    return self.read(self.r[6])
                x = self.read(self.r[m])
                if m >= 4:
                    self.r[m] = (self.r[m] + 1) & 0xFFFF
                return x
            v = one()
            if sdbd:
                v = (v & 0xFF) | ((one() & 0xFF) << 8)
        if kind == 10:
            self.r[d] = v
        elif kind == 11:
            self.r[d] = self.add(self.r[d], v)
        elif kind == 12:
            self.r[d] = self.sub(self.r[d], v)
        elif kind == 13:
            self.sub(self.r[d], v)
        elif kind == 14:
            self.r[d] = self.sz(self.r[d] & v)
        else:
            self.r[d] = self.sz(self.r[d] ^ v)
        self.cycles += cost


@dataclass
class Result:
    r: Sequence[int]
    flags: str          # the set ones of "SZOC"
    mem: Dict[int, int]
    cycles: int
    ie: bool = False    # interrupts enabled on return (the call starts with them off)

    def cells(self, addr: int, n: int):
        return [self.mem.get(addr + i, 0) for i in range(n)]


def jsr_r5(target: int):
    return [0x004, 0x100 | ((target >> 10) << 2), target & 0x3FF]


def call(image: bytes, target: int, regs: Sequence[int] = (), mem: Dict[int, int] | None = None, flags: int = 0, inline: Sequence[int] = (), limit: int = 200000) -> Result:
    """Call `target` with R0.. from `regs`; `flags` is S Z O C as four bits; `inline` follows the call. Cycles run from the jsr to the arrival back."""
    m = {EXEC_BASE + i: (image[2 * i] << 8) | image[2 * i + 1] for i in range(len(image) // 2)}
    slide = list(inline) + [NOP] * (SLIDE - len(inline))
    for i, w in enumerate(jsr_r5(target) + slide + [0x004, 0x300 | ((RETURNED >> 10) << 2), RETURNED & 0x3FF]):
        m[STUB + i] = w
    m.update(mem or {})
    cpu = CPU(m)
    cpu.r[: len(regs)] = list(regs)
    cpu.r[6], cpu.r[7] = STACK, STUB
    cpu.s, cpu.z, cpu.o, cpu.c = (flags >> 3) & 1, (flags >> 2) & 1, (flags >> 1) & 1, flags & 1
    while cpu.r[7] != RETURNED:
        cpu.step()
        if cpu.cycles > limit:
            raise Fault("no return from $%04X" % target)
    names = "".join(n for n, f in zip("SZOC", (cpu.s, cpu.z, cpu.o, cpu.c)) if f)
    return Result(tuple(cpu.r[:7]), names, cpu.mem, cpu.cycles, cpu.ie)
