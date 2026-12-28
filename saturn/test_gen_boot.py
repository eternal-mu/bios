# SPDX-License-Identifier: MPL-2.0
"""The boot picture's generator: the modern startup on the retro beats, as rectangles of the 4 bit per dot bitmap."""
import re
import unittest

import gen_boot

mb = gen_boot.mb


def table(text, name):
    body = re.search(r"\b%s(?:\[\w*\])+ = \{(.*?)\};" % name, text, re.S)
    return [int(v, 0) for v in re.findall(r"-?(?:0x[0-9a-fA-F]+|\d+)", body.group(1))]


def define(text, name):
    return int(re.search(r"#define %s (\w+)" % name, text).group(1), 0)


class Header(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = gen_boot.header()

    def blit(self, screen, i):
        rects, words = table(self.text, "art_rects"), table(self.text, "art_pixels")
        x, y, w, h, at = rects[5 * i:5 * i + 5]
        self.assertEqual((x % 4, w % 4), (0, 0))
        for row in range(h):
            for k in range(w // 4):
                word = words[at + row * (w // 4) + k]
                for dot in range(4):
                    screen[(x + 4 * k + dot, y + row)] = word >> (12 - 4 * dot) & 15

    def test_the_length_is_the_brand_animation_and_half_a_second(self):
        got = [define(self.text, n) for n in ("ANIM_FRAMES_NTSC", "HOLD_FRAMES_NTSC", "ANIM_FRAMES_PAL", "HOLD_FRAMES_PAL")]
        self.assertEqual(got, [len(mb.states(60)), 30, len(mb.states(50)), 25])

    def test_the_colours_the_screen_s_text_uses_stay_where_they_were(self):
        palette = table(self.text, "art_palette")
        self.assertEqual(len(palette), 16)
        self.assertEqual([palette[i] for i in (0, 3, 4)], [define(self.text, n) for n in ("COL_BACK", "COL_TEXT", "COL_ACCENT")])

    def test_both_rates_end_at_the_finished_picture(self):
        target = gen_boot.target()
        ground = table(self.text, "art_finished")[0]
        for rate in ("ntsc", "pal"):
            draw, upto = table(self.text, "art_draw_" + rate), table(self.text, "art_upto_" + rate)
            self.assertEqual((upto[0], upto[-1]), (0, len(draw)))
            screen = {}
            self.blit(screen, ground)
            for i in draw:
                self.blit(screen, i)
            self.assertEqual([p for p, c in screen.items() if c != target[p[1]][p[0]]][:5], [], rate)

    def test_the_finished_picture_can_be_drawn_at_once(self):
        screen = {}
        for i in table(self.text, "art_finished"):
            self.blit(screen, i)
        target = gen_boot.target()
        self.assertEqual([p for p, c in screen.items() if c != target[p[1]][p[0]]][:5], [])
        self.assertEqual([(x, y) for y, row in enumerate(target) for x, c in enumerate(row) if c and (x, y) not in screen], [])

    def test_the_text_rows_and_below_stay_the_back_colour(self):
        target = gen_boot.target()
        self.assertEqual({c for row in target[gen_boot.LIGHT_END:] for c in row}, {0})
        self.assertNotEqual({c for row in target[:gen_boot.LIGHT_END] for c in row}, {0})
        self.assertLessEqual(gen_boot.LIGHT_END, 160)                           # the first line of the screen's text


if __name__ == "__main__":
    unittest.main()
