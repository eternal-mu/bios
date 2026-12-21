#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
"""Vendors the wordmark fonts (MPL-2.0). python3 make_fonts.py <dir of google/fonts ofl/<name>/ checkouts>
Pins each variable font to weight 600, subsets to basic Latin (U+0020-007E), writes WOFF2 + licence to branding/fonts/."""
import os, shutil, sys
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont
from fontTools import subset

FONTS = {  # key: (google/fonts dir, file, axes pinned, family name on the page)
    "rbsans": ("ibmplexsans", "IBMPlexSanswdth-wght.ttf", {"wght": 600, "wdth": 100}, "RB Sans"),
}
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "fonts")
# OFL condition 3: a Modified Version (the pinned subset) must not carry a Reserved Font Name, so the font's own names are replaced.
RENAMED = {"rbsans": "RB Sans"}
# The upstream OFL notice (rbsans-OFL.txt, line 1 and the licence's own pointer) for name IDs 0, 13 and 14; the Reserved Font Name clause of the
# upstream line is left out, because the renamed font carries no Reserved Font Name.
NOTICE = {
    0: "Copyright \u00a9 2017 IBM Corp.",
    13: "This Font Software is licensed under the SIL Open Font License, Version 1.1. This license is available with a FAQ at: https://openfontlicense.org",
    14: "https://openfontlicense.org",
}


def rename(ft, family):
    """Replace the family, full, unique and PostScript names (IDs 1, 3, 4, 6, 16) with `family`, at the instance's weight."""
    style = {400: "Regular", 500: "Medium", 600: "SemiBold", 700: "Bold"}.get(ft["OS/2"].usWeightClass, "Regular")
    ps = family.replace(" ", "") + "-" + style
    version = ft["name"].getDebugName(5) or ""
    for rec in list(ft["name"].names):
        if rec.nameID == 1 or rec.nameID == 16:
            rec.string = family
        elif rec.nameID == 2:
            rec.string = style
        elif rec.nameID == 3:
            rec.string = f"{ps};{version}"
        elif rec.nameID == 4:
            rec.string = f"{family} {style}"
        elif rec.nameID == 6:
            rec.string = ps
    for name_id, text in NOTICE.items():
        ft["name"].setName(text, name_id, 3, 1, 0x409)

if __name__ == "__main__":
    src = sys.argv[1]
    for k, (d, f, axes, _) in FONTS.items():
        ft = instantiateVariableFont(TTFont(os.path.join(src, d, f)), axes)
        opt = subset.Options(); opt.flavor = "woff2"; opt.layout_features = ["kern", "liga", "calt"]
        s = subset.Subsetter(opt); s.populate(unicodes=range(0x20, 0x7F)); s.subset(ft)
        rename(ft, RENAMED[k])
        ft.flavor = "woff2"; ft.save(os.path.join(OUT, f"{k}.woff2"))
        shutil.copy(os.path.join(src, d, "OFL.txt"), os.path.join(OUT, f"{k}-OFL.txt"))
        print(k, os.path.getsize(os.path.join(OUT, f"{k}.woff2")))
