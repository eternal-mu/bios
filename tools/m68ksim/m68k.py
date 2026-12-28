# SPDX-License-Identifier: MPL-2.0
"""A small 68000 for unit tests: the integer instructions of user code, flat memory, no timing and no exceptions. A test
assembles a routine, loads it, calls it and looks at registers and memory. An opcode it does not know raises, so that a
routine using one cannot pass by accident. Memory accesses go through `read` and `write`, which a test overrides to watch
or refuse them."""
from __future__ import annotations

MASK = {1: 0xFF, 2: 0xFFFF, 4: 0xFFFFFFFF}
SIGN = {1: 0x80, 2: 0x8000, 4: 0x80000000}
RETURN = 0xFFFFFE                    # the address `call` returns to


class Unknown(Exception):
    pass


def signed(value: int, size: int) -> int:
    value &= MASK[size]
    return value - (MASK[size] + 1) if value & SIGN[size] else value


class CPU:
    def __init__(self):
        self.mem = bytearray(0x1000000)
        self.d = [0] * 8
        self.a = [0] * 8
        self.pc = 0
        self.x = self.n = self.z = self.v = self.c = 0
        self.steps = 0

    # ---- memory

    def read(self, addr: int) -> int:
        return self.mem[addr & 0xFFFFFF]

    def write(self, addr: int, value: int) -> None:
        self.mem[addr & 0xFFFFFF] = value & 0xFF

    def load(self, addr: int, data: bytes) -> None:
        self.mem[addr:addr + len(data)] = data

    def get(self, addr: int, size: int) -> int:
        if size > 1 and addr & 1:
            raise Unknown("an odd address %06X for %d bytes" % (addr, size))
        value = 0
        for i in range(size):
            value = value << 8 | self.read(addr + i)
        return value

    def put(self, addr: int, value: int, size: int) -> None:
        if size > 1 and addr & 1:
            raise Unknown("an odd address %06X for %d bytes" % (addr, size))
        for i in range(size):
            self.write(addr + i, value >> (8 * (size - 1 - i)) & 0xFF)

    def fetch(self) -> int:
        value = self.get(self.pc, 2)
        self.pc += 2
        return value

    def fetch_long(self) -> int:
        high = self.fetch()
        return high << 16 | self.fetch()

    def push(self, value: int) -> None:
        self.a[7] = (self.a[7] - 4) & 0xFFFFFFFF
        self.put(self.a[7], value, 4)

    def pop(self) -> int:
        value = self.get(self.a[7], 4)
        self.a[7] = (self.a[7] + 4) & 0xFFFFFFFF
        return value

    # ---- effective addresses

    def _index(self, base: int) -> int:
        ext = self.fetch()
        reg = (self.a if ext & 0x8000 else self.d)[ext >> 12 & 7]
        if not ext & 0x0800:
            reg = signed(reg, 2)
        return base + reg + signed(ext, 1)

    def address(self, mode: int, reg: int, size: int) -> int:
        step = 2 if size == 1 and reg == 7 else size
        if mode == 2:
            return self.a[reg]
        if mode == 3:
            addr = self.a[reg]
            self.a[reg] = (addr + step) & 0xFFFFFFFF
            return addr
        if mode == 4:
            self.a[reg] = (self.a[reg] - step) & 0xFFFFFFFF
            return self.a[reg]
        if mode == 5:
            return self.a[reg] + signed(self.fetch(), 2)
        if mode == 6:
            return self._index(self.a[reg])
        if mode == 7 and reg == 0:
            return signed(self.fetch(), 2)
        if mode == 7 and reg == 1:
            return self.fetch_long()
        if mode == 7 and reg == 2:
            base = self.pc
            return base + signed(self.fetch(), 2)
        if mode == 7 and reg == 3:
            return self._index(self.pc)
        raise Unknown("addressing mode %d/%d" % (mode, reg))

    def operand(self, mode: int, reg: int, size: int):
        """(value, store) of an effective address; `store` writes the same place."""
        if mode == 0:
            def store(v):
                self.d[reg] = self.d[reg] & ~MASK[size] & 0xFFFFFFFF | v & MASK[size]
            return self.d[reg] & MASK[size], store
        if mode == 1:
            def store(v):
                self.a[reg] = signed(v, size) & 0xFFFFFFFF
            return self.a[reg] & MASK[size], store
        if mode == 7 and reg == 4:
            value = self.fetch_long() if size == 4 else self.fetch() & MASK[size]
            return value, None
        addr = self.address(mode, reg, size) & 0xFFFFFF
        return self.get(addr, size), lambda v: self.put(addr, v & MASK[size], size)

    def destination(self, mode: int, reg: int, size: int):
        """A store that does not read first (MOVE, CLR)."""
        if mode < 2 or (mode == 7 and reg == 4):
            return self.operand(mode, reg, size)[1]
        addr = self.address(mode, reg, size) & 0xFFFFFF
        return lambda v: self.put(addr, v & MASK[size], size)

    # ---- flags

    def logic(self, value: int, size: int) -> None:
        self.n = 1 if value & SIGN[size] else 0
        self.z = 0 if value & MASK[size] else 1
        self.v = self.c = 0

    def add(self, src: int, dst: int, size: int, extend: bool = True) -> int:
        total = (dst & MASK[size]) + (src & MASK[size])
        res = total & MASK[size]
        self.c = 1 if total > MASK[size] else 0
        self.v = 1 if ~(src ^ dst) & (src ^ res) & SIGN[size] else 0
        self.n = 1 if res & SIGN[size] else 0
        self.z = 0 if res else 1
        if extend:
            self.x = self.c
        return res

    def sub(self, src: int, dst: int, size: int, extend: bool = True) -> int:
        res = (dst - src) & MASK[size]
        self.c = 1 if (src & MASK[size]) > (dst & MASK[size]) else 0
        self.v = 1 if (src ^ dst) & (dst ^ res) & SIGN[size] else 0
        self.n = 1 if res & SIGN[size] else 0
        self.z = 0 if res else 1
        if extend:
            self.x = self.c
        return res

    def condition(self, cc: int) -> bool:
        c, z, n, v = self.c, self.z, self.n, self.v
        return bool((1, 0, not c and not z, c or z, not c, c, not z, z, not v, v, not n, n,
                     n == v, n != v, n == v and not z, n != v or z)[cc])

    def ccr(self) -> int:
        return self.x << 4 | self.n << 3 | self.z << 2 | self.v << 1 | self.c

    def set_ccr(self, value: int) -> None:
        self.x, self.n, self.z, self.v, self.c = (value >> i & 1 for i in (4, 3, 2, 1, 0))

    # ---- running

    def call(self, addr: int, limit: int = 20_000_000) -> None:
        """Run the routine at `addr` until it returns."""
        self.push(RETURN)
        self.pc = addr
        for _ in range(limit):
            if self.pc == RETURN:
                return
            self.step()
        raise Unknown("no return within %d instructions" % limit)

    def step(self) -> None:
        start = self.pc
        op = self.fetch()
        self.steps += 1
        group = op >> 12
        mode, reg, high = op >> 3 & 7, op & 7, op >> 9 & 7
        try:
            if group in (1, 2, 3):
                self._move(op, {1: 1, 3: 2, 2: 4}[group])
            elif group == 0:
                self._group0(op, mode, reg, high)
            elif group == 4:
                self._group4(op, mode, reg, high)
            elif group == 5:
                self._group5(op, mode, reg, high)
            elif group == 6:
                self._branch(op)
            elif group == 7 and not op & 0x100:
                self.d[high] = signed(op, 1) & 0xFFFFFFFF
                self.logic(self.d[high], 4)
            elif group in (8, 9, 0xB, 0xC, 0xD):
                self._arithmetic(op, group, mode, reg, high)
            elif group == 0xE:
                self._shift(op, mode, reg, high)
            else:
                raise Unknown("opcode")
        except Unknown as e:
            raise Unknown("%s at %06X (%04X)" % (e, start, op)) from None

    def _move(self, op: int, size: int) -> None:
        value, _ = self.operand(op >> 3 & 7, op & 7, size)
        mode, reg = op >> 6 & 7, op >> 9 & 7
        if mode == 1:
            self.a[reg] = signed(value, size) & 0xFFFFFFFF
            return
        self.destination(mode, reg, size)(value)
        self.logic(value, size)

    def _bit(self, kind: int, number: int, mode: int, reg: int) -> None:
        size = 4 if mode == 0 else 1
        number %= size * 8
        value, store = self.operand(mode, reg, size)
        self.z = 0 if value >> number & 1 else 1
        if kind == 1:
            store(value ^ 1 << number)
        elif kind == 2:
            store(value & ~(1 << number))
        elif kind == 3:
            store(value | 1 << number)

    def _group0(self, op: int, mode: int, reg: int, high: int) -> None:
        if op & 0x100:
            if mode == 1:
                raise Unknown("MOVEP")
            self._bit(op >> 6 & 3, self.d[high], mode, reg)
            return
        if high == 4:
            self._bit(op >> 6 & 3, self.fetch() & 0xFF, mode, reg)
            return
        size = {0: 1, 1: 2, 2: 4}.get(op >> 6 & 3)
        if size is None or high == 7:
            raise Unknown("opcode")
        if mode == 7 and reg == 4:                       # ORI, ANDI, EORI to CCR or SR
            value = self.fetch()
            now = self.ccr()
            self.set_ccr({0: now | value, 1: now & value, 5: now ^ value}[high])
            return
        imm = self.fetch_long() if size == 4 else self.fetch() & MASK[size]
        value, store = self.operand(mode, reg, size)
        if high in (0, 1, 5):
            res = (value | imm, value & imm, None, None, None, value ^ imm)[high]
            self.logic(res, size)
            store(res)
        elif high == 2:
            store(self.sub(imm, value, size))
        elif high == 3:
            store(self.add(imm, value, size))
        else:
            self.sub(imm, value, size, extend=False)

    def _movem(self, op: int, mode: int, reg: int) -> None:
        size = 4 if op & 0x40 else 2
        mask = self.fetch()
        regs = [(self.d, i) for i in range(8)] + [(self.a, i) for i in range(8)]
        if op & 0x400:                                   # memory to registers
            if mode == 3:
                addr = self.a[reg]
            else:
                addr = self.address(mode, reg, size)
            for i, (file, n) in enumerate(regs):
                if mask >> i & 1:
                    file[n] = signed(self.get(addr & 0xFFFFFF, size), size) & 0xFFFFFFFF
                    addr += size
            if mode == 3:
                self.a[reg] = addr & 0xFFFFFFFF
        elif mode == 4:                                  # predecrement: the mask runs a7 first
            addr = self.a[reg]
            for i, (file, n) in enumerate(reversed(regs)):
                if mask >> i & 1:
                    addr -= size
                    self.put(addr & 0xFFFFFF, file[n] & MASK[size], size)
            self.a[reg] = addr & 0xFFFFFFFF
        else:
            addr = self.address(mode, reg, size)
            for i, (file, n) in enumerate(regs):
                if mask >> i & 1:
                    self.put(addr & 0xFFFFFF, file[n] & MASK[size], size)
                    addr += size

    def _group4(self, op: int, mode: int, reg: int, high: int) -> None:
        size = {0: 1, 1: 2, 2: 4}.get(op >> 6 & 3)
        if op == 0x4E75:
            self.pc = self.pop()
        elif op == 0x4E71:
            pass
        elif op & 0xFFF8 == 0x4E50:                      # LINK
            self.push(self.a[reg])
            self.a[reg] = self.a[7]
            self.a[7] = (self.a[7] + signed(self.fetch(), 2)) & 0xFFFFFFFF
        elif op & 0xFFF8 == 0x4E58:                      # UNLK
            self.a[7] = self.a[reg]
            self.a[reg] = self.pop()
        elif op & 0xFFC0 == 0x4E80:                      # JSR
            target = self.address(mode, reg, 4)
            self.push(self.pc)
            self.pc = target & 0xFFFFFF
        elif op & 0xFFC0 == 0x4EC0:                      # JMP
            self.pc = self.address(mode, reg, 4) & 0xFFFFFF
        elif op & 0xF1C0 == 0x41C0:                      # LEA
            self.a[high] = self.address(mode, reg, 4) & 0xFFFFFFFF
        elif op & 0xFFF8 == 0x4840:                      # SWAP
            self.d[reg] = (self.d[reg] >> 16 | self.d[reg] << 16) & 0xFFFFFFFF
            self.logic(self.d[reg], 4)
        elif op & 0xFFC0 == 0x4840:                      # PEA
            self.push(self.address(mode, reg, 4) & 0xFFFFFFFF)
        elif op & 0xFFB8 == 0x4880:                      # EXT
            if op & 0x40:
                self.d[reg] = signed(self.d[reg], 2) & 0xFFFFFFFF
                self.logic(self.d[reg], 4)
            else:
                value = signed(self.d[reg], 1) & 0xFFFF
                self.d[reg] = self.d[reg] & 0xFFFF0000 | value
                self.logic(value, 2)
        elif op & 0xFB80 == 0x4880:
            self._movem(op, mode, reg)
        elif op & 0xFFC0 == 0x40C0:                      # MOVE from SR
            self.operand(mode, reg, 2)[1](0x2700 | self.ccr())
        elif op & 0xFDC0 == 0x44C0:                      # MOVE to CCR, to SR
            self.set_ccr(self.operand(mode, reg, 2)[0])
        elif op & 0xFF00 == 0x4A00 and size:             # TST
            self.logic(self.operand(mode, reg, size)[0], size)
        elif op & 0xFF00 == 0x4200 and size:             # CLR
            self.destination(mode, reg, size)(0)
            self.logic(0, size)
        elif op & 0xFF00 == 0x4400 and size:             # NEG
            value, store = self.operand(mode, reg, size)
            store(self.sub(value, 0, size))
        elif op & 0xFF00 == 0x4600 and size:             # NOT
            value, store = self.operand(mode, reg, size)
            self.logic(~value, size)
            store(~value)
        else:
            raise Unknown("opcode")

    def _group5(self, op: int, mode: int, reg: int, high: int) -> None:
        size = {0: 1, 1: 2, 2: 4}.get(op >> 6 & 3)
        cc = op >> 8 & 15
        if size is None:
            if mode == 1:                                # DBcc
                base = self.pc
                offset = signed(self.fetch(), 2)
                if not self.condition(cc):
                    count = (self.d[reg] - 1) & 0xFFFF
                    self.d[reg] = self.d[reg] & 0xFFFF0000 | count
                    if count != 0xFFFF:
                        self.pc = base + offset
            else:                                        # Scc
                self.destination(mode, reg, 1)(0xFF if self.condition(cc) else 0)
            return
        data = high or 8
        if mode == 1:                                    # ADDQ and SUBQ to An: whole register, no flags
            self.a[reg] = (self.a[reg] + (-data if op & 0x100 else data)) & 0xFFFFFFFF
            return
        value, store = self.operand(mode, reg, size)
        store(self.sub(data, value, size) if op & 0x100 else self.add(data, value, size))

    def _branch(self, op: int) -> None:
        base = self.pc
        offset = signed(op, 1)
        if op & 0xFF == 0:
            offset = signed(self.fetch(), 2)
        cc = op >> 8 & 15
        if cc == 1:                                      # BSR
            self.push(self.pc)
            self.pc = base + offset
        elif cc == 0 or self.condition(cc):
            self.pc = base + offset

    def _arithmetic(self, op: int, group: int, mode: int, reg: int, high: int) -> None:
        kind = op >> 6 & 7
        if kind in (3, 7):
            if group in (9, 0xB, 0xD):                   # SUBA, CMPA, ADDA
                size = 4 if kind == 7 else 2
                value = signed(self.operand(mode, reg, size)[0], size) & 0xFFFFFFFF
                if group == 0xD:
                    self.a[high] = (self.a[high] + value) & 0xFFFFFFFF
                elif group == 9:
                    self.a[high] = (self.a[high] - value) & 0xFFFFFFFF
                else:
                    self.sub(value, self.a[high], 4, extend=False)
                return
            self._muldiv(group, kind == 7, self.operand(mode, reg, 2)[0], high)
            return
        size = (1, 2, 4)[kind & 3]
        to_ea = kind >= 4
        if group == 0xC and to_ea and mode < 2:          # EXG
            field = op & 0xF8
            if field == 0x40:
                self.d[high], self.d[reg] = self.d[reg], self.d[high]
            elif field == 0x48:
                self.a[high], self.a[reg] = self.a[reg], self.a[high]
            elif field == 0x88:
                self.d[high], self.a[reg] = self.a[reg], self.d[high]
            else:
                raise Unknown("ABCD")
            return
        if group == 0xB:
            if to_ea and mode == 1:                      # CMPM
                src = self.get(self.address(3, reg, size), size)
                dst = self.get(self.address(3, high, size), size)
                self.sub(src, dst, size, extend=False)
            elif to_ea:                                  # EOR
                value, store = self.operand(mode, reg, size)
                value ^= self.d[high] & MASK[size]
                self.logic(value, size)
                store(value)
            else:
                self.sub(self.operand(mode, reg, size)[0], self.d[high], size, extend=False)
            return
        if to_ea and mode < 2:
            raise Unknown("ADDX, SUBX or SBCD")
        value, store = self.operand(mode, reg, size)
        if not to_ea:
            def store(v, n=high):
                self.d[n] = self.d[n] & ~MASK[size] & 0xFFFFFFFF | v & MASK[size]
            src, dst = value, self.d[high] & MASK[size]
        else:
            src, dst = self.d[high] & MASK[size], value
        if group == 0xD:
            store(self.add(src, dst, size))
        elif group == 9:
            store(self.sub(src, dst, size))
        else:
            res = src | dst if group == 8 else src & dst
            self.logic(res, size)
            store(res)

    def _muldiv(self, group: int, is_signed: bool, src: int, n: int) -> None:
        if group == 0xC:
            a, b = (signed(src, 2), signed(self.d[n], 2)) if is_signed else (src, self.d[n] & 0xFFFF)
            self.d[n] = a * b & 0xFFFFFFFF
            self.logic(self.d[n], 4)
            return
        if not src:
            raise Unknown("divide by zero")
        dividend = signed(self.d[n], 4) if is_signed else self.d[n]
        divisor = signed(src, 2) if is_signed else src
        quotient = abs(dividend) // abs(divisor) * (1 if (dividend < 0) == (divisor < 0) else -1)
        rest = dividend - quotient * divisor
        if not (-0x8000 <= quotient <= 0x7FFF if is_signed else quotient <= 0xFFFF):
            self.v, self.c = 1, 0
            return
        self.d[n] = (rest & 0xFFFF) << 16 | quotient & 0xFFFF
        self.logic(quotient & 0xFFFF, 2)

    def _shift(self, op: int, mode: int, reg: int, high: int) -> None:
        size = {0: 1, 1: 2, 2: 4}.get(op >> 6 & 3)
        left = bool(op & 0x100)
        if size is None:                                 # one bit, in memory
            size, count, kind = 2, 1, high & 3
            value, store = self.operand(mode, reg, 2)
        else:
            kind = mode & 3
            count = self.d[high] % 64 if mode & 4 else (high or 8)
            value, store = self.operand(0, reg, size)
        bits, top = size * 8, SIGN[size]
        self.c = self.v = 0
        if kind == 2 and not count:
            self.c = self.x
        for _ in range(count):
            out = 1 if value & (top if left else 1) else 0
            if left:
                new = value << 1 & MASK[size]
                if kind == 0 and (new ^ value) & top:
                    self.v = 1
                new |= (0, 0, self.x, out)[kind]
            else:
                new = value >> 1
                new |= (value & top, 0, self.x << (bits - 1), out << (bits - 1))[kind]
            value = new
            self.c = out
            if kind != 3:
                self.x = out
        self.n = 1 if value & top else 0
        self.z = 0 if value else 1
        store(value)
