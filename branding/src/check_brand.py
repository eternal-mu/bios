#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
"""Checks the final brand set (MPL-2.0). python3 branding/src/check_brand.py   (run make_brand.py first)
Every expected file present; every colour role >= 4.5:1 on its ground (and the header on GitHub's grounds); modern rasters
anti-aliased (no pixelated modern export), retro marks hard-edged; PNG sizes right; favicon 16/32/48; social preview 1280x640 < 1 MB;
boot exports at 2x and animated; SVG text is outlines (no font needed)."""
import os, re, sys
from PIL import Image
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import make_brand as b  # noqa: E402
m = b.m
bad = []
p = lambda r: os.path.join(b.B, r)

miss = [f for f in b.expected() if not os.path.exists(p(f))]
bad += [f"missing {f}" for f in miss]
for on, r in b.ROLES.items():
    for k in ("mark", "word", "muted", "accent"):
        if (c := m.contrast(r[k], r["ground"])) < 4.5: bad.append(f"{on} {k} {c:.2f}:1 on its ground")
    for k in ("mark", "word", "muted"):
        if (c := m.contrast(r[k], b.GITHUB[on])) < 4.5: bad.append(f"{on} {k} {c:.2f}:1 on GitHub {on}")
if miss: print("FAIL: " + "; ".join(bad)); sys.exit(1)

def partial(path): return sum(1 for a in Image.open(path).convert("RGBA").getchannel("A").getdata() if 0 < a < 255)
for on in ("dark", "light"):
    for s in b.SIZES:
        mo, re_ = p(f"marks/modern/mark-{on}-{s}.png"), p(f"marks/retro/mark-{on}-{s}.png")
        for f in (mo, re_):
            if Image.open(f).size != (s, s): bad.append(f"{f} is not {s}x{s}")
        if partial(mo) == 0: bad.append(f"modern mark {on} {s}px is pixelated")
        if partial(re_): bad.append(f"retro mark {on} {s}px has soft pixels")
    for kind in ("horizontal", "stacked"):
        for w in b.LOCKUP_W:
            if partial(p(f"lockups/modern/{kind}-{on}-{w}.png")) == 0: bad.append(f"modern {kind} {on} {w} is pixelated")
            if Image.open(p(f"lockups/modern/{kind}-{on}-{w}.png")).width != w: bad.append(f"lockup {kind} {on} {w} width")
ico = Image.open(p("icons/favicon.ico"))
if set(ico.info.get("sizes", ())) != {(16, 16), (32, 32), (48, 48)}: bad.append(f"favicon sizes {ico.info.get('sizes')}")
if Image.open(p("icons/apple-touch-icon.png")).size != (180, 180): bad.append("apple-touch-icon not 180x180")
sp = p("github/social-preview.png")
if Image.open(sp).size != (1280, 640) or os.path.getsize(sp) >= 1 << 20: bad.append("social preview not 1280x640 under 1 MB")
w = Image.open(p("boot/grow-retro@2x.webp"))
if w.size != (1280, 896) or getattr(w, "n_frames", 1) < 10: bad.append(f"retro boot {w.size} {getattr(w, 'n_frames', 1)} frames")
ms = open(p("boot/grow-modern@2x.svg")).read()
if 'width="1280" height="896"' not in ms or "<animate" not in ms: bad.append("modern boot not 2x or not animated")
for f in b.expected():
    if f.endswith(".svg") and "<text" in open(p(f)).read(): bad.append(f"{f} has live text")
readme = open(os.path.join(b.B, "..", "README.md")).read()
if not re.search(r'prefers-color-scheme: dark\)" srcset="branding/readme/header-dark.svg"', readme): bad.append("README header missing")
print(f"{len(b.expected())} files; " + ("FAIL: " + "; ".join(bad) if bad else "ok")); sys.exit(1 if bad else 0)
