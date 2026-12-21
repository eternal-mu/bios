# SPDX-License-Identifier: MPL-2.0
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gen_boot as g  # noqa: E402


def block(text, label):
    """The bytes of the .byte lines after `label:` up to the next label or blank line."""
    lines = text.split("\n")
    i = next(k for k, l in enumerate(lines) if l.startswith(label + ":"))
    out = []
    for l in lines[i + 1:]:
        if not l.startswith("\t.byte"):
            break
        out += [int(v, 16) for v in re.findall(r"0x([0-9A-F]{2})", l)]
    return out


def equs(text):
    return {m.group(1): int(m.group(2), 0) for m in re.finditer(r"\.equ (\w+), (0x[0-9A-Fa-f]+|\d+)", text)}


class GenBoot(unittest.TestCase):
    def setUp(self):
        self.text = g.build_inc()
        self.eq = equs(self.text)

    def test_char_block_is_96_patterns_of_8_bytes(self):
        self.assertEqual(len(block(self.text, "br_chars")), 8 * (g.LAST_CODE - g.FIRST_CODE + 1))

    def test_space_is_blank_and_letters_are_not(self):
        chars = block(self.text, "br_chars")
        pat = lambda c: chars[(c - g.FIRST_CODE) * 8:(c - g.FIRST_CODE) * 8 + 8]
        self.assertEqual(pat(32), [0] * 8)
        for c in list(range(48, 58)) + list(range(65, 91)):
            self.assertTrue(any(pat(c)), c)
        for c in (29, 30, 31):
            self.assertTrue(any(pat(c)), c)       # the three own tiles

    def test_frame_records_end_with_full_bars_and_the_last_word_step(self):
        recs = g.frame_records()
        self.assertEqual(len(recs), g.FRAMES)
        self.assertEqual(recs[0][:4], [0, 0, 0, 0])
        self.assertEqual(recs[0][4], 0)        # the word is hidden at first
        self.assertEqual(recs[-1][4], 4)
        self.assertEqual(recs[-1][:4], [w for (_, _, w, _) in g.brand.RECTS])
        for r in recs:
            self.assertTrue(all(0 <= v <= 255 for v in r))

    def test_frames_table_matches_constants(self):
        self.assertEqual(len(block(self.text, "br_frames")), self.eq["BR_FRAMES"] * self.eq["BR_REC_SIZE"])
        self.assertEqual(len(block(self.text, "br_word_tiles")), 16 * self.eq["BR_WORD_COLS"])

    def test_colour_table_has_32_groups_and_codes_fit_the_pattern_table(self):
        self.assertEqual(len(block(self.text, "br_colours")), 32)
        self.assertLessEqual(self.eq["BR_WORD_CODE"] + 2 * self.eq["BR_WORD_COLS"], 256)
        self.assertEqual(len(block(self.text, "br_word_colours")), 4)

    def test_deterministic(self):
        self.assertEqual(self.text, g.build_inc())


if __name__ == "__main__":
    unittest.main()
