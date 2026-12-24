# SPDX-License-Identifier: MPL-2.0
"""More of the documented behaviour (psx-spx, Kernel chapter): strings, memory and number calls."""
import unittest

from ps1run import models


class Numbers(unittest.TestCase):
    def test_atoi_takes_a_leading_zero_as_octal(self):
        for text, want in ((b"017", 15), (b"0x1f", 31), (b"0b11", 3), (b"19", 19), (b"-19", -19), (b"0", 0), (b"  7z", 7), (b"q", 0)):
            self.assertEqual(models.atoi(text), want, text)

    def test_abs_wraps_at_the_lowest_value(self):
        self.assertEqual(models.c_abs(0xfffffffb), 5)
        self.assertEqual(models.c_abs(5), 5)
        self.assertEqual(models.c_abs(0x80000000), 0x80000000)

    def test_case_change_keeps_the_low_byte(self):
        self.assertEqual((models.toupper(ord("a")), models.toupper(0x1200 | ord("b")), models.toupper(ord("5"))), (65, 66, 53))
        self.assertEqual((models.tolower(ord("Q")), models.tolower(ord("q")), models.tolower(ord("["))), (113, 113, 91))


class Strings(unittest.TestCase):
    def test_index_and_rindex(self):
        self.assertEqual((models.index(b"abcabc", ord("b")), models.rindex(b"abcabc", ord("b"))), (1, 4))
        self.assertEqual((models.index(b"abc", 0), models.rindex(b"abc", 0)), (3, 3))
        self.assertEqual((models.index(b"abc", ord("z")), models.rindex(b"abc", ord("z"))), (None, None))

    def test_strpbrk_gives_the_start_back_when_nothing_matches(self):
        self.assertEqual(models.strpbrk(b"hello", b"xl"), 2)
        self.assertEqual(models.strpbrk(b"hello", b"xyz"), 0)
        self.assertIsNone(models.strpbrk(b"", b"xyz"))

    def test_strncat_clips_and_ends_the_string(self):
        self.assertEqual(models.strncat(b"ab", b"cdef", 2), b"abcd\0")
        self.assertEqual(models.strncat(b"ab", b"cd", 9), b"abcd\0")
        self.assertEqual(models.strncat(b"ab", b"cd", 0), b"ab\0")

    def test_case_change_from_80h_is_the_byte_or_the_byte_moved_as_a_letter_sign_extended(self):
        self.assertEqual(models.case_changes(0x161), ({0x41}, {0x61}))
        self.assertEqual(models.case_changes(0xd8), ({0xffffffd8, 0xffffffb8}, {0xffffffd8, 0xfffffff8}))
        self.assertEqual(models.case_changes(0x41f2)[1], {0xfffffff2, 0x12})
        self.assertEqual(models.case_changes(0x80)[0], {0xffffff80, 0x60})

    def test_refusals(self):
        self.assertEqual(models.strcmp_null(0, 0), 0)
        self.assertEqual(models.strcmp_null(0, 5), -1)
        self.assertEqual(models.strcmp_null(5, 0), 1)


class Tokenising(unittest.TestCase):
    def calls(self, text, first, *later):
        model = models.Tokens()
        return [model.first(text, first)] + [model.later(seps) for seps in later]

    def test_one_distinct_separator_nulls_its_run_and_one_more_byte(self):
        self.assertEqual(self.calls(b",,TEXT,,,END", b",", b",", b",", b","), [b"", b"EXT", b"ND", None])
        self.assertEqual(self.calls(b"a,b", b",,", b",,"), [b"a", None])
        model = models.Tokens()
        model.first(b"a,,,bcd", b",")
        self.assertEqual(bytes(model.buffer[:8]), b"a\0\0\0\0cd\0")

    def test_two_different_separators_or_the_strings_end_skip_nothing(self):
        self.assertEqual(self.calls(b",,x", b",;", b",;", b",;", b",;"), [b"", b"", b"x", None])
        model = models.Tokens()
        model.first(b"q" * 8, b",")
        self.assertEqual(model.first(b"ab", b","), b"ab")
        self.assertEqual(model.later(b","), b"qqqqq")

    def test_the_list_of_the_call_that_found_the_token_settles_the_place(self):
        self.assertEqual(self.calls(b"a,,b", b",", b",;"), [b"a", None])
        self.assertEqual(self.calls(b"a,,b", b",;", b","), [b"a", b""])

    def test_an_empty_first_string_leaves_no_place(self):
        model = models.Tokens()
        model.first(b"a;b", b";,")
        self.assertIsNone(model.first(b"", b";"))
        self.assertIsNone(model.later(b";"))

    def test_the_place_past_byte_ffh_is_marked(self):
        model = models.Tokens()
        model.first(b"q" * 300, b",")
        self.assertTrue(model.lost)
        self.assertIsNone(model.later(b","))
        model.first(b"a,b,c", b",")
        self.assertFalse(model.lost)


if __name__ == "__main__":
    unittest.main()
