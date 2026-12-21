# SPDX-License-Identifier: MPL-2.0
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import charset_check as c  # noqa: E402
import gen_boot as g  # noqa: E402


class CharsetCheck(unittest.TestCase):
    def image(self):
        return bytearray(g.charset() + b"\xff" * 1024)

    def test_whole_set_passes(self):
        self.assertEqual(c.differences(bytes(self.image())), [])

    def test_a_table_in_a_graphic_glyph_is_caught(self):
        im = self.image()
        im[0x49 * 8:0x49 * 8 + 3] = b"\x01\x02\x03"
        self.assertEqual(c.differences(bytes(im)), [0x49])

    def test_wrong_size_fails_every_glyph(self):
        self.assertEqual(len(c.differences(b"\x00" * 100)), 128)

    def test_the_committed_image_is_whole(self):
        p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "prebuilt", "5200.bin")
        self.assertEqual(c.differences(open(p, "rb").read()), [])


if __name__ == "__main__":
    unittest.main()
