# SPDX-License-Identifier: MPL-2.0
import os
import subprocess
import tempfile
import unittest

import gen


class ZoomTable(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.t = gen.table()
        cls.h = cls.t[:65536]

    def row(self, s):
        return self.h[s * 256:(s + 1) * 256]

    def test_size_and_halves(self):
        self.assertEqual(len(self.t), 131072)
        self.assertEqual(self.t[:65536], self.t[65536:])

    def test_row_255_is_identity(self):
        self.assertEqual(self.row(255), bytes(range(256)))

    def test_each_row_adds_one_line(self):
        prev = set()
        p = gen.rank()
        for s in range(256):
            cur = set(self.row(s)[: s + 1])
            self.assertEqual(len(cur), s + 1)
            self.assertEqual(cur - prev, {p[s]})
            self.assertTrue(prev <= cur)
            self.assertEqual(list(self.row(s)[: s + 1]), sorted(cur))
            prev = cur

    def test_padding(self):
        for s in range(255):
            self.assertEqual(self.row(s)[s + 1:], b"\xff" * (255 - s))

    def test_rank_is_bijection(self):
        self.assertEqual(sorted(gen.rank()), list(range(256)))

    def test_rank_nibble_form(self):
        r4 = lambda v: int(f"{v:04b}"[::-1], 2)
        for k in range(256):
            self.assertEqual(gen.rank()[k], (r4((k & 15) ^ 1) << 4) | r4((k >> 4) ^ 1))

    def test_build_script(self):
        here = os.path.dirname(os.path.abspath(__file__))
        with tempfile.TemporaryDirectory() as d:
            subprocess.run([os.path.join(here, "build.sh"), d], check=True, stdout=subprocess.DEVNULL)
            with open(os.path.join(d, "000-lo.lo"), "rb") as f:
                self.assertEqual(f.read(), self.t)


if __name__ == "__main__":
    unittest.main()
