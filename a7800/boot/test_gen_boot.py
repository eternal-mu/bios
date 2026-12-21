# SPDX-License-Identifier: MPL-2.0
import math
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gen_boot as g  # noqa: E402

brand = g.brand


class Timing(unittest.TestCase):
    def test_ntsc_beats_are_the_brand_constants_at_60(self):
        self.assertEqual(g.bar_starts("ntsc"), [math.ceil(i * brand.BAR_STAGGER * 60 - 1e-9) for i in range(4)])
        self.assertEqual(g.word_step_frames("ntsc"), [36, 44, 51, 59])
        self.assertEqual(g.grow_frames("ntsc"), 18)
        self.assertEqual(g.boot_frames("ntsc"), 59 + 1 + 30)

    def test_pal_beats_use_the_50_hz_rate(self):
        self.assertEqual(g.bar_starts("pal"), [0, 4, 8, 12])
        self.assertEqual(g.word_step_frames("pal"), [30, 37, 43, 49])
        self.assertEqual(g.boot_frames("pal"), 49 + 1 + 25)

    def test_boot_length_is_the_full_animation_plus_a_hold(self):
        for region, fps in g.FPS.items():
            last = math.ceil((brand.WORD_T + 3 * brand.WORD_STEP) * fps - 1e-9)
            self.assertGreaterEqual(g.boot_frames(region), last + g.HOLD[region])


class Bars(unittest.TestCase):
    def test_bars_snap_to_the_byte_grid_inside_the_brand_rects(self):
        for (x, y, w, h), (row, left, n, line, lines) in zip(brand.RECTS, g.bar_geometry()):
            self.assertEqual(left % 4, 0)
            self.assertGreaterEqual(left, x)
            self.assertLessEqual(left + n * 4, x + w)
            self.assertEqual((line, lines), (y * 2, h * 2))

    def test_bars_on_one_line_span_share_a_row(self):
        rows = [b[0] for b in g.bar_geometry()]
        self.assertEqual(rows, [0, 1, 2, 2])

    def test_width_byte_zero_ends_the_list_and_others_are_32_minus_n(self):
        self.assertEqual(g.width_byte(0), 0)
        self.assertEqual(g.width_byte(14), 18)
        self.assertEqual(g.width_byte(1), 31)

    def test_tables_start_empty_end_full_and_never_shrink(self):
        for region in g.FPS:
            for i, (row, left, n, line, lines) in enumerate(g.bar_geometry()):
                t = g.bar_table(i, region)
                self.assertEqual(len(t), g.grow_frames(region) + 1)
                self.assertEqual(t[0], 0)
                self.assertEqual(t[-1], g.width_byte(n))
                widths = [0 if v == 0 else 32 - v for v in t]
                self.assertEqual(widths, sorted(widths))

    def test_ram_template_layout(self):
        items, dest, row_at, size = g.ram_template()
        self.assertEqual([it[0] for it in items], ["bar", "end", "bar", "end", "bar", "bar", "end"])
        self.assertEqual(size, 4 * 4 + 3 * 2)
        self.assertEqual(dest, [1, 7, 13, 17])
        self.assertEqual(row_at, [0, 6, 12])
        self.assertEqual([it[1] for it in items if it[0] == "bar"], [g.MARK_X + b[1] for b in g.bar_geometry()])


class Word(unittest.TestCase):
    def test_bitmap_is_the_brand_wordmark(self):
        rows = brand.word_rows()
        bm = g.word_bitmap()
        self.assertEqual(len(bm), len(rows))
        self.assertEqual({len(r) for r in bm}, {-(-len(rows[0]) // 4)})
        for r, b in zip(rows, bm):
            ink = "".join("".join("X" if (byte >> (6 - 2 * k)) & 3 == 1 else "." for k in range(4)) for byte in b)
            self.assertEqual(ink[:len(r)], r)
            self.assertEqual(set(ink[len(r):]), {"."} if len(ink) > len(r) else set())

    def test_word_is_centred_on_the_160_pixel_line(self):
        w = len(g.word_bitmap()[0]) * 4
        self.assertEqual(g.word_hpos() * 2 + w, g.SCREEN_PX)


class Display(unittest.TestCase):
    def test_zones_cover_the_whole_display_area(self):
        z = g.zones()
        self.assertGreaterEqual(sum(n for n, _ in z), g.MIN_LINES)
        self.assertTrue(all(1 <= n <= g.ZONE_MAX for n, _ in z))

    def test_mark_is_square_64_by_128(self):
        z = g.zones()
        y, first, last = 0, None, None
        for n, what in z:
            if isinstance(what, tuple) and what[0] == "bar":
                first = y if first is None else first
                last = y + n
            y += n
        self.assertEqual(first, g.TOP_LINES + brand.RECTS[0][1] * 2)
        self.assertEqual(last, g.TOP_LINES + (brand.RECTS[-1][1] + brand.RECTS[-1][3]) * 2)

    def test_every_row_is_drawn_two_lines(self):
        z = g.zones()
        for r in range(len(brand.word_rows())):
            self.assertEqual(sum(1 for _, w in z if w == ("word", r)), 2)


class Palette(unittest.TestCase):
    def test_colours_are_bytes_and_the_word_fades_up(self):
        for region in g.FPS:
            ground, mark, ramp = g.palette(region)
            self.assertTrue(all(0 <= v < 256 for v in [ground, mark] + ramp))
            self.assertEqual(len(ramp), 4)
            self.assertEqual([v & 15 for v in ramp], sorted(v & 15 for v in ramp))


class Render(unittest.TestCase):
    def test_ntsc_include_has_the_data_and_pal_only_the_constants(self):
        n, p = g.render("ntsc"), g.render("pal")
        for needle in ("DLL:", "WTAB:", "SOLID:", "DLTMPL:", "WORDGFX:", "BOOT_FRAMES   = 90"):
            self.assertIn(needle, n)
        self.assertIn("BOOT_FRAMES   = 75", p)
        self.assertNotIn("DLL:", p)
        self.assertTrue(n.startswith("; SPDX-License-Identifier: MPL-2.0"))

    def test_include_is_ascii_and_deterministic(self):
        for region in g.FPS:
            text = g.render(region)
            text.encode("ascii")
            self.assertEqual(text, g.render(region))

    def test_main_writes_the_file(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "boot_data.inc")
            self.assertEqual(g.main(["gen_boot.py", "ntsc", out]), 0)
            self.assertEqual(open(out).read(), g.render("ntsc"))
            self.assertEqual(g.main(["gen_boot.py", "mars", out]), 2)


if __name__ == "__main__":
    unittest.main()
