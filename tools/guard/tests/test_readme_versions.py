# SPDX-License-Identifier: MPL-2.0
import importlib.util
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("readme_versions_mod", os.path.join(HERE, "..", "..", "readme_versions.py"))
rv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rv)

CHANGELOG = """# Changelog

## [Unreleased]

### alpha 1.0.2
- x

### alpha 1.0.10
- x

### alpha 1.0.9
- x

### beta 0.2.0
- x
"""

README = """text

| BIOS | System | CPU | Image (root name) | Version | State | Where it stands |
|---|---|---|---|---|---|---|
| `alpha/` | A | 6502 | `a.rom` | 1.0.0 | released | Done |
| `beta/` | B | Z80 | `b.rom` | 0.2.0 | in progress | Some |
| `gamma/` | G | Z80 | `g.rom` | 0.0.1 | planned | None |
| PC | Other | | | | planned | Not started |
"""


class ReadmeVersions(unittest.TestCase):
    def test_newest_is_highest_not_last_or_lexical(self):
        self.assertEqual(rv.newest_versions(CHANGELOG), {"alpha": "1.0.10", "beta": "0.2.0"})

    def test_stale_table_is_rewritten_only_in_version_cell(self):
        out, warns = rv.sync(README, rv.newest_versions(CHANGELOG))
        self.assertIn("| `alpha/` | A | 6502 | `a.rom` | 1.0.10 | released | Done |", out)
        lines_in, lines_out = README.split("\n"), out.split("\n")
        self.assertEqual([i for i, (a, b) in enumerate(zip(lines_in, lines_out)) if a != b], [4])

    def test_up_to_date_table_is_unchanged(self):
        v = {"alpha": "1.0.0", "beta": "0.2.0"}
        out, warns = rv.sync(README, v)
        self.assertEqual(out, README)

    def test_system_missing_from_changelog_keeps_row_and_warns(self):
        out, warns = rv.sync(README, {"alpha": "1.0.10"})
        self.assertIn("| `beta/` | B | Z80 | `b.rom` | 0.2.0 | in progress | Some |", out)
        self.assertTrue(any("beta" in w for w in warns))
        self.assertFalse(any("PC" in w for w in warns))

    def test_malformed_heading_is_ignored(self):
        text = "### alpha 1.0\n### alpha v2\n### alpha 1.2.3 extra\n### alpha 1.2.3\n"
        self.assertEqual(rv.newest_versions(text), {"alpha": "1.2.3"})

    def test_cli_check_exit_codes(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            c, r = os.path.join(d, "C.md"), os.path.join(d, "R.md")
            open(c, "w").write(CHANGELOG)
            open(r, "w").write(README)
            self.assertEqual(rv.main(["x", "--check", "--changelog", c, "--readme", r]), 1)
            self.assertEqual(rv.main(["x", "--changelog", c, "--readme", r]), 0)
            self.assertEqual(rv.main(["x", "--check", "--changelog", c, "--readme", r]), 0)


if __name__ == "__main__":
    unittest.main()
