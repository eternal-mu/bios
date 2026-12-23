# SPDX-License-Identifier: MPL-2.0
"""What carts read out of the image as data: the page-2 presets, the first glyph bytes, the reset-tail start."""
import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
IMAGE = os.path.join(HERE, "..", "prebuilt", "5200.bin")
BASE = 0xF800


def rom():
    with open(IMAGE, "rb") as f:
        return f.read()


def labels():
    """Label addresses from the committed build's source: only the five pinned routines are needed here, read from pins.toml."""
    text = open(os.path.join(HERE, "..", "pins.toml")).read()
    return {m.group(1): int(m.group(2), 16) for m in re.finditer(r'name = "(\w+)".*?\naddress = (0x[0-9A-Fa-f]+)', text, re.S)}


class ImageContract(unittest.TestCase):
    def test_page2_presets_are_readable_at_fe95(self):
        pins = labels()
        img = rom()
        words = [int.from_bytes(img[0xFE95 - BASE + 2 * i:0xFE95 - BASE + 2 * i + 2], "little") for i in range(6)]
        want = [pins["SYSIRQ"], pins["SYSVBL"], pins["XITVBL"], pins["OSDLI"], pins["SYSKBD"], pins["XITVBL"]]
        self.assertEqual(words, want)

    def test_first_16_bytes_of_the_character_set_are_00_or_18(self):
        self.assertLessEqual(set(rom()[:16]), {0x00, 0x18})

    def test_reset_tail_start_is_a_lone_rts(self):
        img = rom()
        start = 0xFD58
        self.assertEqual(img[start - BASE], 0x60)
        self.assertGreaterEqual(len(img) - (start - BASE), 337)


if __name__ == "__main__":
    unittest.main()
