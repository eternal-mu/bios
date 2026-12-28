# SPDX-License-Identifier: MPL-2.0
"""Runs one disk call of the built image on a small 6502 and drive model, for the tests of what a program can observe: every `$4024` and `$4025` write
with its cycle, and the registers and RAM at the return. Test support only, written from the public register descriptions; neither emulator core the
boot checks use shows cycles. Official opcodes only, no PPU beyond its registers answering.

The drive is a list of blocks. Raising the CRC enable bit (6 of `$4025`) in read mode delivers the next block a byte time apart, then two CRC bytes; in
write mode the bytes stored to `$4024` after the start mark replace the block under the head. Dropping the bit moves the head on; stopping the motor with
the scan bit clear rewinds. Byte times restart when the byte flag is taken, so no byte is ever lost."""
from __future__ import annotations

import os
import subprocess
import tempfile
from typing import List, Optional

BYTE = 149                  # CPU cycles a byte
READY = 100_000             # motor start to ready
CALL_AT = 0x6000            # where the calling JSR sits

IMM, ZP, ZPX, ZPY, ABS, ABX, ABY, IND, IZX, IZY, IMP, ACC, REL = range(13)
_OPS = {}


def _op(name, **codes):
    for mode, (code, cycles) in codes.items():
        _OPS[code] = (name, globals()[mode], cycles)


for _n, _b in (("ORA", 0x00), ("AND", 0x20), ("EOR", 0x40), ("ADC", 0x60), ("LDA", 0xA0), ("CMP", 0xC0), ("SBC", 0xE0)):
    _op(_n, IZX=(_b + 0x01, 6), ZP=(_b + 0x05, 3), IMM=(_b + 0x09, 2), ABS=(_b + 0x0D, 4), IZY=(_b + 0x11, 5), ZPX=(_b + 0x15, 4), ABY=(_b + 0x19, 4), ABX=(_b + 0x1D, 4))
_op("STA", IZX=(0x81, 6), ZP=(0x85, 3), ABS=(0x8D, 4), IZY=(0x91, 6), ZPX=(0x95, 4), ABY=(0x99, 5), ABX=(0x9D, 5))
for _n, _b in (("ASL", 0x00), ("ROL", 0x20), ("LSR", 0x40), ("ROR", 0x60)):
    _op(_n, ZP=(_b + 0x06, 5), ACC=(_b + 0x0A, 2), ABS=(_b + 0x0E, 6), ZPX=(_b + 0x16, 6), ABX=(_b + 0x1E, 7))
for _n, _b in (("DEC", 0xC0), ("INC", 0xE0)):
    _op(_n, ZP=(_b + 0x06, 5), ABS=(_b + 0x0E, 6), ZPX=(_b + 0x16, 6), ABX=(_b + 0x1E, 7))
_op("LDX", IMM=(0xA2, 2), ZP=(0xA6, 3), ABS=(0xAE, 4), ZPY=(0xB6, 4), ABY=(0xBE, 4))
_op("LDY", IMM=(0xA0, 2), ZP=(0xA4, 3), ABS=(0xAC, 4), ZPX=(0xB4, 4), ABX=(0xBC, 4))
_op("STX", ZP=(0x86, 3), ABS=(0x8E, 4), ZPY=(0x96, 4))
_op("STY", ZP=(0x84, 3), ABS=(0x8C, 4), ZPX=(0x94, 4))
_op("CPX", IMM=(0xE0, 2), ZP=(0xE4, 3), ABS=(0xEC, 4))
_op("CPY", IMM=(0xC0, 2), ZP=(0xC4, 3), ABS=(0xCC, 4))
_op("BIT", ZP=(0x24, 3), ABS=(0x2C, 4))
_op("JMP", ABS=(0x4C, 3), IND=(0x6C, 5))
_op("JSR", ABS=(0x20, 6))
for _n, _c, _t in (("BRK", 0x00, 7), ("RTI", 0x40, 6), ("RTS", 0x60, 6), ("PHP", 0x08, 3), ("PLP", 0x28, 4), ("PHA", 0x48, 3), ("PLA", 0x68, 4),
                   ("CLC", 0x18, 2), ("SEC", 0x38, 2), ("CLI", 0x58, 2), ("SEI", 0x78, 2), ("CLV", 0xB8, 2), ("CLD", 0xD8, 2), ("SED", 0xF8, 2),
                   ("TAX", 0xAA, 2), ("TXA", 0x8A, 2), ("TAY", 0xA8, 2), ("TYA", 0x98, 2), ("TSX", 0xBA, 2), ("TXS", 0x9A, 2),
                   ("INX", 0xE8, 2), ("INY", 0xC8, 2), ("DEX", 0xCA, 2), ("DEY", 0x88, 2), ("NOP", 0xEA, 2)):
    _op(_n, IMP=(_c, _t))
for _n, _c in (("BPL", 0x10), ("BMI", 0x30), ("BVC", 0x50), ("BVS", 0x70), ("BCC", 0x90), ("BCS", 0xB0), ("BNE", 0xD0), ("BEQ", 0xF0)):
    _op(_n, REL=(_c, 2))
_SIZE = {IMM: 1, ZP: 1, ZPX: 1, ZPY: 1, IZX: 1, IZY: 1, REL: 1, ABS: 2, ABX: 2, ABY: 2, IND: 2, IMP: 0, ACC: 0}
_READS = ("ORA", "AND", "EOR", "ADC", "LDA", "CMP", "SBC", "LDX", "LDY")
C, Z, I, D, V, N = 1, 2, 4, 8, 64, 128


class Machine:
    def __init__(self, image: bytes, blocks: List[bytes]):
        assert len(image) == 0x2000
        self.rom, self.blocks = image, [bytes(b) for b in blocks]
        self.ram, self.prg = bytearray(0x800), bytearray(0x8000)
        self.a = self.x = self.y = 0
        self.begun = 0
        self.s, self.p, self.pc, self.cycle = 0xFF, I | 0x20, 0, 0
        self.ctl = 0x2E
        self.head = 0
        self.ready_at: Optional[int] = None
        self.next_byte: Optional[int] = None
        self.stream: List[int] = []
        self.flag = False
        self.latch = self.data = 0
        self.written: Optional[bytearray] = None       # the block being written, from its start mark on
        self.inserted, self.protected = True, False
        self.misreads: dict = {}                       # block index -> how many more times it reads back with a wrong first byte
        self.bad_writes = False                        # data blocks are stored with their last byte changed, so a verify fails
        self.eject_start = 0                           # the disk comes out at the n-th motor start from now, and is back once the motor has stopped
        self.log: List[tuple] = []                     # (cycle, address, value) of every $4024 and $4025 write
        self.ram[0xFA] = 0x2E

    # ---- bus ----
    def read(self, at: int) -> int:
        if at < 0x2000:
            return self.ram[at & 0x7FF]
        if at >= 0xE000:
            return self.rom[at - 0xE000]
        if at >= 0x6000:
            return self.prg[at - 0x6000]
        if at == 0x4030:
            v = (0x82 if self.flag else 0)
            self._take()
            return v
        if at == 0x4031:
            v = self.data
            self._take()
            return v
        if at == 0x4032:
            out = 0x40 | (0 if self.inserted else 7) | (4 if self.protected else 0)
            return out | (0 if self.ready_at is not None and self.cycle >= self.ready_at else 2)
        if at == 0x4033:
            return 0x80
        return 0

    def write(self, at: int, value: int) -> None:
        if at < 0x2000:
            self.ram[at & 0x7FF] = value
        elif 0x6000 <= at < 0xE000:
            self.prg[at - 0x6000] = value
        elif at == 0x4024:
            self.log.append((self.begun, at, value))
            self.latch = value
            if self.written is not None:
                if self.written or value == 0x80:
                    self.written.append(value)
            self._take()
        elif at == 0x4025:
            self.log.append((self.begun, at, value))
            self._control(value)

    # ---- drive ----
    def _take(self) -> None:
        if self.flag:
            self.flag = False
            if self.next_byte is None and (self.stream or self.written is not None):
                self.next_byte = self.cycle + BYTE

    def _control(self, value: int) -> None:
        old, self.ctl = self.ctl, value
        running, ran = value & 3 == 1, old & 3 == 1
        if running and not ran:
            self.ready_at = self.cycle + READY
            if self.eject_start:
                self.eject_start -= 1
                self.inserted = self.eject_start != 0
        if not running:
            self.ready_at = None
            if ran and not self.inserted and not self.eject_start:
                self.inserted = True
        if value & 3 == 2:                              # motor stopped, scan off: back to the start
            self.head, self.stream, self.written, self.next_byte = 0, [], None, None
        if value & 0x40 and not old & 0x40:
            self.flag = False
            if value & 0x04:
                block = self.blocks[self.head] if self.head < len(self.blocks) else b""
                self.stream = list(block) + [0, 0]
                if self.misreads.get(self.head):
                    self.misreads[self.head] -= 1
                    self.stream[0] ^= 0x40
            else:
                self.stream, self.written = [], bytearray()
            self.next_byte = self.cycle + BYTE
        if value & 0x10 and not old & 0x10 and self.written is not None:
            block = bytes(self.written[1:])             # without the start mark
            if self.bad_writes and block[:1] == b"\x04":
                block = block[:-1] + bytes([block[-1] ^ 1])
            self.blocks[self.head:self.head + 1] = [block]
            self.written = None
        if old & 0x40 and not value & 0x40:
            self.head += 1
            self.stream, self.written, self.next_byte, self.flag = [], None, None, False

    def _tick(self) -> None:
        if self.next_byte is not None and self.cycle >= self.next_byte:
            self.next_byte = None
            if self.written is not None:
                self.flag = True
            elif self.stream:
                self.data, self.flag = self.stream.pop(0), True

    # ---- CPU ----
    def push(self, v: int) -> None:
        self.ram[0x100 + self.s] = v
        self.s = (self.s - 1) & 0xFF

    def pull(self) -> int:
        self.s = (self.s + 1) & 0xFF
        return self.ram[0x100 + self.s]

    def word(self, at: int) -> int:
        return self.read(at) | self.read(at + 1) << 8

    def _nz(self, v: int) -> int:
        self.p = (self.p & ~(N | Z)) | (v & N) | (0 if v else Z)
        return v

    def _flag(self, bit: int, on) -> None:
        self.p = (self.p | bit) if on else (self.p & ~bit)

    def step(self) -> None:
        self._tick()
        if self.flag and self.ctl & 0x80 and not self.p & I:
            self.push(self.pc >> 8)
            self.push(self.pc & 0xFF)
            self.push(self.p & ~0x10)
            self.p |= I
            self.pc = self.word(0xFFFE)
            self.cycle += 7
            return
        code = self.read(self.pc)
        name, mode, cycles = _OPS[code]
        arg = self.pc + 1
        self.pc = (self.pc + 1 + _SIZE[mode]) & 0xFFFF
        at = None
        if mode == IMM:
            at = arg
        elif mode in (ZP, ZPX, ZPY):
            at = (self.read(arg) + (self.x if mode == ZPX else self.y if mode == ZPY else 0)) & 0xFF
        elif mode in (ABS, ABX, ABY):
            base = self.word(arg)
            at = (base + (self.x if mode == ABX else self.y if mode == ABY else 0)) & 0xFFFF
            if mode != ABS and name in _READS and (at ^ base) & 0xFF00:
                cycles += 1
        elif mode == IZX:
            z = (self.read(arg) + self.x) & 0xFF
            at = self.ram[z] | self.ram[(z + 1) & 0xFF] << 8
        elif mode == IZY:
            z = self.read(arg)
            base = self.ram[z] | self.ram[(z + 1) & 0xFF] << 8
            at = (base + self.y) & 0xFFFF
            if name in _READS and (at ^ base) & 0xFF00:
                cycles += 1
        elif mode == IND:
            p = self.word(arg)
            at = self.read(p) | self.read((p & 0xFF00) | ((p + 1) & 0xFF)) << 8
        elif mode == REL:
            off = self.read(arg)
            at = (self.pc + off - (0x100 if off & 0x80 else 0)) & 0xFFFF
        self.begun = self.cycle                         # a logged write is stamped at its instruction's start
        self.cycle += cycles
        self._run(name, mode, at)

    def _run(self, name, mode, at) -> None:
        p = self.p
        if mode == REL:
            bit, want = {"BPL": (N, 0), "BMI": (N, 1), "BVC": (V, 0), "BVS": (V, 1), "BCC": (C, 0), "BCS": (C, 1), "BNE": (Z, 0), "BEQ": (Z, 1)}[name]
            if bool(p & bit) == bool(want):
                self.cycle += 2 if (at ^ self.pc) & 0xFF00 else 1
                self.pc = at
        elif name in ("LDA", "LDX", "LDY"):
            setattr(self, name[2].lower(), self._nz(self.read(at)))
        elif name in ("STA", "STX", "STY"):
            self.write(at, getattr(self, name[2].lower()))
        elif name in ("ORA", "AND", "EOR"):
            v = self.read(at)
            self.a = self._nz(self.a | v if name == "ORA" else self.a & v if name == "AND" else self.a ^ v)
        elif name in ("ADC", "SBC"):
            v = self.read(at) ^ (0xFF if name == "SBC" else 0)
            total = self.a + v + (p & C)
            self._flag(C, total > 0xFF)
            self._flag(V, ~(self.a ^ v) & (self.a ^ total) & 0x80)
            self.a = self._nz(total & 0xFF)
        elif name in ("CMP", "CPX", "CPY"):
            r = {"CMP": self.a, "CPX": self.x, "CPY": self.y}[name]
            v = self.read(at)
            self._flag(C, r >= v)
            self._nz((r - v) & 0xFF)
        elif name == "BIT":
            v = self.read(at)
            self.p = (p & ~(N | V | Z)) | (v & (N | V)) | (0 if v & self.a else Z)
        elif name in ("ASL", "LSR", "ROL", "ROR"):
            v = self.a if mode == ACC else self.read(at)
            carry = p & C
            if name in ("ASL", "ROL"):
                self._flag(C, v & 0x80)
                v = (v << 1 | (carry if name == "ROL" else 0)) & 0xFF
            else:
                self._flag(C, v & 1)
                v = v >> 1 | (carry << 7 if name == "ROR" else 0)
            self._nz(v)
            if mode == ACC:
                self.a = v
            else:
                self.write(at, v)
        elif name in ("INC", "DEC"):
            self.write(at, self._nz((self.read(at) + (1 if name == "INC" else -1)) & 0xFF))
        elif name in ("INX", "INY", "DEX", "DEY"):
            r = name[2].lower()
            setattr(self, r, self._nz((getattr(self, r) + (1 if name[0] == "I" else -1)) & 0xFF))
        elif name in ("TAX", "TXA", "TAY", "TYA", "TSX"):
            src, dst = name[1].lower(), name[2].lower()
            setattr(self, dst, self._nz(getattr(self, src)))
        elif name == "TXS":
            self.s = self.x
        elif name == "JMP":
            self.pc = at
        elif name == "JSR":
            back = (self.pc - 1) & 0xFFFF
            self.push(back >> 8)
            self.push(back & 0xFF)
            self.pc = at
        elif name == "RTS":
            low = self.pull()
            self.pc = ((self.pull() << 8 | low) + 1) & 0xFFFF
        elif name == "RTI":
            self.p = self.pull() | 0x20
            low = self.pull()
            self.pc = self.pull() << 8 | low
        elif name == "PHA":
            self.push(self.a)
        elif name == "PHP":
            self.push(p | 0x30)
        elif name == "PLA":
            self.a = self._nz(self.pull())
        elif name == "PLP":
            self.p = self.pull() | 0x20
        elif name in ("CLC", "SEC", "CLI", "SEI", "CLD", "SED", "CLV"):
            bit = {"C": C, "I": I, "D": D, "V": V}[name[2]]
            self._flag(bit, name[0] == "S")
        elif name != "NOP":
            raise RuntimeError("unhandled " + name)

    # ---- one call ----
    def call(self, target: int, inline: bytes = b"", a: int = 0, limit: int = 30_000_000, x: int = 0, y: int = 0) -> "Call":
        """JSR `target` with `inline` bytes after it, and run until it comes back. Cycles count from the routine's first instruction."""
        self.write(CALL_AT, 0x20)
        self.write(CALL_AT + 1, target & 0xFF)
        self.write(CALL_AT + 2, target >> 8)
        for i, b in enumerate(inline):
            self.write(CALL_AT + 3 + i, b)
        back = CALL_AT + 3 + len(inline)
        self.pc, self.a, stack = CALL_AT, a, self.s
        self.x, self.y = x, y
        self.log = []
        self.step()
        start = self.cycle
        while not (self.pc == back and self.s == stack):
            self.step()
            if self.cycle - start > limit:
                raise RuntimeError("the call did not return (pc $%04X, $4025 $%02X)" % (self.pc, self.ctl))
        return Call(self.a, self.x, self.y, self.cycle - start, [(c - start, at, v) for c, at, v in self.log])


def build_image() -> bytes:
    """The image this source builds, for the tests to run."""
    here = os.path.dirname(os.path.abspath(__file__))
    with tempfile.TemporaryDirectory() as out:
        subprocess.run([os.path.join(here, "build.sh"), out], check=True, stdout=subprocess.DEVNULL)
        with open(os.path.join(out, "disksys.bin"), "rb") as f:
            return f.read()


class Call:
    def __init__(self, a, x, y, cycles, log):
        self.a, self.x, self.y, self.cycles, self.log = a, x, y, cycles, log
        self.control = [(c, v) for c, at, v in log if at == 0x4025]
