# SPDX-License-Identifier: MPL-2.0
import os
import unittest

from fontTools.ttLib import TTFont

import make_fonts

WOFF2 = os.path.join(make_fonts.OUT, "rbsans.woff2")


class NameTableTest(unittest.TestCase):
    def setUp(self):
        self.names = {r.nameID: r.toUnicode() for r in TTFont(WOFF2)["name"].names}

    def test_the_notice_ids_hold_the_upstream_ofl_strings(self):
        for i, text in make_fonts.NOTICE.items():
            self.assertEqual(self.names[i], text, i)
        with open(os.path.join(make_fonts.OUT, "rbsans-OFL.txt"), encoding="utf-8") as f:
            self.assertTrue(f.readline().startswith(self.names[0]))

    def test_the_family_is_renamed_and_no_name_carries_the_reserved_font_name(self):
        self.assertEqual(self.names[1], "RB Sans")
        self.assertEqual(self.names[6], "RBSans-SemiBold")
        for i, text in self.names.items():
            self.assertNotIn("plex", text.lower(), i)
        raw = open(WOFF2, "rb").read()
        self.assertNotIn(b"Plex", raw)

    def test_rename_sets_the_notice_ids_on_a_font_that_lacks_them(self):
        ft = TTFont(WOFF2)
        for i in make_fonts.NOTICE:
            ft["name"].removeNames(nameID=i)
        make_fonts.rename(ft, "RB Sans")
        self.assertEqual({i: ft["name"].getDebugName(i) for i in make_fonts.NOTICE}, make_fonts.NOTICE)


if __name__ == "__main__":
    unittest.main()
