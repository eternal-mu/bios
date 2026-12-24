# SPDX-License-Identifier: MPL-2.0
"""The documented behaviour the call checks are judged against (psx-spx, Kernel chapter), and the list of entries."""
import unittest

from ps1run import calls, models, suites


class Table(unittest.TestCase):
    def test_every_documented_entry_is_classified_once(self):
        keys = [(e.table, e.number) for e in calls.ENTRIES]
        want = [(0xa0, n) for n in range(0xb5)] + [(0xb0, n) for n in range(0x5e)] + [(0xc0, n) for n in range(0x1e)]
        self.assertEqual(sorted(keys), sorted(want))
        self.assertEqual(len(keys), len(set(keys)))

    def test_each_entry_says_how_it_is_covered(self):
        for e in calls.ENTRIES:
            self.assertIn(e.how, calls.HOW, e.name)
            if e.how == "not-called":
                self.assertTrue(e.why, e.name)

    def test_every_entry_the_harness_calls_has_a_check(self):
        want = {(e.table, e.number) for e in calls.ENTRIES if e.how != "not-called"}
        self.assertEqual(sorted("%02X:%02X" % k for k in want - suites.covered_calls()), [])

    def test_no_check_calls_an_entry_that_is_not_to_be_called(self):
        never = {(e.table, e.number) for e in calls.ENTRIES if e.how == "not-called"}
        self.assertEqual(sorted(suites.covered_calls() & never), [])

    def test_check_names_are_unique_and_every_suite_has_some(self):
        keys = [c.key for c in suites.CASES]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual({c.suite for c in suites.CASES}, set(suites.SUITES))


class Models(unittest.TestCase):
    def test_strtol(self):
        for text, base, want in ((b"  \t123x", 10, (123, 6)), (b"-45", 10, (-45, 3)), (b"+4", 10, (0, 0)), (b"0x1F!", 10, (31, 4)), (b"0b101", 10, (5, 5)),
                                 (b"o17", 10, (15, 3)), (b"zz", 36, (35 * 36 + 35, 2)), (b"19", 8, (1, 1))):
            self.assertEqual(models.strtol(text, base), want, text)

    def test_strtoul_takes_no_minus(self):
        self.assertEqual(models.strtoul(b"-45", 10), (0, 0))

    def test_todigit(self):
        self.assertEqual([models.todigit(ord(c)) for c in "7aZ-"], [7, 10, 35, 0x98967f])

    def test_rand_is_the_documented_generator(self):
        seq = models.rand_sequence(1, 3)
        x = 1
        for got in seq:
            x = (x * 0x41c64e6d + 0x3039) & 0xffffffff
            self.assertEqual(got, (x >> 16) & 0x7fff)

    def test_memcmp_returns_the_difference_after_the_mismatch(self):
        self.assertEqual(models.memcmp(b"abcd\0", b"abXd\0", 4), 0)        # mismatch at 2, the bytes at 3 agree
        self.assertEqual(models.memcmp(b"abcz\0", b"abXd\0", 4), ord("z") - ord("d"))
        self.assertEqual(models.memcmp(b"same\0", b"same\0", 4), 0)

    def test_strstr_goes_on_past_the_byte_that_broke_a_match(self):
        self.assertEqual(models.strstr(b"aaab", b"ab"), 2)
        self.assertEqual(models.strstr(b"axab", b"ab"), 2)
        self.assertIsNone(models.strstr(b"aab", b"ab"))
        self.assertIsNone(models.strstr(b"aaaab", b"ab"))

    def test_strstr_one_byte_needles_and_empty_strings(self):
        self.assertEqual(models.strstr(b"xyz", b"z"), 0)
        self.assertIsNone(models.strstr(b"xyz", b"q"))
        self.assertIsNone(models.strstr(b"", b"a"))
        self.assertIsNone(models.strstr(b"a", b""))

    def test_printf_counts_only_what_conversions_produce(self):
        self.assertEqual(models.printf_count("<%u>%n", [16409]), 5)
        self.assertEqual(models.printf_count("ab%n", []), 0)
        self.assertEqual(models.printf_count("%%%n", []), 1)
        self.assertEqual(models.printf_count("%7d,%s%c%n", [42, b"xy", 65]), 10)

    def test_strstr_does_not_step_back(self):
        self.assertIsNone(models.strstr(b"aaab", b"aab"))
        self.assertEqual(models.strstr(b"hello", b"ll"), 2)

    def test_strtok_single_separator_skips_runs(self):
        self.assertEqual(models.strtok(b",,TEXT,,,END", b","), [b"", b"TEXT", b"END"])

    def test_strncat_and_strncpy(self):
        self.assertEqual(models.strncpy(b"ab", 4), b"ab\0\0")
        self.assertEqual(models.strncpy(b"abcdef", 3), b"abc")


if __name__ == "__main__":
    unittest.main()
