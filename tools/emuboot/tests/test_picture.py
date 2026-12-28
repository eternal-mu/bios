# SPDX-License-Identifier: MPL-2.0
"""The boot picture check: what it accepts and what it catches, on synthetic frames (no emulator)."""
import dataclasses
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from emuboot import picture  # noqa: E402

W, H = 320, 224


def frame(ink, ground=(10, 17, 7), colour=(63, 145, 35)):
    """A BGRA frame with the pixels of `ink` lit."""
    px = bytearray(bytes(ground + (255,)) * (W * H))
    for x, y in ink:
        px[(y * W + x) * 4:(y * W + x) * 4 + 3] = bytes(colour)
    return W, H, bytes(px)


class Ink(unittest.TestCase):
    def test_the_mark_is_the_brand_bars_at_the_place_given(self):
        ink = picture.mark(100, 20)
        self.assertEqual(min(ink), (104, 26))
        self.assertEqual(len(ink), (56 + 36 + 14 + 14) * 12)

    def test_the_mark_snaps_to_a_cell_grid(self):
        ink = picture.mark(0, 0, 2, 2, snap=(8, 8))
        self.assertEqual({x for x, y in ink if y == 16}, set(range(8, 120)))
        self.assertEqual(sorted({y for _, y in ink})[0], 16)

    def test_the_word_is_the_whole_wordmark(self):
        ink = picture.word(10, 30, 2, 2)
        xs, ys = {x for x, _ in ink}, {y for _, y in ink}
        self.assertEqual((min(xs), min(ys), max(ys)), (10, 30, 30 + 14 - 1))
        self.assertEqual(max(xs) - min(xs) + 1, 2 * len(picture.brand.word_rows()[0]))


class Check(unittest.TestCase):
    def setUp(self):
        self.want = picture.mark(128, 40) | picture.word(94, 122, 2, 2)

    def test_the_expected_picture_passes(self):
        c = picture.check(frame(self.want), self.want)
        self.assertTrue(c.ok, c.detail)

    def test_a_blank_screen_fails(self):
        c = picture.check(frame(set()), self.want)
        self.assertFalse(c.ok)
        self.assertIn("missing", c.detail)

    def test_half_a_word_fails(self):
        half = {(x, y) for x, y in self.want if y < 129}
        self.assertFalse(picture.check(frame(half), self.want).ok)

    def test_one_stray_pixel_fails_and_says_where(self):
        c = picture.check(frame(self.want | {(3, 200)}), self.want)
        self.assertFalse(c.ok)
        self.assertIn("stray 1 px in 3..3 x 200..200", c.detail)

    def test_no_frame_fails(self):
        self.assertFalse(picture.check(None, self.want).ok)

    def test_a_blank_screen_is_what_a_blank_layout_wants(self):
        self.assertTrue(picture.check(frame(set()), set()).ok)
        self.assertFalse(picture.check(frame({(1, 1)}), set()).ok)

    def test_a_narrower_core_picture_is_centred_on_the_same_screen(self):
        # Geolith shows 304 of the Neo Geo's 320 columns
        w, h, px = frame(self.want)
        cut = b"".join(px[y * w * 4 + 32:(y + 1) * w * 4 - 32] for y in range(h))
        self.assertTrue(picture.check((304, h, cut), self.want, screen_width=320).ok)


class Modern(unittest.TestCase):
    """The modern startup: drawn here by the brand generator, checked against the placement picture.py writes down itself."""

    @classmethod
    def setUpClass(cls):
        cls.spec = picture.Modern((320, 224), mark=(128, 42), unit=1, word=(0, 0, 0.5))
        look = picture.modern_boot.Look(320, 224)
        cls.rows = look.render([r[2] for r in picture.brand.RECTS], 3)

    def shot(self, rows):
        return 320, 224, b"".join(bytes((c[2], c[1], c[0], 255)) for row in rows for c in row)

    def painted(self, ink, colour):
        rows = [list(row) for row in self.rows]
        for x, y in ink:
            rows[y][x] = colour
        return self.shot(rows)

    def test_the_brand_s_own_picture_passes(self):
        c = picture.check_modern(self.shot(self.rows), self.spec)
        self.assertTrue(c.ok, c.detail)

    def test_a_blank_screen_fails(self):
        c = picture.check_modern(frame(set()), self.spec)
        self.assertFalse(c.ok)
        self.assertIn("missing", c.detail)

    def test_the_retro_picture_fails(self):
        retro = picture.mark(128, 42) | picture.word((320 - 2 * len(picture.brand.word_rows()[0])) // 2, 122, 2, 2)
        self.assertFalse(picture.check_modern(frame(retro, colour=(63, 200, 35)), self.spec).ok)

    def test_a_word_cut_off_fails(self):
        c = picture.check_modern(self.painted(picture.rect(160, 138, 160, 30), (7, 17, 10)), self.spec)
        self.assertIn("missing", c.detail)
        self.assertFalse(c.ok)

    def test_anything_else_lit_fails_and_says_where(self):
        c = picture.check_modern(self.painted({(3, 200)}, (240, 240, 240)), self.spec)
        self.assertFalse(c.ok)
        self.assertIn("stray 1 px in 3..3 x 200..200", c.detail)

    def test_a_core_frame_that_is_not_centred_says_where_the_screen_starts(self):
        w, h, px = self.shot(self.rows)
        tall = 320, h + 20, bytes(320 * 4 * 6) + px + bytes(320 * 4 * 14)      # 6 lines above the screen, 14 under it
        self.assertFalse(picture.check_modern(tall, self.spec).ok)
        self.assertTrue(picture.check_modern(tall, dataclasses.replace(self.spec, tops=((h + 20, 6),))).ok)

    def test_a_part_that_moves_is_left_out(self):
        shot = self.painted(picture.rect(150, 196, 4, 4), (124, 252, 154))
        self.assertFalse(picture.check_modern(shot, self.spec).ok)
        self.assertTrue(picture.check_modern(shot, dataclasses.replace(self.spec, ignore=((148, 196, 20, 4),))).ok)

    def test_flat_bars_fail(self):
        core, _ = picture.modern_ink(self.spec)
        c = picture.check_modern(self.painted({p for p in core if p[1] < 120}, (50, 170, 90)), self.spec)
        self.assertFalse(c.ok)
        self.assertIn("gradient", c.detail)

    def test_a_message_the_bios_writes_is_part_of_the_picture(self):
        spec = dataclasses.replace(self.spec, lines=(("NO DISC", 100, 180, 1), ("A Back", 40, 200, 1)))
        shot = self.painted(picture.text("NO DISC", 100, 180) | picture.text("A Back", 40, 200), (241, 247, 240))
        self.assertTrue(picture.check_modern(shot, spec).ok)
        self.assertFalse(picture.check_modern(self.shot(self.rows), spec).ok)


class Layouts(unittest.TestCase):
    def test_every_system_the_gallery_records_has_a_layout(self):
        for bios in ("a5200", "coleco", "a7800", "fds"):
            self.assertIn(bios, picture.LAYOUTS)

    def test_every_modern_system_has_a_place_for_its_picture(self):
        for bios in ("neogeo", "ps1", "saturn"):
            self.assertIn(bios, picture.MODERN)

    def test_the_5200_year_line_expects_the_century_and_the_digits_and_nothing_at_its_left(self):
        cart = bytearray(0x4000)
        cart[0x3FFC:0x3FFE] = bytes([0x17, 0x13])      # screen codes of "73"
        ink = picture.LAYOUTS["a5200"].ink(bytes(cart))
        year = {x for x, y in ink if y >= 166}
        self.assertGreaterEqual(min(year), 8 * 16)
        self.assertLess(max(year), 12 * 16)

    def test_the_coleco_title_lines_come_from_the_cart_header(self):
        cart = bytearray(0x2000)
        cart[0x24:0x24 + 6] = b"A/B/C\0"
        ink = picture.LAYOUTS["coleco"].ink(bytes(cart))
        self.assertTrue(any(y >= 136 for _, y in ink))


if __name__ == "__main__":
    unittest.main()
