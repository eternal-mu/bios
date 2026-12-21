# Wordmark fonts

The modern-look font for the "reliaBIOS" wordmark, vendored from google/fonts, pinned to weight 600 and subset to basic Latin (U+0020-007E) by `../options/src/make_fonts.py`. No CDN.

| File | Family | Licence |
|---|---|---|
| rbsans.woff2 | IBM Plex Sans, renamed "RB Sans" | SIL OFL 1.1 (`rbsans-OFL.txt`, the upstream text) |

Subset output is a Modified Version under the OFL; Reserved Font Names (e.g. "Plex") are not used: not as page family names (`WM rbsans`), not in file names, and not inside the font, whose names `make_fonts.py` replaces with "RB Sans". Its copyright and licence name records (IDs 0, 13, 14) hold the upstream OFL notice (without the Reserved Font Name clause), as `rbsans-OFL.txt` does.

## The retro pixel font

One pixel font for every retro surface: the boot wordmark, the Neo Geo fix-layer text, and in-BIOS text. `PressStart2P-Regular.ttf` is vendored unmodified from google/fonts (`ofl/pressstart2p`), SIL OFL 1.1 (`PressStart2P-OFL.txt`); it has true lowercase and an exact 8x8 grid (125 font units per pixel, cap height 7 px, 1 px descender), so every glyph is an 8x8 fix-layer tile at 1:1 with no scaling or anti-aliasing. The glyph bitmaps are read from the file at build time (`../options/src/pixelfont.py`, standard library only) and its sha256 is pinned in `../options/src/brand_core.py`. Checked and rejected: Pixelify Sans (outlines are not on a pixel grid, so it only fits after resampling), Micro 5 (5 px caps, 1 px strokes: too small for the wordmark), Jersey 10 (10 px caps), Tiny5 (variable, jittered), Silkscreen (small caps only).
