# SPDX-License-Identifier: MPL-2.0
import importlib.util
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("changelog_mod", os.path.join(HERE, "..", "changelog.py"))
cg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cg)

GOOD = """# Changelog

Any prose, with `code` and sentences. Step 3 and 4 of 5 are fine here.

## [Unreleased]

## [0.2.0] - 2026-12-11

### neogeo 1.0.0
- Full drop-in set: 68000 BIOS, Z80 BIOS, zoom table, fix layer

### Changed
- Two zips: stable and unstable

[Unreleased]: https://example.invalid/compare
"""


class ChangelogGuardTest(unittest.TestCase):
    def bad(self, tail):
        return cg.violations(GOOD + tail, "C.md")

    def test_sample_passes(self):
        self.assertEqual(cg.violations(GOOD, "C.md"), [])

    def test_text_before_first_heading_ignored(self):
        self.assertEqual(cg.violations("`x` round 2 fuzz\n- " + "w " * 30 + "\n## [Unreleased]\n", "C.md"), [])

    def test_long_bullet_fails(self):
        self.assertEqual(len(self.bad("- " + " ".join(["w"] * 13) + "\n")), 1)

    def test_twelve_words_pass(self):
        self.assertEqual(self.bad("- " + " ".join(["w"] * 12) + "\n"), [])

    def test_continuation_and_indented_bullet_fail(self):
        self.assertEqual(len(self.bad("  more text\n")), 1)
        self.assertEqual(len(self.bad("  - nested\n")), 1)

    def test_paragraph_fails(self):
        self.assertEqual(len(self.bad("Some paragraph.\n")), 1)

    def test_backtick_fails(self):
        self.assertEqual(len(self.bad("- Uses `check.sh`\n")), 1)

    def test_status_words_fail(self):
        for t in ("pass round 3", "TODO list", "WIP", "calls 60 of 61", "In progress", "fuzz run"):
            self.assertEqual(len(self.bad(f"- {t}\n")), 1, t)

    def test_message_has_file_and_line(self):
        v = self.bad("- `x`\n")
        self.assertTrue(v[0].startswith("C.md:%d: " % (GOOD.count("\n") + 1)))

    def test_bad_heading_fails(self):
        self.assertEqual(len(self.bad("## Whatever\n")), 1)


if __name__ == "__main__":
    unittest.main()
