# SPDX-License-Identifier: MPL-2.0
"""The boot picture's generator: the modern startup on the retro beats, as patches over a ground the GPU shades."""
import re
import unittest

import gen_boot

mb = gen_boot.mb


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

    def replay(self, rate, frames):
        """The mark and word areas after `frames` frames of patches over the ground, as the console draws them."""
        clut, pixels, rects = table(self.text, "art_clut"), table(self.text, "art_pixels"), table(self.text, "art_rects")
        draw, upto = table(self.text, "art_draw_" + rate), table(self.text, "art_upto_" + rate)
        screen = {}
        for f in range(frames):
            for i in draw[upto[f]:upto[f + 1]]:
                x, y, w, h, at = rects[5 * i:5 * i + 5]
                self.assertEqual(w % 2, 0)
                for k in range(w * h):
                    screen[(x + k % w, y + k // w)] = clut[pixels[at + k]]
        return screen

    def test_the_patches_end_at_the_finished_picture_in_both_rates(self):
        target = gen_boot.target()
        for rate, frames in (("ntsc", 90), ("pal", 75)):
            screen = self.replay(rate, frames)
            wrong = [p for p, c in screen.items() if c != gen_boot.halfword(target[p[1]][p[0]])]
            self.assertEqual(wrong[:5], [], rate)
            drawn = set(screen)
            for y, row in enumerate(target):                  # and nothing the picture needs is left to the ground
                for x, c in enumerate(row):
                    if (x, y) not in drawn:
                        self.assertLessEqual(max(abs(a - b) for a, b in zip(c, gen_boot.ground15(x, y))), 1, (rate, x, y))

    def test_nothing_is_drawn_after_the_last_change(self):
        for rate, states in (("ntsc", mb.states(60)), ("pal", mb.states(50))):
            upto = table(self.text, "art_upto_" + rate)
            self.assertEqual(upto[0], 0)
            self.assertEqual(len(set(upto[len(states):])), 1, rate)

    def test_the_colours_fit_one_table_and_the_picture_fits_the_image(self):
        self.assertLessEqual(len(table(self.text, "art_clut")), 256)
        self.assertLess(len(table(self.text, "art_pixels")), 300 * 1024)

    def test_the_ground_is_a_grid_of_shaded_corners_with_a_centre_light(self):
        grid = table(self.text, "art_ground")
        cols, rows = define(self.text, "ART_GRID_X"), define(self.text, "ART_GRID_Y")
        self.assertEqual(len(grid), (cols + 1) * (rows + 1))
        self.assertGreater(grid[(rows // 2) * (cols + 1) + cols // 2] >> 8 & 255, grid[0] >> 8 & 255)


class Layout(unittest.TestCase):
    def test_the_message_is_below_the_word_and_on_the_screen(self):
        lay = gen_boot.layout(480)
        self.assertGreaterEqual(lay["message_y"], gen_boot.LOOK.word_box()[3])
        self.assertLessEqual(lay["message_y"] + 8 * lay["message_px"], 480)


if __name__ == "__main__":
    unittest.main()
