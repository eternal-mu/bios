# SPDX-License-Identifier: MPL-2.0
import json
import math
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gen_sfix as g  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(HERE))


def unpack(tile):
    """Inverse of pack_tile, written from the format description: byte = H*16 + C*8 + line, left pixel in the low nibble."""
    px = [[0] * 8 for _ in range(8)]
    for line in range(8):
        for half in (0, 1):
            for col in (0, 1):
                b = tile[half * 16 + col * 8 + line]
                x = (0 if half else 4) + col * 2
                px[line][x], px[line][x + 1] = b & 15, b >> 4
    return px


class TileFormat(unittest.TestCase):
    def test_pack_roundtrip(self):
        px = [[(y * 8 + x) % 16 for x in range(8)] for y in range(8)]
        self.assertEqual(unpack(g.pack_tile(px)), px)

    def test_single_pixels_land_where_the_format_says(self):
        def one(x, y, c):
            px = [[0] * 8 for _ in range(8)]
            px[y][x] = c
            return g.pack_tile(px)
        t = one(0, 0, 5)          # left half, first column pair, left pixel: byte 0x10, low nibble
        self.assertEqual((t[0x10], sum(t)), (0x05, 5))
        t = one(1, 3, 5)          # right pixel of the pair: high nibble of byte 0x13
        self.assertEqual((t[0x13], sum(t)), (0x50, 0x50))
        t = one(2, 0, 1)          # second pair of the left half: 0x18
        self.assertEqual(t[0x18], 0x01)
        t = one(4, 7, 1)          # right half: 0x00 + line
        self.assertEqual(t[0x07], 0x01)
        t = one(7, 0, 1)          # last pair: 0x08, high nibble
        self.assertEqual(t[0x08], 0x10)


class Font(unittest.TestCase):
    def test_glyphs_are_8x8_cells(self):
        for ch, rows in g.FONT.items():
            self.assertEqual(len(rows), 8, ch)
            self.assertTrue(all(len(r) == 8 and set(r) <= set("X.") for r in rows), ch)

    def test_font_is_the_brand_font_the_one_glyph_source(self):
        self.assertIs(g.FONT, g.brand.FONT)
        for ch in g.WORD:
            self.assertIs(g.glyph(ch), g.brand.FONT[ch])

    def test_font_covers_all_printable_ascii_with_true_lowercase(self):
        for code in range(0x20, 0x7F):
            self.assertIn(chr(code), g.FONT)
        self.assertNotEqual(g.FONT["a"], g.FONT["A"])
        self.assertEqual(g.brand.CAP, 7)   # cap height <= 7: every glyph fits its 8x8 tile at 1:1

    def test_glyphs_are_distinct(self):
        seen = {}
        for ch, rows in g.FONT.items():
            self.assertNotIn(tuple(rows), seen, "%r duplicates %r" % (ch, seen.get(tuple(rows))))
            seen[tuple(rows)] = ch

    def test_wordmark_letters_are_the_text_glyphs(self):
        # the same bitmap: the text tile of a letter, cropped to its ink, is what the wordmark draws for it
        for ch, x0, x1 in g.word_layout():
            a, _ = g.ink_cols(g.FONT[ch])
            tile = g.font_tile(ch)
            for y in range(g.CAP):
                self.assertEqual([1 if tile[y][a + x] else 0 for x in range(x1 - x0 + 1)],
                                 [1 if g.brand.word_rows()[y][x0 + x] == "X" else 0 for x in range(x1 - x0 + 1)], (ch, y))


class Rom(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rom = g.build_sfix()

    def tile(self, n):
        return self.rom[n * 32:(n + 1) * 32]

    def test_size_and_determinism(self):
        self.assertEqual(len(self.rom), 4096 * 32)
        self.assertEqual(self.rom, g.build_sfix())

    def test_blank_tiles(self):
        for n in (0, 0x1F, g.BLANK, 0xFE, 0xFFF):
            self.assertEqual(self.tile(n), bytes(32), hex(n))
        self.assertEqual(self.tile(0x20), bytes(32))   # space

    def test_ascii_tiles_draw_the_glyph_in_colour_1(self):
        px = unpack(self.tile(ord("A")))
        self.assertEqual(px, g.font_tile("A"))
        self.assertNotEqual(self.tile(ord("a")), self.tile(ord("A")))   # true lowercase
        self.assertEqual(unpack(self.tile(ord("a"))), g.font_tile("a"))
        self.assertEqual({v for r in px for v in r}, {0, 1})

    def test_art_tiles_are_numbered_from_first_art_and_fit(self):
        pool, _, _ = g.build_animation()
        self.assertGreater(len(pool.tiles), 0)
        self.assertLessEqual(g.FIRST_ART + len(pool.tiles), g.TILES)
        self.assertEqual(self.tile(g.FIRST_ART + len(pool.tiles)), bytes(32))
        self.assertNotEqual(self.tile(g.FIRST_ART), bytes(32))


class Animation(unittest.TestCase):
    def test_mark_is_the_l2_geometry_when_done(self):
        grid = g.mark_grid(10)
        for y in range(64):
            for x in range(64):
                inside = any(rx <= x < rx + w and ry <= y < ry + h for rx, ry, w, h in g.RECTS)
                self.assertEqual(grid[y][x] == 2, inside, (x, y))

    def test_mark_starts_empty_and_only_grows(self):
        self.assertFalse(any(any(r) for r in g.mark_grid(0)))
        prev = 0
        for i in range(0, 80):
            ink = sum(v == 2 for r in g.mark_grid(i / 60) for v in r)
            self.assertGreaterEqual(ink, prev)
            prev = ink

    def test_bars_grow_left_to_right_from_x_4(self):
        grid = g.mark_grid(0.2)
        row = grid[10]
        xs = [x for x, v in enumerate(row) if v]
        self.assertEqual(xs[0], 4)
        self.assertEqual(xs, list(range(xs[0], xs[-1] + 1)))

    def test_word_steps(self):
        self.assertEqual(g.word_step(0.59), -1)
        self.assertEqual([g.word_step(g.B4_WORD_T + g.B4_WORD_STEP * i) for i in range(5)], [0, 1, 2, 3, 3])

    def test_word_rises_one_font_pixel_per_step_and_fits_its_region(self):
        def top(k):
            return next(y for y, r in enumerate(g.word_grid(k)) if any(r))
        self.assertEqual([top(k) - top(3) for k in range(4)], [3 * g.WORD_SCALE - i * g.WORD_SCALE for i in range(4)])
        for k in range(4):
            bottom = max(y for y, r in enumerate(g.word_grid(k)) if any(r))
            self.assertLess(bottom, g.WORD_ROWS * 8)
            xs = [x for r in g.word_grid(k) for x, v in enumerate(r) if v]
            self.assertLess(max(xs), g.WORD_COLS * 8)

    def test_every_pair_has_the_same_gap_in_the_tiles(self):
        grid = g.word_grid(3)
        cols = [any(r[x] for r in grid) for x in range(len(grid[0]))]
        first, last = cols.index(True), len(cols) - 1 - cols[::-1].index(True)
        runs, n = [], 0
        for c in cols[first:last + 1]:
            if c:
                if n:
                    runs.append(n)
                n = 0
            else:
                n += 1
        self.assertEqual(runs, [g.WORD_GAP * g.WORD_SCALE] * (len(g.WORD) - 1))   # one equal gap per pair, none inside a letter
        self.assertEqual(last + 1 - first, g.WORD_FONT_W * g.WORD_SCALE)

    def test_word_tiles_are_the_brand_wordmark(self):
        rows = g.brand.word_rows()
        self.assertEqual(g.WORD_GAP, g.brand.WORD_GAP)
        self.assertEqual(g.WORD_FONT_W, len(rows[0]))
        grid = g.word_grid(3)
        top = g.WORD_DY
        for y in range(7):
            got = "".join("X" if grid[top + y * g.WORD_SCALE][g.WORD_DX + x * g.WORD_SCALE] else "." for x in range(g.WORD_FONT_W))
            self.assertEqual(got, rows[y])

    def test_word_is_horizontally_centred(self):
        xs = [x for r in g.word_grid(3) for x, v in enumerate(r) if v]
        left = g.WORD_COL * 8 + min(xs)
        right = g.WORD_COL * 8 + max(xs) + 1
        self.assertLessEqual(abs((left + right) / 2 - g.SCREEN_W / 2), 1)

    def test_mark_is_horizontally_centred(self):
        self.assertEqual(g.MARK_COL * 8 + 32, g.SCREEN_W // 2)

    def test_schedule_ends_on_the_last_change_frame_then_holds(self):
        pool, recs, _ = g.build_animation()
        self.assertEqual(len(recs), g.FRAMES)
        steps = [k for k, _ in recs]
        self.assertEqual(steps[0], -1)
        self.assertEqual(steps[-1], 3)
        self.assertEqual(steps.index(3), g.FRAMES - 1)    # the last record is the word's last step; the BIOS holds it HOLD more blanks
        marks = [m for _, m in recs]
        self.assertEqual(marks[marks.index(marks[-1]):], [marks[-1]] * (g.FRAMES - marks.index(marks[-1])))   # the bars are done before the word

    def test_boot_length_is_the_full_animation_plus_half_a_second(self):
        self.assertEqual((g.FRAMES, g.HOLD, g.BOOT_FRAMES), (60, 30, 90))
        self.assertEqual(g.HOLD, g.FPS // 2)              # about 0.5 s
        self.assertGreaterEqual(g.BOOT_FRAMES, g.beat_frame(g.BEAT_WORD_T + 3 * g.BEAT_WORD_STEP) + g.HOLD)   # never shorter than the brand length
        self.assertLess(g.BOOT_FRAMES, 700 - 250)         # the hand-off limit, with the MVS self-test frames before it

    def test_boot_animation_is_not_compressed(self):
        # one record per brand frame: frame f shows the mark at brand time f/60, the same mapping the brand's own retro frames use
        _, recs, _ = g.build_animation()
        self.assertEqual(recs[0][1], [g.BLANK] * 64)       # frame 0: no bar yet
        self.assertNotEqual(recs[1][1], [g.BLANK] * 64)    # the bars start on the very next frame, as in the brand
        self.assertEqual(recs[-1][1], recs[g.beat_frame(g.BEAT_BAR_STAGGER * 3 + g.BEAT_BAR_GROW)][1])   # the mark finishes with the last bar

    def test_brand_timings_come_from_the_brand_source(self):
        for name, val in (("BAR_STAGGER", "0.08"), ("BAR_GROW", "0.3"), ("WORD_T", "0.6"), ("WORD_STEP", "0.125")):
            self.assertEqual(g.brand_constant(name), g.Fraction(val), name)
            self.assertEqual(g.brand_constant(name), g.Fraction(str(getattr(g.brand, name))), name)
        with self.assertRaises(AttributeError):
            g.brand_constant("NOT_THERE")

    def test_beat_frames_equal_the_brand_beats_times_60(self):
        # The eye-catcher's word steps are the brand's word beats (jingles' "word", "word+0.125", ... at 60 fps): a beat on a frame edge
        # is on that frame exactly, a beat between two frames on the next one.
        _, recs, _ = g.build_animation()
        first = {k: next(f for f, (s, _) in enumerate(recs) if s == k) for k in range(4)}
        for k in range(4):
            beat = g.BEAT_WORD_T + k * g.BEAT_WORD_STEP                  # seconds, exact
            self.assertEqual(first[k], math.ceil(beat * 60), "word step %d" % k)
            self.assertLess(first[k] - beat * 60, 1)                     # never a whole frame late
            self.assertGreaterEqual(first[k], beat * 60)                 # never early
        self.assertEqual((first[0], first[2]), (36, 51))                 # the beats on frame edges: 0.6 s and 0.85 s
        self.assertEqual((first[1], first[3]), (44, 59))                 # 43.5 and 58.5, rounded up
        for i, (_, y, _, _) in enumerate(g.RECTS):                       # a bar shows ink within 3 frames of its start beat, never before it
            start = i * g.BEAT_BAR_STAGGER * 60
            f = next(f for f in range(g.FRAMES) if any(g.mark_grid(f / 60)[y]) and any(g.mark_grid(f / 60)[y][g.RECTS[i][0]:]))
            self.assertGreaterEqual(f, int(start), "bar %d" % i)
            self.assertLess(f - start, 3, "bar %d" % i)
        self.assertEqual(g.word_step_frame(35), -1)
        self.assertEqual([g.word_step_frame(f) for f in (36, 43, 44, 50, 51, 58, 59, 89)], [0, 0, 1, 1, 2, 2, 3, 3])

    def test_frame_steps_agree_with_the_brand_float_formula(self):
        # the brand's retro frame() computes min(3, int((t - WORD_T) / WORD_STEP)) in floats at t = f/60
        for f in range(g.BOOT_FRAMES):
            t = f / 60
            brand = -1 if t < g.B4_WORD_T else min(3, int((t - g.B4_WORD_T) / g.B4_WORD_STEP))
            self.assertEqual(g.word_step_frame(f), brand, f)

    def test_records_use_only_numbered_tiles(self):
        pool, recs, maps = g.build_animation()
        valid = {g.BLANK} | set(range(g.FIRST_ART, g.FIRST_ART + len(pool.tiles)))
        for _, m in recs:
            self.assertEqual(len(m), 64)
            self.assertTrue(set(m) <= valid)
        for m in maps:
            self.assertEqual(len(m), g.WORD_COLS * g.WORD_ROWS)
            self.assertTrue(set(m) <= valid)

    def test_partial_bar_ends_stay_few(self):
        pool, _, _ = g.build_animation()
        self.assertLess(len(pool.tiles), 300)


class Colours(unittest.TestCase):
    def test_known_words(self):
        self.assertEqual(g.ng_colour((255, 255, 255)), 0x7FFF)
        self.assertEqual(g.ng_colour((0, 0, 0)), 0)
        self.assertEqual(g.ng_colour(g.hex2rgb(g.P_MARK)), 0x0294)

    def test_palette_matches_the_brand_tokens(self):
        path = os.path.join(ROOT, "branding", "tokens.json")
        if not os.path.exists(path):
            self.skipTest("no branding/tokens.json in this tree")
        t = json.load(open(path))
        pal = t["palette"]
        self.assertEqual((g.P_MARK, g.P_ACCENT, g.P_GROUND, g.P_WORD), (pal["primary"], pal["accent"], pal["dark"], pal["light"]))
        self.assertEqual([tuple(b[k] for k in "xywh") for b in t["grid"]["bars"]], g.RECTS)


class Include(unittest.TestCase):
    def test_include_is_generated_not_committed(self):
        self.assertFalse(os.path.exists(os.path.join(ROOT, "neogeo", "eyecatch_data.inc")))   # build.sh writes it into its temp dir

    def test_include_has_one_record_per_frame_and_hides_the_word_at_first(self):
        inc = g.build_inc()
        self.assertIn("EC_FRAMES,    %d" % g.FRAMES, inc)
        self.assertIn("EC_HOLD,      %d" % g.HOLD, inc)
        self.assertEqual(inc.count("\t.word\t-1, 0x0000"), g.beat_frame(g.BEAT_WORD_T))      # frames 0-35: no word yet


if __name__ == "__main__":
    unittest.main()
