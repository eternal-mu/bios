# SPDX-License-Identifier: MPL-2.0
"""The handful of MIPS I instructions the test disc's small programs and the test's handlers are written in, as words."""

REGS = ("zero at v0 v1 a0 a1 a2 a3 t0 t1 t2 t3 t4 t5 t6 t7 s0 s1 s2 s3 s4 s5 s6 s7 t8 t9 k0 k1 gp sp fp ra").split()


def _r(name):
    return REGS.index(name)


def _i(op, rs, rt, imm):
    return op << 26 | rs << 21 | rt << 16 | imm & 0xffff


def lui(rt, imm):
    return _i(0x0f, 0, _r(rt), imm)


def ori(rt, rs, imm):
    return _i(0x0d, _r(rs), _r(rt), imm)


def addiu(rt, rs, imm):
    return _i(0x09, _r(rs), _r(rt), imm)


def sw(rt, offset, base):
    return _i(0x2b, _r(base), _r(rt), offset)


def sb(rt, offset, base):
    return _i(0x28, _r(base), _r(rt), offset)


def lw(rt, offset, base):
    return _i(0x23, _r(base), _r(rt), offset)


def andi(rt, rs, imm):
    return _i(0x0c, _r(rs), _r(rt), imm)


def addu(rd, rs, rt):
    return _r(rs) << 21 | _r(rt) << 16 | _r(rd) << 11 | 0x21


def jr(rs):
    return _r(rs) << 21 | 0x08


def jalr(rs):
    return _r(rs) << 21 | _r("ra") << 11 | 0x09


def mfc0(rt, rd):
    return 0x40000000 | _r(rt) << 16 | rd << 11


def _r3(funct, rd, rs, rt, shift=0):
    return _r(rs) << 21 | _r(rt) << 16 | _r(rd) << 11 | shift << 6 | funct


def sll(rd, rt, shift):
    return _r3(0x00, rd, "zero", rt, shift)


def srl(rd, rt, shift):
    return _r3(0x02, rd, "zero", rt, shift)


def and_(rd, rs, rt):
    return _r3(0x24, rd, rs, rt)


def or_(rd, rs, rt):
    return _r3(0x25, rd, rs, rt)


def mfhi(rd):
    return _r3(0x10, rd, "zero", "zero")


def mthi(rs):
    return _r3(0x11, "zero", rs, "zero")


def mflo(rd):
    return _r3(0x12, rd, "zero", "zero")


def mtlo(rs):
    return _r3(0x13, "zero", rs, "zero")


def lhu(rt, offset, base):
    return _i(0x25, _r(base), _r(rt), offset)


def beq(rs, rt, offset_words):
    """Offsets count from the delay slot, as in branch()."""
    return _i(0x04, _r(rs), _r(rt), offset_words)


def bne(rs, rt, offset_words):
    return _i(0x05, _r(rs), _r(rt), offset_words)


def bgtz(rs, offset_words):
    return _i(0x07, _r(rs), 0, offset_words)


def mtc2(rt, rd):
    """To a data register of coprocessor 2 (the GTE)."""
    return 0x48800000 | _r(rt) << 16 | rd << 11


def mfc2(rt, rd):
    return 0x48000000 | _r(rt) << 16 | rd << 11


GPF = 0x4A08003D   # GTE: MAC and colour FIFO = IR0 * IR, shifted right 12


def branch(offset_words):
    """b: from the delay slot, so -1 is a jump to itself."""
    return _i(0x04, 0, 0, offset_words)


NOP = 0


def li(rt, value):
    return [lui(rt, value >> 16), ori(rt, rt, value & 0xffff)]


def words(*items):
    """Words and lists of words, flattened to little-endian bytes."""
    out = []
    for item in items:
        out += item if isinstance(item, list) else [item]
    return b"".join(w.to_bytes(4, "little") for w in out)
