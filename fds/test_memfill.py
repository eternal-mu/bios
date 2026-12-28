# SPDX-License-Identifier: MPL-2.0
"""MemFill's cost and returns on both page orders, run on the built image."""
import unittest

import drivesim

MEMFILL = 0xEAD2
C, Z, V, N = 0x01, 0x02, 0x40, 0x80
IMAGE = b""


def setUpModule():
    global IMAGE
    IMAGE = drivesim.build_image()


def run(first, last, value):
    """One call. A fill with the first page above the last goes through page zero and the pointer in it: with a zero fill the pointer survives."""
    m = drivesim.Machine(IMAGE, [])
    return m, m.call(MEMFILL, a=value, x=first, y=last)


def model(first, last, value, n):
    """What the contract says the fill writes: n pages through the pointer in $00/$01, offset 0 first and then $FF down, the page one less after each."""
    m = drivesim.Machine(IMAGE, [])
    m.write(0x01, last)
    m.write(0x00, 0)
    for _ in range(n):
        for offset in (0, *range(255, 0, -1)):
            m.write((m.read(0) + 256 * m.read(1) + offset) & 0xFFFF, value)
        m.write(0x01, (m.read(1) - 1) & 0xFF)
    return m


class MemFillTest(unittest.TestCase):
    def check(self, first, last, value, carry):
        m, call = run(first, last, value)
        n = (last - first + 1) % 256
        self.assertEqual((call.cycles, call.a, call.x, call.y), (29 + 2825 * n, value, 0, 0))
        self.assertEqual(m.p & (C | Z | V | N), Z | carry)
        return m

    def test_the_first_page_above_the_last(self):
        for first in (0xFF, 0xF0, 0xE1):                     # 2, 17 and 32 pages
            with self.subTest(first=hex(first)):
                self.check(first, 0x00, 0x00, C)

    def test_the_first_page_not_above_the_last(self):
        for first, last in ((0x60, 0x60), (0x60, 0x61), (0x60, 0x70), (0x03, 0x07)):
            with self.subTest(first=hex(first), last=hex(last)):
                m = self.check(first, last, 0x5A, 0)
                for page in range(first, last + 1):
                    self.assertEqual({m.read(page * 0x100 + i) for i in range(256)}, {0x5A})


    def test_a_fill_that_writes_over_its_own_pointer_still_writes_every_page_and_comes_back(self):
        # the pointer at $00/$01 is read at every store and the fill goes through it, so where it writes moves; the number of pages does not
        for value in (0x01, 0x70, 0xA5):
            for first, last in ((0xFF, 0x00), (0xFE, 0x00), (0xF0, 0x00), (0x00, 0x00)):                     # page 1, the stack, is not among them
                with self.subTest(value=hex(value), first=hex(first), last=hex(last)):
                    n = (last - first + 1) % 256
                    want = model(first, last, value, n)
                    m, call = run(first, last, value)
                    self.assertEqual((call.cycles, call.a, call.x, call.y), (29 + 2825 * n, value, 0, 0))
                    self.assertEqual(m.p & (C | Z | V | N), Z | (C if first > last else 0))
                    self.assertEqual(m.ram[:0x1F0], want.ram[:0x1F0])            # above: the call's own return address
                    self.assertEqual(m.ram[0x200:], want.ram[0x200:])
                    self.assertEqual(m.prg[0x100:], want.prg[0x100:])            # below: the calling code


if __name__ == "__main__":
    unittest.main()
