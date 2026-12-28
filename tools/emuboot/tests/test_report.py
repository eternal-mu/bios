# SPDX-License-Identifier: MPL-2.0
"""The verdict text: one line per check, the names that differ, a total."""
import unittest

from emuboot.report import Check, format_results


class FormatTests(unittest.TestCase):
    def test_pass_fail_note_differs_and_total(self):
        out = format_results([Check("a", True), Check("b", False, "why", ["x", "y"])])
        self.assertEqual(out.splitlines(), ["PASS a", "FAIL b", "    note: why", "    differs: x", "    differs: y", "2 checks, 1 failed"])

    def test_two_checks_do_not_share_a_differs_list(self):
        a, b = Check("a", True), Check("b", True)
        a.differs.append("x")
        self.assertEqual(b.differs, [])


if __name__ == "__main__":
    unittest.main()
