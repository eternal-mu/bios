# SPDX-License-Identifier: MPL-2.0
"""The command line's choices."""
import unittest

from ps1run import ps1run, suites



class Choices(unittest.TestCase):
    def test_default_cells_are_both_cores_and_the_recompiler_in_all_regions(self):
        self.assertEqual(len(ps1run.cells("all", "all")), 9)
        self.assertEqual(ps1run.cells("beetle", "eu"), [("beetle", "eu")])

    def test_suites_are_checked_by_name(self):
        self.assertEqual(ps1run.chosen("all"), list(suites.SUITES))
        self.assertEqual(ps1run.chosen("card,pads"), ["card", "pads"])
        with self.assertRaises(SystemExit):
            ps1run.chosen("cards")


if __name__ == "__main__":
    unittest.main()
