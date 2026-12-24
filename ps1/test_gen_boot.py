# SPDX-License-Identifier: MPL-2.0
"""The boot picture's generator: full brand length plus the hold, the finished picture, the layout the harness reads."""
import re
import unittest

import gen_boot


def table(text, name):
    body = re.search(r"\b%s(?:\[\w*\])+ = \{(.*?)\};" % name, text, re.S)
    return [int(v, 0) for v in re.findall(r"0x[0-9a-fA-F]+|\d+", body.group(1))]


def define(text, name):
    return int(re.search(r"#define %s (\w+)" % name, text).group(1), 0)


class Header(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = gen_boot.header()

    def test_the_length_is_the_brand_animation_and_half_a_second(self):
        self.assertEqual((define(self.text, "ART_FRAMES_NTSC"), define(self.text, "ART_FRAMES_PAL")), (90, 75))

    def test_the_bars_end_at_full_width_in_both_rates(self):
        full = [w * 2 for _, _, w, _ in gen_boot.brand_core.RECTS]
        for name in ("art_bars_ntsc", "art_bars_pal"):
            widths = table(self.text, name)
            self.assertEqual(widths[-4:], full, name)
            self.assertEqual(widths[:4], [0, 0, 0, 0], name)

    def test_the_word_steps_start_at_none_and_end_at_the_fourth(self):
        for name, frames in (("art_word_ntsc", 90), ("art_word_pal", 75)):
            steps = table(self.text, name)
            self.assertEqual((len(steps), steps[0], steps[-1]), (frames, 0, 4), name)

    def test_the_ground_is_the_palettes_in_the_gpus_byte_order(self):
        self.assertEqual(define(self.text, "ART_GROUND"), 0x0a1107)

    def test_the_word_is_the_fonts_runs_inside_the_screen(self):
        runs = table(self.text, "art_word_runs")
        lay = gen_boot.layout(480)
        right = max(lay["word_x"] + (runs[i] + runs[i + 2]) * lay["word_px"] for i in range(0, len(runs), 3))
        self.assertLessEqual(right, 640 - lay["word_x"])
        self.assertEqual(sum(runs[i + 2] for i in range(0, len(runs), 3)), sum(r.count("X") for r in gen_boot.brand_core.word_rows()))


class Layout(unittest.TestCase):
    def test_the_message_is_below_the_word_and_on_the_screen(self):
        lay = gen_boot.layout(480)
        self.assertGreaterEqual(lay["message_y"], lay["word_y"] + 7 * lay["word_px"])
        self.assertLessEqual(lay["message_y"] + 8 * lay["message_px"], 480)

    def test_it_scales_with_the_height_asked_for(self):
        self.assertEqual(gen_boot.layout(240)["message_y"], gen_boot.layout(480)["message_y"] // 2)


if __name__ == "__main__":
    unittest.main()
