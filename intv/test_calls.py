# SPDX-License-Identifier: MPL-2.0
"""What the call entries must do, checked on the committed image (or the one INTV_EXEC names) with cp1610.py. Cycles run from the call to its return, interrupts off."""
import os
import unittest

import cp1610

HERE = os.path.dirname(os.path.abspath(__file__))
with open(os.environ.get("INTV_EXEC") or os.path.join(HERE, "prebuilt", "exec.bin"), "rb") as _f:
    IMAGE = _f.read()

CSMODE = 0x0105
DEST = 0x0230
AFTER_STUB = cp1610.STUB + 3


def text(s):
    return [ord(c) for c in s] + [0]


def screen(n, fill=0x1555):
    return {DEST + i: fill for i in range(n)}


class FillInline(unittest.TestCase):
    """$1871: R0 cells from R4 get R3, then the inline string is printed."""

    def run_call(self, n=3, r3=0x2007, s="AB", mode=0):
        mem = {CSMODE: mode, **screen(8)}
        return cp1610.call(IMAGE, 0x1871, [n, 0x1111, 0x2222, r3, DEST], mem, inline=text(s))

    def test_cells(self):
        for mode, want in ((0, [0x210F, 0x0117, 0x0007]), (1, [0x210F, 0x2117, 0x2007])):
            for r3 in (0x2007, 0xA007):
                with self.subTest(mode=mode, r3=r3):
                    self.assertEqual(self.run_call(r3=r3, mode=mode).cells(DEST, 4), want + [0x1555])

    def test_flags_on_return(self):
        for mode, want in ((0, ""), (1, "C")):
            for r3 in (0x2007, 0x0000):
                for s in ("", "A", "AB"):
                    with self.subTest(mode=mode, r3=r3, s=s):
                        self.assertEqual(self.run_call(r3=r3, s=s, mode=mode).flags, want)

    def test_registers_on_return(self):
        for mode in (0, 1):
            for r3 in (0x2007, 0xA007, 0x0007):
                for s in ("", "AB"):
                    with self.subTest(mode=mode, r3=r3, s=s):
                        r = self.run_call(r3=r3, s=s, mode=mode).r
                        self.assertEqual(list(r[:5]), [0, 0x1111, 0x2222, r3 & 0x7FFF, DEST + len(s)])
                        self.assertEqual(r[5], AFTER_STUB + len(s) + 1)

    def test_cycles_grow_by_the_cell_and_by_the_character(self):
        for mode, per_cell, per_char in ((0, 24, 93), (1, 24, 71)):
            base = self.run_call(n=2, s="", mode=mode).cycles
            for n in (2, 3, 5):
                for s in ("", "A", "AB", "ABCD"):
                    with self.subTest(mode=mode, n=n, m=len(s)):
                        self.assertEqual(self.run_call(n=n, s=s, mode=mode).cycles, base + per_cell * (n - 2) + per_char * len(s))


def word(v):
    return v & 0xFFFF


class PrintNumberRight(unittest.TestCase):
    """print_num_zero and print_num_space: R0 = the number, R1 = the width, R3 = the attribute, R4 = the destination."""

    def cells(self, target, value, width):
        r = cp1610.call(IMAGE, target, [value & 0xFFFF, width, 0x2222, 7, DEST], {CSMODE: 0, **screen(8)}, limit=2_000_000)     # one digit cell counts to 32768
        return r.cells(DEST, width + 1)

    def test_negative_numbers(self):
        rows = [(-5, 3, [0x006F, 0x0087, 0x00AF]), (-32768, 2, [0x006F, 0x0087]), (-32768, 3, [0x006F, 0x66E7, 0x00C7]),
                (-32768, 5, [0x006F, 0x0187, 0x00BF, 0x00B7, 0x00C7])]
        for target in (0x18AD, 0x18C5):
            for value, width, want in rows:
                if value == -5 and target == 0x18C5:
                    want = [0x006F, 0x0007, 0x00AF]     # a leading blank
                with self.subTest(target=hex(target), value=value, width=width):
                    self.assertEqual(self.cells(target, value, width), want + [0x1555])


class PrintNumberCells(unittest.TestCase):
    """print_num_zero ($18AD) and print_num_space ($18C5): the attribute R3's bits 13 and 15, and the state on return."""

    def run_call(self, target, value, width, r3, mode=0):
        mem = {CSMODE: mode, **screen(8)}
        return cp1610.call(IMAGE, target, [value & 0xFFFF, width, 0x2222, r3, DEST], mem, flags=0b1010 if mode else 0b1011)      # S and O set on entry, C the opposite of what it must leave

    def check(self, value, width, r3, mode, zero, space):
        for target, want in ((0x18AD, zero), (0x18C5, space)):
            with self.subTest(target=hex(target), value=value, r3=hex(r3), mode=mode):
                self.assertEqual(self.run_call(target, value, width, r3, mode).cells(DEST, width + 1), want + [0x1555] * (width + 1 - len(want)))

    def test_bit_13_is_kept_in_the_first_cell_only(self):
        self.check(42, 4, 0x2007, 0, [0x2087, 0x0087, 0x00A7, 0x0097], [0x2007, 0x0007, 0x00A7, 0x0097])
        self.check(-5, 3, 0x2007, 0, [0x206F, 0x0087, 0x00AF], [0x206F, 0x0007, 0x00AF])
        self.check(42, 2, 0x2007, 0, [0x20A7, 0x0097], [0x20A7, 0x0097])

    def test_bit_13_stays_with_the_mode_bit(self):
        self.check(42, 4, 0x2007, 1, [0x2087, 0x2087, 0x20A7, 0x2097], [0x2007, 0x2007, 0x20A7, 0x2097])

    def test_bit_15_drops_the_leading_cells(self):
        self.check(42, 4, 0xA007, 0, [0xA0A7, 0x8097], [0xA0A7, 0x8097])
        self.check(0, 3, 0xA007, 0, [0xA087], [0xA087])
        self.check(-5, 3, 0xA007, 0, [0xA06F, 0x80AF], [0xA06F, 0x80AF])
        self.check(105, 4, 0x8007, 0, [0x808F, 0x8087, 0x80AF], [0x808F, 0x8087, 0x80AF])

    def test_state_on_return(self):
        for target in (0x18AD, 0x18C5):
            for mode, flags in ((0, "Z"), (1, "ZC")):
                for value, width, r3 in ((42, 4, 0x2007), (-5, 3, 0xA007), (7, 2, 7), (-32768, 5, 7)):
                    with self.subTest(target=hex(target), mode=mode, value=value, r3=hex(r3)):
                        res = self.run_call(target, value, width, r3, mode)
                        self.assertEqual(list(res.r[:5]), [0, width, 0x2222, r3, DEST])
                        self.assertEqual(res.flags, flags)


class PrintNumberLeft(unittest.TestCase):
    """$189E: R1 cells get R3, then the number in R0 is printed from the left."""

    def run_call(self, value, cells, r3=0x2007, mode=0):
        mem = {CSMODE: mode, **screen(8)}
        return cp1610.call(IMAGE, 0x189E, [value & 0xFFFF, cells, 0x2222, r3, DEST], mem)

    def test_cells_with_the_mode_bit_set(self):
        self.assertEqual(self.run_call(42, 4, mode=1).cells(DEST, 5), [0xA0A7, 0xA097, 0x2007, 0x2007, 0x1555])

    def test_cells(self):
        for value, cells, r3, mode, want in (
                (42, 4, 0x2007, 0, [0xA0A7, 0x8097, 0x0007, 0x0007]),
                (42, 4, 0x2007, 1, [0xA0A7, 0xA097, 0x2007, 0x2007]),
                (123, 3, 0x2007, 0, [0xA08F, 0x8097, 0x809F]),
                (-5, 3, 0x2007, 0, [0xA06F, 0x80AF, 0x0007]),
                (5, 3, 0xA007, 0, [0xA0AF, 0x8007, 0x8007])):
            with self.subTest(value=value, cells=cells, r3=r3, mode=mode):
                self.assertEqual(self.run_call(value, cells, r3, mode).cells(DEST, cells + 1), want + [0x1555])

    def test_flags_and_r5_on_return(self):
        for mode, flags, r5 in ((0, "Z", 0xDFFF), (1, "ZC", 0x18F9)):
            for value, cells in ((0, 1), (42, 4), (-5, 3), (123, 3)):
                with self.subTest(mode=mode, value=value, cells=cells):
                    res = self.run_call(value, cells, mode=mode)
                    self.assertEqual((res.flags, res.r[5]), (flags, r5))

    def test_registers_on_return(self):
        for mode in (0, 1):
            for r3 in (0x2007, 0xA007, 0x1007):
                with self.subTest(mode=mode, r3=r3):
                    self.assertEqual(list(self.run_call(-42, 4, r3, mode).r[:5]), [0, 4, 0x2222, r3, DEST])


class Multiply(unittest.TestCase):
    """$1DDC: R2 = the signed product of R0 and R1, low 16 bits; R1 = 0; R0 = |R0| shifted left by the bit length of |R1|; R3 to R5 kept. $1DDB: R0 squared."""

    def check(self, target, a, b, r0, r2):
        r = cp1610.call(IMAGE, target, [word(a), word(b), 0x5555, 0x3333, 0x4444]).r
        self.assertEqual(list(r[:5]), [word(r0), 0, word(r2), 0x3333, 0x4444])
        self.assertEqual(r[5], AFTER_STUB)

    def test_multiply(self):
        for a, b, r0, r2 in ((12, 13, 0x00C0, 0x009C), (300, 200, 0x2C00, 0xEA60), (0x7FFF, 0x7FFF, 0x8000, 1), (0, 5, 0, 0), (5, 0, 5, 0), (-5, 0, 5, 0),
                             (-1, 3, 4, -3), (3, -1, 6, -3), (-1, -1, 2, 1), (100, -1, 0x00C8, -100), (-1, -2, 4, 2), (-32767, 2, 0xFFFC, 2), (2, -32767, 0, 2),
                             (-32767, -32767, 0x8000, 1), (-1, -32767, 0x8000, 0x7FFF), (0x8000, 1, 0, 0x8000), (0x8000, 3, 0, 0x8000), (0x8000, -1, 0, 0x8000),
                             (0x8000, 0, 0x8000, 0)):
            with self.subTest(a=a, b=b):
                self.check(0x1DDC, a, b, r0, r2)

    def test_multiply_sets_the_carry_only_for_one_negative_factor_and_a_zero_low_word(self):
        for a, b, carry in ((-32768, 2, True), (256, -256, True), (-5, 0, True), (0, -5, True), (256, 256, False), (-256, -256, False), (0, 5, False),
                            (5, 0, False), (0, 0, False), (-1, 3, False), (3, -1, False), (-1, -1, False), (3, 4, False)):
            for flags in (0, 1):
                with self.subTest(a=a, b=b, flags=flags):
                    r = cp1610.call(IMAGE, 0x1DDC, [word(a), word(b)], flags=flags)
                    self.assertEqual("C" in r.flags, carry)

    def test_square(self):
        for a, r0, r2 in ((0, 0, 0), (1, 2, 1), (3, 0x0C, 9), (100, 0x3200, 0x2710), (255, 0xFF00, 0xFE01), (256, 0, 0), (0x7FFF, 0x8000, 1), (0x5555, 0x8000, 0x8E39),
                          (-1, 2, 1), (-100, 0x3200, 0x2710), (-32767, 0x8000, 1), (0x8613, 0x8000, 0xE569)):
            with self.subTest(a=a):
                self.check(0x1DDB, a, 0x1111, r0, r2)


class Divide(unittest.TestCase):
    """$1DF8: R1 = N over R2 = D, both signed: E = N + floor(D / 2) wrapped; R0 = |E| // |D| signed by E and D, R1 = |E| % |D|, R2 = |D|."""

    def run_call(self, n, d):
        return cp1610.call(IMAGE, 0x1DF8, [0x5555, word(n), word(d), 0x3333, 0x4444])

    def test_results(self):
        for n, d, q, rem, mag in ((100, 7, 14, 5, 7), (-100, 7, -13, 6, 7), (100, -7, -13, 5, 7), (-100, -7, 14, 6, 7), (0, -1, 1, 0, 1),
                                  (100, 0x8001, 0, 16284, 0x7FFF), (0xBFFF, 0x8001, -1, 0, 0x7FFF), (30000, 0x7FFF, 0, 19153, 0x7FFF)):
            with self.subTest(n=n, d=d):
                self.assertEqual(list(self.run_call(n, d).r[:5]), [word(q), rem, mag, 0x3333, 0x4444])

    def test_by_zero_keeps_n(self):
        self.assertEqual(list(self.run_call(100, 0).r[:5]), [0, 100, 0, 0x3333, 0x4444])

    def test_unpinned_inputs_return(self):
        for n, d in ((5, 0x8000), (0x8000, 1), (0x7FFF, 2)):
            with self.subTest(n=n, d=d):
                self.run_call(n, d)

    def test_cycles_stay(self):
        for n, d, want in ((100, 7, 1500), (-100, 7, 1508), (100, -7, 1508), (-100, -7, 1508), (100, 0, 454)):     # by 0: 18 more than 0.2.1, the way to it goes by the truncated entry's word
            with self.subTest(n=n, d=d):
                self.assertEqual(self.run_call(n, d).cycles, want)

class NotePeriods(unittest.TestCase):
    """The tune entries' note periods: ((E[n mod 12] >> (n div 12 + 1)) + 1) >> 1 with E[0] = 3421, checked on three worked notes."""

    def period(self, note):
        start = [0x275] + cp1610.jsr_r5(0x1B27) + [note << 4 | 1, 0]     # pshr r5, jsr r5,tune_flute, one note, end
        mem = {0x7100 + i: w for i, w in enumerate(start)}
        mem[0x0147] = 1
        mem = cp1610.call(IMAGE, 0x7100, [], mem).mem
        for _ in range(2):                                              # the start loads the tick counter with 2
            mem = cp1610.call(IMAGE, 0x1ABD, [], {a: v for a, v in mem.items() if a < 0x1000 or a >= 0x7000 or 0x2000 <= a < 0x5000}).mem
        return mem.get(0x01F4, 0) << 8 | mem.get(0x01F0, 0)

    def test_the_worked_notes(self):
        for note, want in ((1, 807), (2, 762), (3, 719), (12, 428), (13, 404), (36, 107)):
            with self.subTest(note=note):
                self.assertEqual(self.period(note), want)


if __name__ == "__main__":
    unittest.main()
