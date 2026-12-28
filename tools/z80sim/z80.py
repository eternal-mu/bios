# SPDX-License-Identifier: MPL-2.0
"""z80: a small Z80 core for candidate-only tests of the reliaBIOS Z80 images.

Written from the public instruction set (opcode map and documented flag rules), with documented T-state counts. It is not an
emulator for games: it runs the subset of instructions the reliaBIOS images use and raises NotImplementedError on any other opcode,
so a test fails loudly when an image starts using one. Undocumented flags (bits 3 and 5) are not modelled. No interrupt mode other
than 1; of the shadow set only the swaps (EX AF,AF' and EXX). IX and IY are supported through the DD and FD prefixes (the documented forms only: loads, INC/DEC,
ADD, PUSH/POP, JP (IX), LD SP,IX, EX (SP),IX and the (IX+d) memory forms; the undocumented IXH/IXL halves and DDCB/FDCB raise).

Memory and ports are supplied by a bus object with read(addr) -> int, write(addr, value), port_in(port) -> int, port_out(port, value),
and `t` (the T-state counter, advanced by the CPU). The CPU asks the bus nothing else; interrupts are raised with cpu.nmi() / cpu.irq().
"""

S, Z, H, PV, N, C = 0x80, 0x40, 0x10, 0x04, 0x02, 0x01
R8 = "BCDEHL.A"  # index 6 is (HL)
CC = ("NZ", "Z", "NC", "C", "PO", "PE", "P", "M")


def parity(v):
    return bin(v & 0xFF).count("1") % 2 == 0


class CPU:
    def __init__(self, bus):
        self.bus = bus
        self.reset()

    def reset(self):
        self.a = self.f = self.b = self.c = self.d = self.e = self.h = self.l = 0
        self.ix = self.iy = 0
        self.shadow = dict.fromkeys("afbcdehl", 0)
        self.pc = 0
        self.sp = 0xFFFF
        self.iff1 = self.iff2 = False
        self.im = 0
        self.halted = False
        self.ei_delay = False
        self.nmi_pending = False
        self.irq_line = False
        self.executed = 0

    def swap(self, names):
        for n in names:
            old = getattr(self, n)
            setattr(self, n, self.shadow[n])
            self.shadow[n] = old

    # --- register helpers -------------------------------------------------------------------------------------------------
    @property
    def bc(self): return self.b << 8 | self.c
    @property
    def de(self): return self.d << 8 | self.e
    @property
    def hl(self): return self.h << 8 | self.l
    @property
    def af(self): return self.a << 8 | self.f

    def set_bc(self, v): self.b, self.c = v >> 8 & 0xFF, v & 0xFF
    def set_de(self, v): self.d, self.e = v >> 8 & 0xFF, v & 0xFF
    def set_hl(self, v): self.h, self.l = v >> 8 & 0xFF, v & 0xFF
    def set_af(self, v): self.a, self.f = v >> 8 & 0xFF, v & 0xFF

    def get16(self, i):
        return (self.bc, self.de, self.hl, self.sp)[i]

    def set16(self, i, v):
        v &= 0xFFFF
        if i == 0: self.set_bc(v)
        elif i == 1: self.set_de(v)
        elif i == 2: self.set_hl(v)
        else: self.sp = v

    def get8(self, i):
        if i == 6:
            self.bus.t += 3
            return self.bus.read(self.hl)
        return (self.b, self.c, self.d, self.e, self.h, self.l, 0, self.a)[i]

    def set8(self, i, v):
        v &= 0xFF
        if i == 6:
            self.bus.t += 3
            self.bus.write(self.hl, v)
        elif i == 0: self.b = v
        elif i == 1: self.c = v
        elif i == 2: self.d = v
        elif i == 3: self.e = v
        elif i == 4: self.h = v
        elif i == 5: self.l = v
        else: self.a = v

    # --- memory and stack -------------------------------------------------------------------------------------------------
    def fetch(self):
        v = self.bus.read(self.pc)
        self.pc = (self.pc + 1) & 0xFFFF
        return v

    def fetch16(self):
        lo = self.fetch()
        return lo | self.fetch() << 8

    def push(self, v):
        self.sp = (self.sp - 1) & 0xFFFF
        self.bus.write(self.sp, v >> 8 & 0xFF)
        self.sp = (self.sp - 1) & 0xFFFF
        self.bus.write(self.sp, v & 0xFF)

    def pop(self):
        lo = self.bus.read(self.sp)
        self.sp = (self.sp + 1) & 0xFFFF
        hi = self.bus.read(self.sp)
        self.sp = (self.sp + 1) & 0xFFFF
        return hi << 8 | lo

    # --- ALU --------------------------------------------------------------------------------------------------------------
    def alu(self, op, v):
        a = self.a
        if op in (0, 1, 2, 3, 7):  # ADD ADC SUB SBC CP
            sub = op >= 2
            carry = 1 if op in (1, 3) and self.f & C else 0
            r = a - v - carry if sub else a + v + carry
            res = r & 0xFF
            hc = ((a & 0xF) - (v & 0xF) - carry < 0) if sub else ((a & 0xF) + (v & 0xF) + carry > 0xF)
            ov = bool((a ^ v) & (a ^ res) & 0x80) if sub else bool(~(a ^ v) & (a ^ res) & 0x80)
            f = (res & S) | (Z if res == 0 else 0) | (H if hc else 0) | (PV if ov else 0) | (N if sub else 0) | (C if r & 0x100 else 0)
            self.f = f
            if op != 7:
                self.a = res
        elif op == 4:  # AND
            self.a = a & v
            self.f = (self.a & S) | (Z if self.a == 0 else 0) | H | (PV if parity(self.a) else 0)
        else:  # 5 XOR, 6 OR
            self.a = a ^ v if op == 5 else a | v
            self.f = (self.a & S) | (Z if self.a == 0 else 0) | (PV if parity(self.a) else 0)

    def incdec(self, v, dec):
        r = (v - 1 if dec else v + 1) & 0xFF
        hc = (v & 0xF) == (0 if dec else 0xF)
        ov = v == (0x80 if dec else 0x7F)
        self.f = (self.f & C) | (r & S) | (Z if r == 0 else 0) | (H if hc else 0) | (PV if ov else 0) | (N if dec else 0)
        return r

    def add16(self, a, b):
        """ADD HL/IX/IY,rr flag rule: H = carry out of bit 11, N reset, C = carry out of bit 15; S, Z, PV unchanged."""
        r = a + b
        self.f = (self.f & (S | Z | PV)) | (H if (a & 0xFFF) + (b & 0xFFF) > 0xFFF else 0) | (C if r > 0xFFFF else 0)
        return r & 0xFFFF

    def cond(self, i):
        f = self.f
        return (not f & Z, bool(f & Z), not f & C, bool(f & C), not f & PV, bool(f & PV), not f & S, bool(f & S))[i]

    # --- interrupts -------------------------------------------------------------------------------------------------------
    def nmi(self):
        self.nmi_pending = True

    def irq(self, level=True):
        self.irq_line = level

    def _take_nmi(self):
        self.nmi_pending = False
        self.halted = False
        self.iff2 = self.iff1
        self.iff1 = False
        self.push(self.pc)
        self.pc = 0x66
        self.bus.t += 11

    def _take_irq(self):
        if self.im != 1:
            raise NotImplementedError("only interrupt mode 1")
        self.halted = False
        self.iff1 = self.iff2 = False
        self.push(self.pc)
        self.pc = 0x38
        self.bus.t += 13

    # --- one instruction --------------------------------------------------------------------------------------------------
    def step(self):
        """Executes one instruction (or one halted M-cycle) and returns the T-states it took."""
        t0 = self.bus.t
        if self.nmi_pending:
            self._take_nmi()
            return self.bus.t - t0
        if self.irq_line and self.iff1 and not self.ei_delay:
            self._take_irq()
            return self.bus.t - t0
        self.ei_delay = False
        if self.halted:
            self.bus.t += 4
            return 4
        op = self.fetch()
        self.executed += 1
        cost = self._exec(op)  # _exec may already have advanced bus.t (I/O cycles, (HL) accesses)
        self.bus.t += cost
        return self.bus.t - t0

    def _exec(self, op):
        if op in (0xDD, 0xFD):
            return self._index(op == 0xFD)
        x, y, z = op >> 6, op >> 3 & 7, op & 7
        p, q = y >> 1, y & 1
        if x == 1:
            if op == 0x76:
                self.halted = True  # PC already points past the HALT, which is what an interrupt pushes
                return 4
            self.set8(y, self.get8(z))
            return 4
        if x == 2:
            self.alu(y, self.get8(z))
            return 4
        if x == 0:
            if z == 0:
                if y == 0:
                    return 4
                if y == 2:  # DJNZ
                    d = self.fetch()
                    self.b = (self.b - 1) & 0xFF
                    if self.b:
                        self.pc = (self.pc + (d - 256 if d > 127 else d)) & 0xFFFF
                        return 13
                    return 8
                if y == 3 or y >= 4:  # JR, JR cc
                    d = self.fetch()
                    if y == 3 or self.cond(y - 4):
                        self.pc = (self.pc + (d - 256 if d > 127 else d)) & 0xFFFF
                        return 12
                    return 7
            if z == 1:
                if q == 0:
                    self.set16(p, self.fetch16())
                    return 10
                self.set_hl(self.add16(self.hl, self.get16(p)))  # ADD HL,rr
                return 11
            if z == 2:
                if y == 6:  # LD (nn),A
                    self.bus.write(self.fetch16(), self.a)
                    return 13
                if y == 7:  # LD A,(nn)
                    self.a = self.bus.read(self.fetch16())
                    return 13
                if y == 2:  # LD (DE),A
                    self.bus.write(self.de, self.a)
                    return 7
                if y == 3:  # LD A,(DE)
                    self.a = self.bus.read(self.de)
                    return 7
                if y == 0:  # LD (BC),A
                    self.bus.write(self.bc, self.a)
                    return 7
                if y == 1:  # LD A,(BC)
                    self.a = self.bus.read(self.bc)
                    return 7
            if z == 3:  # INC/DEC rr
                self.set16(p, self.get16(p) + (-1 if q else 1))
                return 6
            if z == 4:
                self.set8(y, self.incdec(self.get8(y), False))
                return 5 if y == 6 else 4  # get8/set8 add 3 each for (HL): 11 in all
            if z == 5:
                self.set8(y, self.incdec(self.get8(y), True))
                return 5 if y == 6 else 4
            if z == 6:  # LD r,n
                self.set8(y, self.fetch())
                return 7  # set8 adds 3 for (HL): 10 in all
            if z == 0 and y == 1:  # EX AF,AF'
                self.swap("af")
                return 4
            if z == 7 and y == 2:  # RLA
                c = self.f & C
                self.f = (self.f & (S | Z | PV)) | (C if self.a & 0x80 else 0)
                self.a = (self.a << 1 & 0xFF) | (1 if c else 0)
                return 4
        if x == 3:
            if z == 0:  # RET cc
                if self.cond(y):
                    self.pc = self.pop()
                    return 11
                return 5
            if z == 1:
                if q == 0:  # POP
                    v = self.pop()
                    if p == 3: self.set_af(v)
                    else: self.set16(p, v)
                    return 10
                if p == 0:  # RET
                    self.pc = self.pop()
                    return 10
                if p == 1:  # EXX
                    self.swap("bcdehl")
                    return 4
            if z == 2:  # JP cc,nn
                nn = self.fetch16()
                if self.cond(y):
                    self.pc = nn
                return 10
            if z == 3:
                if y == 0:  # JP nn
                    self.pc = self.fetch16()
                    return 10
                if y == 2:  # OUT (n),A
                    n = self.fetch()
                    self.bus.t += 7  # the I/O cycle starts after the opcode and operand cycles
                    self.bus.port_out(n, self.a, self.a)
                    return 4
                if y == 3:  # IN A,(n)
                    n = self.fetch()
                    self.bus.t += 7
                    self.a = self.bus.port_in(n, self.a)
                    return 4
                if y == 6:  # DI
                    self.iff1 = self.iff2 = False
                    return 4
                if y == 7:  # EI
                    self.iff1 = self.iff2 = True
                    self.ei_delay = True
                    return 4
            if z == 4:  # CALL cc,nn
                nn = self.fetch16()
                if self.cond(y):
                    self.push(self.pc)
                    self.pc = nn
                    return 17
                return 10
            if z == 5:
                if q == 0:  # PUSH
                    self.push(self.af if p == 3 else self.get16(p))
                    return 11
                if p == 0:  # CALL nn
                    nn = self.fetch16()
                    self.push(self.pc)
                    self.pc = nn
                    return 17
            if z == 6:  # ALU A,n
                self.alu(y, self.fetch())
                return 7
            if z == 7:  # RST y*8
                self.push(self.pc)
                self.pc = y * 8
                return 11
        if op == 0xED:
            return self._ed(self.fetch())
        raise NotImplementedError(f"opcode {op:02X} at {(self.pc - 1) & 0xFFFF:04X}")

    def _ed(self, op):
        if op == 0x56:  # IM 1
            self.im = 1
            return 8
        if op == 0x45 or op == 0x4D:  # RETN, RETI
            self.pc = self.pop()
            if op == 0x45:
                self.iff1 = self.iff2
            return 14
        if op & 0xC7 == 0x41:  # OUT (C),r
            r = op >> 3 & 7
            self.bus.t += 8
            self.bus.port_out(self.c, 0 if r == 6 else self.get8(r), self.b)
            return 4
        if op & 0xC7 == 0x40:  # IN r,(C)
            r = op >> 3 & 7
            self.bus.t += 8
            v = self.bus.port_in(self.c, self.b)
            if r != 6:
                self.set8(r, v)
            self.f = (self.f & C) | (v & S) | (Z if v == 0 else 0) | (PV if parity(v) else 0)
            return 4
        if op & 0xCF == 0x43:  # LD (nn),rr
            nn = self.fetch16()
            v = self.get16(op >> 4 & 3)
            self.bus.write(nn, v & 0xFF)
            self.bus.write((nn + 1) & 0xFFFF, v >> 8)
            return 20
        if op & 0xCF == 0x4B:  # LD rr,(nn)
            nn = self.fetch16()
            self.set16(op >> 4 & 3, self.bus.read(nn) | self.bus.read((nn + 1) & 0xFFFF) << 8)
            return 20
        raise NotImplementedError(f"opcode ED {op:02X}")

    def _index(self, use_iy):
        """DD / FD prefix: the documented IX / IY forms. The prefix's own 4 T-states are included in each cost."""
        name = "IY" if use_iy else "IX"
        get = (lambda: self.iy) if use_iy else (lambda: self.ix)

        def put(v):
            if use_iy:
                self.iy = v & 0xFFFF
            else:
                self.ix = v & 0xFFFF

        op = self.fetch()

        def addr():
            d = self.fetch()
            return (get() + (d - 256 if d > 127 else d)) & 0xFFFF

        if op == 0x21:  # LD IX,nn
            put(self.fetch16())
            return 14
        if op == 0x22:  # LD (nn),IX
            a = self.fetch16()
            self.bus.write(a, get() & 0xFF)
            self.bus.write((a + 1) & 0xFFFF, get() >> 8)
            return 20
        if op == 0x2A:  # LD IX,(nn)
            a = self.fetch16()
            put(self.bus.read(a) | self.bus.read((a + 1) & 0xFFFF) << 8)
            return 20
        if op in (0x23, 0x2B):  # INC / DEC IX
            put(get() + (1 if op == 0x23 else -1))
            return 10
        if op & 0xCF == 0x09:  # ADD IX,BC/DE/IX/SP
            p = op >> 4 & 3
            other = get() if p == 2 else self.get16(p)
            put(self.add16(get(), other))
            return 15
        if op in (0x34, 0x35):  # INC / DEC (IX+d)
            a = addr()
            self.bus.write(a, self.incdec(self.bus.read(a), op == 0x35))
            return 23
        if op == 0x36:  # LD (IX+d),n
            a = addr()
            self.bus.write(a, self.fetch())
            return 19
        if op & 0xC7 == 0x46 and op != 0x76:  # LD r,(IX+d)
            self.set8(op >> 3 & 7, self.bus.read(addr()))
            return 19
        if op & 0xF8 == 0x70 and op != 0x76:  # LD (IX+d),r
            a = addr()
            self.bus.write(a, self.get8(op & 7))
            return 19
        if op & 0xC7 == 0x86:  # ALU A,(IX+d)
            self.alu(op >> 3 & 7, self.bus.read(addr()))
            return 19
        if op == 0xE1:  # POP IX
            put(self.pop())
            return 14
        if op == 0xE5:  # PUSH IX
            self.push(get())
            return 15
        if op == 0xE9:  # JP (IX)
            self.pc = get()
            return 8
        if op == 0xF9:  # LD SP,IX
            self.sp = get()
            return 10
        if op == 0xE3:  # EX (SP),IX
            lo, hi = self.bus.read(self.sp), self.bus.read((self.sp + 1) & 0xFFFF)
            v = get()
            self.bus.write(self.sp, v & 0xFF)
            self.bus.write((self.sp + 1) & 0xFFFF, v >> 8)
            put(lo | hi << 8)
            return 23
        raise NotImplementedError(f"opcode {'FD' if use_iy else 'DD'} {op:02X} ({name} form not modelled)")
