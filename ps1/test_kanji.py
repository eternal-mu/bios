# SPDX-License-Identifier: MPL-2.0
"""The Japanese glyphs: how a 16-row font cell becomes the 16x15 one a program reads, which codes have a glyph, and where the lookup puts
each (the generator, and src/kernel/krom.c on the host)."""
import ctypes
import tempfile
import unittest

import gen_kanji
import hostc


def with_font(make):
    """make(), for a setUpClass: unittest lets a SystemExit from one (a font that cannot be had) end the whole run, so it goes on as an error."""
    try:
        return make()
    except SystemExit as e:
        raise RuntimeError(e.code) from e


class Fit(unittest.TestCase):
    ROWS = [1 << (i % 16) for i in range(16)]   # sixteen different rows

    def test_a_blank_bottom_row_is_dropped(self):
        rows = self.ROWS[:15] + [0]
        self.assertEqual(gen_kanji.fit(rows), rows[:15])

    def test_else_a_blank_top_row_is_dropped(self):
        rows = [0] + self.ROWS[1:]
        self.assertEqual(gen_kanji.fit(rows), rows[1:])

    def test_else_the_lowest_repeated_row_is_dropped(self):
        rows = [7, 7] + self.ROWS[2:12] + [9, 9, 9, 3]
        self.assertEqual(gen_kanji.fit(rows), [7, 7] + self.ROWS[2:12] + [9, 9, 3])

    def test_else_the_two_most_alike_neighbours_are_joined(self):
        rows = [0x0001, 0xff00, 0x00ff, 0x0f0f, 0xf0f0, 0x1111, 0xeeee, 0x3333, 0xcccc, 0x5555, 0xaaaa, 0x1248, 0xedb7, 0x8001, 0x8003, 0x7ffc]
        self.assertEqual(gen_kanji.fit(rows), rows[:13] + [0x8003] + rows[15:])


class Widen(unittest.TestCase):
    def test_a_narrow_letter_is_centred(self):
        self.assertEqual(gen_kanji.widen(0x81, box=False), 0x0810)

    def test_a_narrow_line_drawing_reaches_the_edges_it_reached(self):
        self.assertEqual([gen_kanji.widen(v, box=True) for v in (0x0f, 0xf8, 0x08, 0xff)], [0x00ff, 0xff80, 0x0080, 0xffff])


class Font(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.glyphs = with_font(gen_kanji.glyphs)

    def test_each_set_has_the_count_and_ends_the_documented_ranges_name(self):
        two, three = gen_kanji.codes(2), gen_kanji.codes(3)
        self.assertEqual((len(two), two[0], two[-1]), (524, 0x8140, 0x84be))
        self.assertEqual((len(three), three[0], three[-1]), (2965, 0x889f, 0x9872))

    def test_a_glyph_is_fifteen_rows_of_two_bytes(self):
        self.assertEqual(len(self.glyphs), (524 + 2965) * 30)
        self.assertEqual(self.glyphs[:30], bytes(30))                    # 8140h is the ideographic space
        self.assertNotEqual(self.glyphs[524 * 30:525 * 30], bytes(30))

    def test_the_license_and_the_copyright_travel_with_the_glyphs(self):
        notice = gen_kanji.notice()
        self.assertIn("SIL OPEN FONT LICENSE Version 1.1", notice)
        self.assertIn("Copyright (C) 1998-2026 Roman Czyborra", notice)


class Lookup(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as tmp:
            with_font(lambda: gen_kanji.write(tmp))
            cls.lib = hostc.load("src/kernel/krom.c", include=[tmp])
        for name in ("krom_glyph", "krom_offset"):
            getattr(cls.lib, name).argtypes = [ctypes.c_uint32]
            getattr(cls.lib, name).restype = ctypes.c_int32

    def test_every_code_with_a_glyph_finds_its_own(self):
        wanted = gen_kanji.codes(2) + gen_kanji.codes(3)
        self.assertEqual(len(wanted), 3489)
        self.assertEqual([self.lib.krom_glyph(c) for c in wanted], list(range(len(wanted))))

    def test_no_other_code_has_one(self):
        known = set(gen_kanji.codes(2) + gen_kanji.codes(3))
        self.assertEqual([hex(c) for c in range(0x10000) if c not in known and self.lib.krom_glyph(c) != -1], [])

    def test_the_offset_is_the_number_of_named_codes_before_the_code_in_its_set(self):
        for number in (2, 3):
            self.assertEqual([self.lib.krom_offset(c) for c in gen_kanji.codes(number)], list(range(len(gen_kanji.codes(number)))))
        self.assertEqual([self.lib.krom_offset(c) for c in (0x813f, 0x84bf, 0x889e, 0x9873, 0)], [-1] * 5)

    def test_a_code_in_a_sets_range_that_names_nothing_gives_the_code_itself(self):
        self.assertEqual([self.lib.krom_offset(c) for c in (0x81ad, 0x817f, 0x897f, 0xffff81ad)], [0x81ad, 0x817f, 0x897f, 0x81ad])


if __name__ == "__main__":
    unittest.main()
