#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
"""Checks the two looks (MPL-2.0). python3 branding/options/src/check_looks.py
Modern marks must be anti-aliased (partial-alpha edge pixels), retro marks hard-edged (alpha 0/255 only),
modern light shades >=4.5:1 on white, and the page must not pixelate any modern image.
Screenshots: src/shot_looks.cjs (Playwright; the boots are SMIL, so a plain chrome --screenshot shows frame 0)."""
import os, re, sys
from PIL import Image
sys.path.insert(0, os.path.dirname(__file__)); import make_options as m

L = os.path.join(m.OUT, "looks"); bad = []
def alphas(path): return Image.open(path).convert("RGBA").getchannel("A").getdata()
for w in (16, 32, 64, 512):
    soft = sum(1 for a in alphas(f"{L}/modern/mark-{w}.png") if 0 < a < 255)
    hard = sum(1 for a in alphas(f"{L}/retro/mark-{w}.png") if 0 < a < 255)
    print(f"{w:>3}px  modern edge pixels anti-aliased: {soft:>5}   retro partial pixels: {hard}")
    if soft == 0: bad.append(f"modern {w}px has no anti-aliased edges")
    if hard: bad.append(f"retro {w}px has soft pixels")
for p in m.PALETTES:
    c = m.contrast(m.modern(p)["light"], "#FFFFFF")
    if c < 4.5: bad.append(f"{p} modern light {c:.2f}:1")
html = open(f"{m.OUT}/index.html").read()
if re.search(r'class="px" src="img/[^"]*modern', html): bad.append("a modern image is pixelated on the page")
from fontTools.ttLib import TTFont
from make_fonts import FONTS, OUT as FD
for k in FONTS:  # every wordmark font vendored, licensed, covers the word, and is wired into the page
    f = f"{FD}/{k}.woff2"
    if not (os.path.exists(f) and os.path.exists(f"{FD}/{k}-OFL.txt")): bad.append(f"font {k} or its licence missing"); continue
    cmap = TTFont(f).getBestCmap(); miss = [c for c in m.WORD if ord(c) not in cmap]
    if miss: bad.append(f"font {k} lacks {miss}")
    if f"url(../fonts/{k}.woff2)" not in html: bad.append(f"font {k} not on the page")
print("FAIL: " + "; ".join(bad) if bad else "ok"); sys.exit(1 if bad else 0)
