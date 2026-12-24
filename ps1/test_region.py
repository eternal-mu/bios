# SPDX-License-Identifier: MPL-2.0
"""The console's region from its video clock (src/boot/region.c). The figures are psx-spx's, "GPU Timings": each console keeps its own region's
video clock in either video mode, and a PAL-mode scanline is 3406 of its cycles."""
import unittest

import hostc

CPU_HZ = 33868800
CLOCKS = {"ntsc": 53693175, "pal": 53203425}
LINES = 200


def ticks(console):
    """CPU clock / 8 ticks in LINES scanlines of the PAL video mode."""
    return round(3406 / CLOCKS[console] * CPU_HZ * LINES / 8)


class Region(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = hostc.load("src/boot/region.c")

    def pal(self, n):
        return self.lib.clock_is_pal(n)

    def test_a_pal_console_is_pal_with_the_counters_a_little_out_either_way(self):
        for off in (-150, 0, 150):
            self.assertEqual(self.pal(ticks("pal") + off), 1, off)

    def test_a_pal_line_timed_half_a_percent_short_is_still_pal(self):
        self.assertEqual(self.pal(ticks("pal") - 300), 1)

    def test_an_ntsc_console_is_not(self):
        for off in (-150, 0, 150):
            self.assertEqual(self.pal(ticks("ntsc") + off), 0, off)

    def test_a_count_neither_console_gives_is_ntsc(self):
        for n in (0, ticks("ntsc") // 2, ticks("pal") + 1000, 0xffff):
            self.assertEqual(self.pal(n), 0, n)


if __name__ == "__main__":
    unittest.main()
