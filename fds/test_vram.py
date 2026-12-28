# SPDX-License-Identifier: MPL-2.0
"""The VRAM string calls, the buffer full above all, run on the built image."""
import unittest

import drivesim

ONE, MANY = 0xE8D2, 0xE8E1
READY = ONE + 9                          # PrepareVRAMString entered with its parameters already in $00-$04
TEXT = 0x7000                           # one page holds every text here: a read across a page costs a cycle more
E = 7                                   # what the buffer already holds
IMAGE = b""


def setUpModule():
    global IMAGE
    IMAGE = drivesim.build_image()


def run(target, limit, length, size=None):
    """One call with the buffer limit at `$0300`. `size` is the Strings table's first byte."""
    m = drivesim.Machine(IMAGE, [])
    m.write(0x0300, limit)
    m.write(0x0301, E)
    for i in range(256):
        m.write(TEXT + i, 0x20 + i % 0x40)
    if size is not None:
        m.write(TEXT, size)
    pointer = bytes([TEXT & 0xFF, TEXT >> 8])
    return m, m.call(target, pointer, a=0x21, x=0x08, y=length)


def run_ready(limit, length):
    """The same call as `run(ONE, ...)`, its parameters put in $00-$04 by the caller."""
    m = drivesim.Machine(IMAGE, [])
    m.write(0x0300, limit)
    m.write(0x0301, E)
    for i in range(256):
        m.write(TEXT + i, 0x20 + i % 0x40)
    for i, v in enumerate((TEXT & 0xFF, TEXT >> 8, 0x08, 0x21, length)):
        m.write(i, v)
    return m, m.call(READY, a=0x99, x=0x99, y=0x99)


class ReadyEntryTest(unittest.TestCase):
    def same(self, limit, length):
        (by_call, a), (ready, b) = run(ONE, limit, length), run_ready(limit, length)
        self.assertEqual((b.a, b.x, b.y), (a.a, a.x, a.y))
        self.assertEqual(ready.ram[0x300:0x400], by_call.ram[0x300:0x400])
        # $05/$06 are the pointer fetch's scratch: only a string that fits writes them again (both 0)
        self.assertEqual(ready.ram[0:7 if a.a == 0xFF else 5], by_call.ram[0:7 if a.a == 0xFF else 5])
        self.assertEqual(b.cycles, a.cycles - 79)           # the parameter fetch is what it skips

    def test_a_string_that_fits(self):
        _, call = run_ready(0xFF, 3)
        self.assertEqual((call.a, call.x, call.y, call.cycles), (0xFF, E + 6, 2, 268))
        for n in (1, 2, 3, 15):
            with self.subTest(n=n):
                self.same(0xFF, n)

    def test_a_full_buffer(self):
        for n in (1, 5):
            for j in range(0, n + 4):
                with self.subTest(n=n, j=j):
                    self.same(E + j, n)


class FullBufferTest(unittest.TestCase):
    def check(self, m, call, end, y, cycles):
        self.assertEqual((call.a, call.x, m.ram[0x301], m.ram[0x302 + end]), (1, end, end, 0xFF))
        self.assertEqual((call.y, call.cycles), (y, cycles))

    def test_strings_that_fit_keep_their_cost(self):
        for n in (1, 2, 15):
            m, call = run(ONE, 0xFF, n)
            self.assertEqual((call.a, call.x, call.y, call.cycles), (0xFF, E + n + 3, n - 1, 224 + 41 * n))
            for rows in (1, 3):
                m, call = run(MANY, 0xFF, 0, rows << 4 | n)
                self.assertEqual((call.a, call.x, call.y, call.cycles), (0xFF, E + rows * (n + 3), rows * n, 119 + rows * (120 + 41 * n)))

    def test_one_string(self):
        for n in (1, 2, 5, 9):
            for j in range(1, n + 4):
                cost = {1: 142, 2: 171, 3: 203}.get(j, 244 + 41 * (j - 4)) - (j == n + 3)
                with self.subTest(n=n, j=j):
                    self.check(*run(ONE, E + j, n), E, (max(0, j - 3) - 1) % 256, cost)

    def test_a_buffer_with_no_room_at_all(self):
        for target, size, y, cycles in ((ONE, None, 0xFF, 142), (MANY, 0x25, 0, 157)):
            for limit in (E, E - 3):
                with self.subTest(target=hex(target), limit=limit):
                    self.check(*run(target, limit, 5, size), E, y, cycles)

    def test_strings(self):
        for n in (1, 2, 5, 15):
            for rows in (0, 1, 3):
                for j in range(1, n + 4):
                    t = {1: 157, 2: 186}.get(j, 218 + 41 * (j - 3)) - (j == n + 3)
                    with self.subTest(n=n, rows=rows, j=j):
                        self.check(*run(MANY, E + rows * (n + 3) + j, 0, (rows + 1) << 4 | n), E + rows * (n + 3),
                                   (rows * n + max(0, j - 3)) % 256, rows * (120 + 41 * n) + t)


if __name__ == "__main__":
    unittest.main()
