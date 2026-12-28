# SPDX-License-Identifier: MPL-2.0
"""The modern startup, converted for a system's picture: the facts come from the committed brand files and the retro beats."""
import os
import sys
import unittest
from fractions import Fraction

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import brand_core  # noqa: E402
import modern_boot as mb  # noqa: E402

GROUND, CENTRE, LIGHT = (7, 17, 10), (10, 32, 16), (241, 247, 240)
FULL = [r[2] for r in brand_core.RECTS]


def near(a, b, t=6):
    return all(abs(x - y) <= t for x, y in zip(a, b))


class Source(unittest.TestCase):
    def test_the_wordmark_is_the_plex_outlines_of_the_brand_export(self):
        glyphs = mb.word_outlines()
        self.assertEqual(len(glyphs), len(brand_core.WORD))
        xs = [x for g in glyphs for contour in g for x, _ in contour]
        ys = [y for g in glyphs for contour in g for _, y in contour]
        self.assertAlmostEqual((min(xs) + max(xs)) / 2, 320, delta=4)
        self.assertAlmostEqual(max(ys), 286, delta=2)            # the baseline of the 640x448 design
        self.assertTrue(250 < min(ys) < 260)                     # ascenders of the 44 px face

    def test_colours_come_from_the_tokens(self):
        self.assertEqual(mb.colours(), {"primary": (35, 145, 63), "glow": (84, 204, 113), "ground": GROUND, "centre": CENTRE, "light": LIGHT})


class Picture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.look = mb.Look(320, 224)
        cls.done = cls.look.render(FULL, 3)

    def at(self, x, y):
        return self.done[y][x]

    def test_the_size_is_the_systems(self):
        self.assertEqual((len(self.done), len(self.done[0])), (224, 320))
        full = mb.Look(640, 448).render(FULL, 3)
        self.assertEqual((len(full), len(full[0]), len(full[0][0])), (448, 640, 3))

    def test_the_ground_has_a_soft_centre_light(self):
        self.assertTrue(near(self.at(0, 223), GROUND, 1))
        self.assertGreater(self.at(20, 94)[1], self.at(0, 223)[1])

    def test_the_mark_sits_where_the_design_puts_it_with_a_gradient(self):
        # design: the 64 grid at (256, 84) scaled by 2, here halved: bar 0 is x 132..188, y 48..60
        left, right = self.at(134, 54), self.at(185, 54)
        self.assertGreater(right[1], left[1] + 15)
        self.assertGreater(left[1], 120)
        self.assertGreater(self.at(137, 93)[1], 120)          # the two short bars of the bottom row, and ground between them
        self.assertLess(self.at(160, 93)[1], 60)

    def test_the_bar_ends_are_rounded_and_smooth(self):
        corner, edge = self.at(132, 48), self.at(140, 54)
        self.assertLess(corner[1], edge[1] - 20)
        self.assertGreater(corner[1], self.at(0, 223)[1])

    def test_a_soft_glow_surrounds_the_bars(self):
        self.assertGreater(self.at(160, 45)[1], self.look.ground(160, 45)[1] + 4)

    def test_the_word_has_smooth_edges(self):
        x0, y0, x1, y1 = self.look.word_box()
        greys = {self.done[y][x] for y in range(y0, y1) for x in range(x0, x1)}
        self.assertTrue(any(near(c, LIGHT) for c in greys))
        self.assertGreater(len({c for c in greys if 60 < c[0] < 200}), 4)

    def test_nothing_but_ground_before_the_bars_start(self):
        first = self.look.render([0, 0, 0, 0], -1)
        for y in range(0, 224, 3):
            for x in range(0, 320, 3):
                self.assertTrue(near(first[y][x], [round(v) for v in self.look.ground(x, y)], 1))

    def test_a_bar_grows_from_the_left(self):
        half = self.look.render([28, 0, 0, 0], -1)
        self.assertGreater(half[54][140][1], 120)
        self.assertLess(half[54][175][1], 40)

    def test_the_word_rises_and_fades_over_four_steps(self):
        x0, y0, x1, y1 = self.look.word_box()
        first = self.look.render(FULL, 0)

        def brightest(rows):
            return max(rows[y][x][0] for y in range(y0, y1) for x in range(x0, x1))

        def top(rows):
            return next(y for y in range(y0, y1 + 8) if any(rows[y][x][0] > 30 for x in range(x0, x1)))
        self.assertLess(brightest(first), 100)
        self.assertEqual(top(first) - top(self.done), 5)        # 10 design px


class Beats(unittest.TestCase):
    def test_the_frames_are_the_retro_beats(self):
        for fps in (60, 50):
            last = brand_core.beat_frame(Fraction(str(brand_core.WORD_T)) + 3 * Fraction(str(brand_core.WORD_STEP)), fps)
            states = mb.states(fps)
            self.assertEqual(len(states), last + 1)
            for f, (widths, step) in enumerate(states):
                self.assertEqual(widths, tuple(brand_core.bar_width(i, r[2], f / fps) for i, r in enumerate(brand_core.RECTS)))
                self.assertEqual(step, brand_core.word_step_frame(f, fps))


class Dither(unittest.TestCase):
    def test_a_flat_colour_between_two_levels_is_mixed_to_its_mean(self):
        cells = [mb.to_depth((0, 12, 0), x, y, 5)[1] for y in range(4) for x in range(4)]
        self.assertEqual(sorted(set(cells)), [8, 16])
        self.assertEqual(sum(cells) / 16, 12)

    def test_levels_are_exact_and_extremes_hold(self):
        self.assertEqual(mb.to_depth((0, 255, 8), 1, 1, 5), (0, 255, 8))
        self.assertEqual(mb.to_depth((36, 73, 255), 0, 0, 3), (36, 73, 255))


class Animation(unittest.TestCase):
    """The rectangles a console uploads to play the startup: each frame only what changed."""

    @classmethod
    def setUpClass(cls):
        cls.look = mb.Look(160, 112)

    def paint(self, widths, step, box):
        x0, y0, x1, y1 = box
        rows = self.look.render(widths, step, box)
        return {(x0 + i, y0 + j): c for j, row in enumerate(rows) for i, c in enumerate(row)}

    def test_the_regions_hold_the_bars_and_the_word_without_overlapping(self):
        marks, word = mb.regions(self.look, 4)
        self.assertEqual(len(marks), 4)
        cells = [{(x, y) for x in range(a, c) for y in range(b, d)} for a, b, c, d in marks]
        self.assertEqual(sum(len(c) for c in cells), len(set().union(*cells)))
        for box, r in zip(marks, brand_core.RECTS):
            x, y, w, h = self.look.bar(marks.index(box), r[2])
            self.assertTrue(box[0] <= x and box[1] <= y and x + w <= box[2] and y + h <= box[3], (box, x, y, w, h))
        for box in marks + [word]:
            self.assertEqual((box[0] % 4, box[2] % 4), (0, 0))
        wx0, wy0, wx1, wy1 = self.look.word_box()
        self.assertTrue(word[0] <= wx0 and word[1] <= wy0 and wx1 <= word[2] and wy1 <= word[3])

    def test_replaying_the_patches_shows_every_frame_and_the_hold_draws_nothing(self):
        patches, cache = mb.Patches(), {}
        draws, upto = mb.animate(self.look, 50, self.paint, 4, patches, cache, hold=7)
        frames = mb.states(50)
        self.assertEqual(len(upto), 1 + len(frames) + 7)
        self.assertEqual((upto[0], upto[-1], upto[len(frames)]), (0, len(draws), len(draws)))
        marks, word = mb.regions(self.look, 4)
        screen = {}
        for box in marks + [word]:
            screen.update(self.paint((0, 0, 0, 0), -1, box))
        for f, (widths, step) in enumerate(frames):
            for i in draws[upto[f]:upto[f + 1]]:
                x, y, w, h, at = patches.rects[i]
                self.assertEqual((x % 4, w % 4), (0, 0))
                for k in range(w * h):
                    screen[(x + k % w, y + k // w)] = patches.pixels[at + k]
            if f % 6 == 0 or f == len(frames) - 1:
                for box in marks + [word]:
                    want = self.paint(widths, step if box == word else -1, box) if box != word else self.paint((0, 0, 0, 0), step, box)
                    self.assertEqual({p: screen[p] for p in want}, want, (f, box))

    def test_a_patch_seen_before_is_kept_once(self):
        patches = mb.Patches()
        picture = {(x, y): 1 for x in range(8) for y in range(2)}
        self.assertEqual(patches.add((0, 0, 8, 2), picture), patches.add((0, 0, 8, 2), picture))
        self.assertEqual((len(patches.rects), len(patches.pixels)), (1, 16))


class NineBits(unittest.TestCase):
    """A console of three bits a channel: flat black ground, no glow, the bars dithered in one palette, the letters in greys in another."""

    @classmethod
    def setUpClass(cls):
        cls.look = mb.Look(256, 240, light=False, glow=False)
        cls.paint = mb.Nine(cls.look)

    def test_each_palette_is_the_ground_and_at_most_fifteen_colours_of_three_bits(self):
        for palette in (self.paint.bars, self.paint.greys):
            self.assertEqual(palette[0], (0, 0, 0))
            self.assertLessEqual(len(palette), 16)
            self.assertTrue(all(0 <= v <= 7 for c in palette for v in c))
        self.assertEqual(self.paint.greys, [(n, n, n) for n in range(8)])

    def test_the_gradient_shows_five_greens_or_more_and_the_letters_have_soft_edges(self):
        marks, word = mb.regions(self.look)
        shown = {self.paint.bars[i] for box in marks for i in self.paint(FULL, -1, box).values() if i}
        self.assertGreaterEqual(len(shown), 5)
        self.assertGreaterEqual(len({i for i in self.paint((0, 0, 0, 0), 3, word).values()} - {0, 7}), 2)

    def test_the_bare_ground_is_colour_0_and_the_word_fades_in(self):
        marks, word = mb.regions(self.look)
        self.assertEqual(set(self.paint((0, 0, 0, 0), -1, (0, 0, 256, 240)).values()), {0})
        tops = [max(self.paint((0, 0, 0, 0), step, word).values()) for step in range(4)]
        self.assertEqual(tops, sorted(tops))
        self.assertEqual((tops[0] < tops[3], tops[3]), (True, 7))

    def test_without_the_glow_the_mark_boxes_hug_the_bars(self):
        marks, _ = mb.regions(self.look)
        x, y, _, _ = self.look.bar(0, FULL[0])
        self.assertTrue(x - 2 <= marks[0][0] <= x and y - 2 <= marks[0][1] <= y)


if __name__ == "__main__":
    unittest.main()
