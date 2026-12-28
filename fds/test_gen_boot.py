# SPDX-License-Identifier: MPL-2.0
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "boot"))

import gen_boot  # noqa: E402


class TimingTest(unittest.TestCase):
    def test_a_beat_lands_on_the_first_frame_at_or_after_it(self):
        self.assertEqual(gen_boot.beat_frame(0), 0)
        self.assertEqual(gen_boot.beat_frame("1/60"), 1)
        self.assertEqual(gen_boot.beat_frame("1/120"), 1)
        self.assertEqual(gen_boot.beat_frame("61/60"), 61)

    def test_the_animation_plays_whole_then_holds_half_a_second(self):
        self.assertEqual(gen_boot.HOLD, 25)
        self.assertEqual(gen_boot.BOOT_FRAMES, gen_boot.LAST_CHANGE + 1 + gen_boot.HOLD)
        self.assertEqual(gen_boot.WORD_FRAMES, sorted(gen_boot.WORD_FRAMES))
        self.assertGreaterEqual(gen_boot.BAR_FRAMES, 1)

    def test_the_hand_off_is_not_before_the_brand_length(self):
        # 0.975 s at 60 Hz is 59 frames: the animation is never shortened
        self.assertGreaterEqual(gen_boot.LAST_CHANGE, 58)


class TileDataTest(unittest.TestCase):
    def test_lfill_is_the_top_bits_of_a_byte(self):
        self.assertEqual([gen_boot.lfill(n) for n in range(9)], [0x00, 0x80, 0xC0, 0xE0, 0xF0, 0xF8, 0xFC, 0xFE, 0xFF])

    def test_the_mask_table_starts_blank_and_fits_a_nibble(self):
        m = gen_boot.masks()
        self.assertEqual(m[0], 0)
        self.assertLessEqual(len(m), 16)
        self.assertEqual(len(set(m)), len(m))

    def test_width_tables_cover_every_frame_of_the_grow(self):
        for i in range(len(gen_boot.brand.RECTS)):
            self.assertEqual(len(gen_boot.width_table(i)), gen_boot.BAR_FRAMES)

    def test_word_tiles_are_whole_tiles(self):
        n, width, data = gen_boot.word_tiles()
        self.assertEqual(len(data), n * 8)
        self.assertGreater(width, 0)

    def test_messages_fit_their_line_and_name_no_maker(self):
        recs = gen_boot.message_records()
        self.assertEqual(len(recs), len(gen_boot.MESSAGES))
        for text, rec in zip(gen_boot.MESSAGES, recs):
            self.assertEqual(len(rec), gen_boot.MSG_LEN)
            self.assertLessEqual(len(text), gen_boot.MSG_LEN)
            self.assertNotIn("nintendo", text.lower())

    def test_the_two_prompts_are_the_insert_screen_and_the_error_screen(self):
        self.assertEqual(len(gen_boot.MESSAGES), 2)
        self.assertEqual(gen_boot.MESSAGES[1][-2:], "00")

    def test_the_hex_digits_are_contiguous_glyphs_in_order(self):
        chars, tiles = gen_boot.glyph_set()
        first = chars.index("0")
        self.assertEqual("".join(chars[first:first + 16]), gen_boot.HEX)
        self.assertEqual(len(tiles), 8 * len(chars))
        self.assertEqual(len(chars), len(set(chars)))

    def test_the_error_digits_sit_at_the_end_of_the_centred_record(self):
        off = gen_boot.err_offset()
        rec = gen_boot.message_records()[1]
        zero = gen_boot.TILE_GLYPH + gen_boot.glyph_set()[0].index("0")
        self.assertEqual(rec[off], zero)
        self.assertEqual(rec[off + 1], zero)
        self.assertEqual(rec[off + 2:], bytes(len(rec) - off - 2) if isinstance(rec, bytes) else [0] * (len(rec) - off - 2))

    def test_the_include_gives_the_hex_base_and_the_digit_offset(self):
        out = gen_boot.render()
        zero = gen_boot.TILE_GLYPH + gen_boot.glyph_set()[0].index("0")
        self.assertIn("TILE_HEX      = %d" % zero, out)
        self.assertIn("ERR_OFF       = %d" % gen_boot.err_offset(), out)

    def test_the_palette_is_console_colours(self):
        for c in gen_boot.palette()[:4]:
            self.assertTrue(0 <= c < 64)

    def test_the_nearest_colour_of_an_exact_entry_is_itself(self):
        for idx in (0x11, 0x2A, 0x16):
            self.assertEqual(gen_boot.nearest(gen_boot.NES_RGB[idx]), idx)


class RenderTest(unittest.TestCase):
    def test_the_include_names_what_the_boot_code_uses(self):
        out = gen_boot.render()
        for name in ("BOOT_FRAMES", "WordFrames", "MaskTab", "MsgTab", "PAL_GROUND", "GlyphTiles", "BarW0"):
            self.assertIn(name, out)

    def test_the_attribute_table_holds_low_address_bytes(self):
        lines = gen_boot.render().splitlines()
        at = lines.index("AttrTab:")
        values = [int(v.strip().lstrip("$"), 16) for v in lines[at + 1].split(".byte")[1].split(",")]
        self.assertTrue(values)
        self.assertTrue(all(v >= 0xC0 for v in values[0::2]), values)

    def test_two_renders_are_identical(self):
        self.assertEqual(gen_boot.render(), gen_boot.render())

    def test_main_writes_the_file_and_a_bad_call_is_refused(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "boot_data.inc")
            self.assertEqual(gen_boot.main(["gen_boot", p]), 0)
            with open(p, encoding="utf-8") as f:
                self.assertEqual(f.read(), gen_boot.render())
        self.assertEqual(gen_boot.main(["gen_boot"]), 2)


if __name__ == "__main__":
    unittest.main()
