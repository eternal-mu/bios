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
        pool, _ = g.build_animation()
        self.assertGreater(len(pool.tiles), 0)
        self.assertLessEqual(g.FIRST_ART + len(pool.tiles), g.TILES)
        self.assertEqual(self.tile(g.FIRST_ART + len(pool.tiles)), bytes(32))
        self.assertNotEqual(self.tile(g.FIRST_ART), bytes(32))


def decode(rom, cells):
    """The 320 x 224 picture of colour indexes a fix map {address: tile} shows."""
    out = [[0] * g.SCREEN_W for _ in range(g.SCREEN_H)]
    for address, tile in cells.items():
        col, row = divmod(address - 0x7000, 32)
        for y, line in enumerate(unpack(rom[tile * 32:(tile + 1) * 32])):
            out[(row - g.TOP_ROW) * 8 + y][col * 8:col * 8 + 8] = line
    return out


class Animation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rom = g.build_sfix()
        cls.pool, cls.records = g.build_animation()
        cls.paint = g.mb.Sixteen(g.LOOK)

    def picture(self, widths, step):
        cells = self.paint(widths, step, (0, 0, g.SCREEN_W, g.SCREEN_H))
        return [[cells[x, y] for x in range(g.SCREEN_W)] for y in range(g.SCREEN_H)]

    def shown(self, frame):
        cells = {}
        for record in self.records[:frame + 1]:
            cells.update(record)
        return decode(self.rom, cells)

    def writes_in(self, box):
        """The frames after the first that write a cell touching `box`."""
        x0, y0, x1, y1 = box
        cells = {0x7000 + cx * 32 + g.TOP_ROW + cy for cx in range(x0 // 8, (x1 + 7) // 8) for cy in range(y0 // 8, (y1 + 7) // 8)}
        return [f for f, record in enumerate(self.records) if f and any(a in cells for a, _ in record)]

    def test_replayed_records_end_at_the_finished_picture(self):
        final = tuple(r[2] for r in g.brand.RECTS)
        self.assertEqual(self.shown(g.FRAMES - 1), self.picture(final, 3))

    def test_the_first_record_is_the_bare_ground_and_frames_in_between_match_the_brand_states(self):
        states = g.mb.states(g.FPS)
        for f in (0, 1, 12, 36, 44):
            self.assertEqual(self.shown(f), self.picture(*states[f]), f)

    def test_the_word_changes_on_the_brand_beats(self):
        self.assertEqual(self.writes_in(g.mb.regions(g.LOOK)[1]), [36, 44, 51, 59])
        for f, k in zip((36, 44, 51, 59), range(4)):
            beat = g.BEAT_WORD_T + k * g.BEAT_WORD_STEP
            self.assertEqual(f, math.ceil(beat * 60))

    def test_the_bars_start_at_once_and_stop_with_the_last_bar(self):
        box = g.mb.regions(g.LOOK)[0]
        frames = self.writes_in((box[0][0], box[0][1], box[3][2], box[3][3]))
        self.assertEqual(frames[0], 1)
        self.assertLessEqual(frames[-1], g.beat_frame(g.BEAT_BAR_STAGGER * 3 + g.BEAT_BAR_GROW))

    def test_boot_length_is_the_full_animation_plus_half_a_second(self):
        self.assertEqual((g.FRAMES, g.HOLD, g.BOOT_FRAMES), (60, 30, 90))
        self.assertEqual(len(self.records), g.FRAMES)
        self.assertEqual(g.HOLD, g.FPS // 2)
        self.assertLess(g.BOOT_FRAMES, 700 - 250)         # the hand-off limit, with the MVS self-test frames before it

    def test_records_stay_on_the_visible_map_with_numbered_tiles(self):
        valid = {g.BLANK} | set(range(g.FIRST_ART, g.FIRST_ART + len(self.pool.tiles)))
        visible = {0x7000 + c * 32 + r for c in range(40) for r in range(g.TOP_ROW, g.TOP_ROW + 28)}
        for record in self.records:
            self.assertTrue({a for a, _ in record} <= visible)
            self.assertTrue({t for _, t in record} <= valid)

    def test_a_frame_after_the_first_writes_little_enough_for_the_blank(self):
        self.assertLess(max(len(r) for r in self.records[1:]), 160)   # about 50 cycles a cell: under 11 scan lines

    def test_brand_timings_come_from_the_brand_source(self):
        for name, val in (("BAR_STAGGER", "0.08"), ("BAR_GROW", "0.3"), ("WORD_T", "0.6"), ("WORD_STEP", "0.125")):
            self.assertEqual(g.brand_constant(name), g.Fraction(val), name)
            self.assertEqual(g.brand_constant(name), g.Fraction(str(getattr(g.brand, name))), name)
        with self.assertRaises(AttributeError):
            g.brand_constant("NOT_THERE")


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
        self.assertEqual([tuple(b[k] for k in "xywh") for b in t["grid"]["bars"]], g.brand.RECTS)


class Include(unittest.TestCase):
    def test_include_is_generated_not_committed(self):
        self.assertFalse(os.path.exists(os.path.join(ROOT, "neogeo", "eyecatch_data.inc")))   # build.sh writes it into its temp dir

    def test_include_has_one_record_per_frame_and_sixteen_colours(self):
        inc = g.build_inc()
        self.assertIn("EC_FRAMES,    %d" % g.FRAMES, inc)
        self.assertIn("EC_HOLD,      %d" % g.HOLD, inc)
        lines = inc.split("eyec_palette:\n")[1].split("eyec_frames:")[0]
        words = [int(w, 16) for w in lines.replace(".word", "").replace("\n", ",").split(",") if w.strip()]
        self.assertEqual(words, [g.ng_colour(c) for c in g.mb.Sixteen(g.LOOK).table])
        self.assertEqual(words[0], g.ng_colour(g.hex2rgb(g.P_GROUND)))   # the backdrop is the brand's dark
        self.assertEqual(inc.count("/* frame "), g.FRAMES)


if __name__ == "__main__":
    unittest.main()
