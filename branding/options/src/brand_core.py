# SPDX-License-Identifier: MPL-2.0
"""The brand facts every boot animation is generated from: the pixel font (glyph bitmaps read from the vendored OFL font), the wordmark and its kerning, the L2 bars and the Grow timing.

Standard library only, so the BIOS builds can import it without an imaging library (neogeo/sfix/gen_sfix.py does, at build time).
branding/options/src/make_options.py re-exports it: one copy of each fact. A change here reaches every BIOS image on its next build."""
import math
import os
import sys
from fractions import Fraction

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pixelfont  # noqa: E402

# The one retro pixel font (SIL OFL 1.1, vendored unmodified in branding/fonts/): the wordmark, the Neo Geo fix-layer text and any in-BIOS text
# all take their glyph bitmaps from it, read at build time. The sha256 pins the file so a changed font is a deliberate change.
FONT_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "fonts", "PressStart2P-Regular.ttf")
FONT_SHA256 = "034c77f1f05ec89421e4a63f0e3a4ca1ecf852cc6d2bf611f126f275728e017d"
_pf = pixelfont.PixelFont(FONT_FILE, FONT_SHA256)
FONT = _pf.cells         # {char: 8 rows of 8 'X'/'.'} for printable ASCII, 1:1 with the 8x8 fix-layer tile; row 0 is the top
ADVANCE = _pf.advance    # {char: the font's own advance in pixels}: 8 for every glyph (it is a cell font)
CAP = _pf.cap            # cap height in pixels: 7, so the wordmark is 7 pixels tall
WORD = "reliaBIOS"
RECTS = [(4, 6, 56, 12), (4, 26, 36, 12), (4, 46, 14, 12), (46, 46, 14, 12)]  # L2 on a 64 grid
# Retro Grow timing, in seconds (one copy: the retro frames below, the jingles and the Neo Geo boot animation read these):
BAR_STAGGER = 0.08  # bar i starts growing at i * BAR_STAGGER
BAR_GROW = 0.3      # each bar takes this long, with an ease-out
WORD_T = 0.6        # the bars settle by ~0.54 s, then the word takes 0.5 s
WORD_STEP = 0.125   # the word fades up in 4 steps of this length

BOOT_WORD_PX = 4  # one font pixel of the boot wordmark in px of the 640x448 design (the 320x224 Neo Geo screen draws it at half: 2 px)
WORD_GAP = 1  # blank font pixels between the ink of every adjacent letter pair (proportional: a glyph advances by its ink width + this)

def ink_cols(rows):
    """(first, last) inked column of a glyph: the cell is 8 wide, the ink of a narrow letter (l, i, I) is less, so it advances by its ink."""
    cols = [x for row in rows for x, c in enumerate(row) if c == "X"]
    return min(cols), max(cols)

def word_layout(word=WORD):
    """[(letter, ink x0, ink x1)] with x in font pixels from the word's left edge: each letter's ink starts WORD_GAP after the last ends."""
    out, x = [], 0
    for ch in word:
        assert not any("X" in r for r in FONT[ch][CAP:]), "%r has a descender: the wordmark is %d rows" % (ch, CAP)
        a, b = ink_cols(FONT[ch]); out.append((ch, x, x + b - a)); x += b - a + 1 + WORD_GAP
    return out

def word_rows(word=WORD):
    """The wordmark as 7 rows of X/. with no outer padding: its width is the sum of the ink widths plus WORD_GAP between letters."""
    rows = [["."] * (word_layout(word)[-1][2] + 1) for _ in range(CAP)]
    for ch, x0, _ in word_layout(word):
        a, b = ink_cols(FONT[ch])
        for r in range(CAP):
            rows[r][x0:x0 + b - a + 1] = FONT[ch][r][a:b + 1]
    return ["".join(r) for r in rows]



# ---- the Grow animation at 60 fps, shared by every BIOS that plays it (neogeo/sfix/gen_sfix.py, coleco/gen_boot.py) ----
FPS = 60


def beat_frame(seconds, fps=FPS):
    """The first frame at or after a beat (seconds, a Fraction or a string like '0.6'): a beat on a frame edge lands on it, a beat
    between two frames (the word's second and fourth steps, at 43.5 and 58.5 at 60 fps) on the next one, at most 1/fps s late.
    `fps` is the frame rate of the build (60 for NTSC, 50 for PAL)."""
    return math.ceil(Fraction(seconds) * fps)


def word_step_frame(f, fps=FPS):
    """The word step shown on frame f (-1 before the wordmark, then 0..3), in exact arithmetic: a frame shows the step whose beat is
    at or before the frame's time."""
    d = Fraction(f, fps) - Fraction(str(WORD_T))
    return -1 if d < 0 else min(3, int(d // Fraction(str(WORD_STEP))))


def bar_width(i, w, t):
    """Pixels of bar i (full width w on the 64 grid) grown at time t seconds: staggered start, ease-out cubic."""
    x0 = max(0.0, min(1.0, (t - i * BAR_STAGGER) / BAR_GROW))
    return round(w * (1 - (1 - x0) ** 3))
