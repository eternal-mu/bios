# SPDX-License-Identifier: MPL-2.0
"""The brand renderer's retro wordmark has the same gap between every adjacent pair (python3 -m unittest discover -s branding/src).
Needs Pillow and fontTools, as make_brand.py does; skipped without them."""
import os, re, sys, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "options", "src"))
try:
    import make_brand as b
except ImportError:
    b = None
from test_brand_core import empty_runs  # noqa: E402


@unittest.skipUnless(b, "Pillow or fontTools missing")
class BrandSvg(unittest.TestCase):
    def test_every_pair_has_the_same_gap_in_the_brand_svg(self):
        g, w, h = b.pixel_word("#fff", px=4)
        xs = sorted({int(x) // 4 for x in re.findall(r'<rect x="(\d+)"', g)})
        self.assertEqual(empty_runs([x in xs for x in range(xs[-1] + 1)]), [b.m.WORD_GAP] * (len(b.m.WORD) - 1))
        self.assertEqual((xs[0], w), (0, (xs[-1] + 1) * 4))   # no outer padding: the width is the ink's


if __name__ == "__main__":
    unittest.main()
