#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
"""Open Neo Geo fix ROM (sfix) and the boot animation's frame data, both generated here from original art.

  gen_sfix.py sfix OUT.bin    the 128 KiB system fix ROM: an original 8x8 font plus the reliaBIOS mark and wordmark tiles
  gen_sfix.py inc OUT.inc     eyecatch_data.inc (generated into the build's temp dir, never committed): the palette words and the per-frame tile maps the BIOS draws

Nothing here is read from, or compared with, any vendor ROM. The art is the project's own: the brand's OFL pixel font (Press Start 2P, branding/fonts/, glyphs read at build time),
the L2 mark (four bars on a 64 grid) and the "reliaBIOS" pixel wordmark of the retro Grow boot (palette P2), played at its
full brand length (the font, kerning, bars and timings are imported from branding/options/src/brand_core.py, never retyped here). Standard library only.

Fix tile format (public Neo Geo development wiki, "Fix graphics format"): 8x8 pixels, 4 bits per pixel, 32 bytes. Byte offset in
the tile = H*16 + C*8 + line, with H=1 the left half and C the column pair within the half; a byte holds two pixels, the left
one in bits 0-3 and the right one in bits 4-7.
"""
import math
import os
import re
import sys
from fractions import Fraction

# ---- the brand facts: one copy, imported at build time (a change under branding/ reaches the images on the next build) ----
# branding/options/src/brand_core.py is standard library only: the pixel font's glyph bitmaps, the wordmark kerning, the L2 bars and the Grow timing.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "branding", "options", "src"))
import brand_core as brand  # noqa: E402

# ---- layout of the 4096-tile ROM ----
TILES = 4096
BLANK = 0xFF           # the cleared fix cell (FIX_CLEAR writes it); an all-zero tile
FIRST_ART = 0x100      # mark and wordmark tiles are numbered from here

# ---- screen (fix map cells are 8x8; the visible area is 40 columns by map rows 2..29) ----
SCREEN_W, SCREEN_H = 320, 224
MARK_COL, MARK_ROW = 16, 7          # map column and row of the mark's top-left tile (64x64 px = 8x8 tiles, centred)
WORD_COL, WORD_ROW = 10, 17         # map column and row of the wordmark region (20 x 4 tiles = 160 x 32 px)
WORD_COLS, WORD_ROWS = 20, 4
WORD_SCALE = brand.BOOT_WORD_PX // 2   # 320x224 is half of the 640x448 design: one font pixel = 2 px
WORD_DY = 2                         # wordmark offset inside its region at rest (leaves room below for the 3-font-pixel rise)

# ---- colours: palette P2 "Phosphor". Colour indexes in the fix palette: 1 text, 2 mark, 3 wordmark ----
P_MARK, P_ACCENT, P_GROUND, P_WORD = "#23913F", "#7CFC9A", "#07110A", "#F1F7F0"
TEXT_COLOUR = P_WORD

# ---- timing: B4 "Grow" at 60 fps, at its full brand length (the repo rule in CONTRIBUTING.md, a BIOS that owns the boot screen plays it whole) ----
# Exact fractions, so a beat on a frame edge is exact.
def brand_constant(name):
    return Fraction(str(getattr(brand, name)))


FPS = 60                            # the brand animation's frame rate; the Neo Geo runs at about 59.18 Hz, so a frame is 16.9 ms there
BEAT_BAR_STAGGER, BEAT_BAR_GROW = brand_constant("BAR_STAGGER"), brand_constant("BAR_GROW")   # seconds: bar i starts at i*STAGGER, takes GROW
BEAT_WORD_T, BEAT_WORD_STEP = brand_constant("WORD_T"), brand_constant("WORD_STEP")           # the word starts once the bars settle, then 4 steps
B4_STAGGER, B4_GROW, B4_WORD_T, B4_WORD_STEP = (float(v) for v in (BEAT_BAR_STAGGER, BEAT_BAR_GROW, BEAT_WORD_T, BEAT_WORD_STEP))
B4_END = B4_WORD_T + 3 * B4_WORD_STEP   # time of the last change
HOLD = 30                           # frames the finished picture stays up: 0.5 s


beat_frame = brand.beat_frame   # one copy, in branding/options/src/brand_core.py


LAST_CHANGE = beat_frame(BEAT_WORD_T + 3 * BEAT_WORD_STEP)   # the frame of the word's last step: 59
FRAMES = LAST_CHANGE + 1                                     # frames with a record of their own, 0..LAST_CHANGE
BOOT_FRAMES = FRAMES + HOLD                                  # vertical blanks the start screen stays up: 90, 1.5 s

RECTS = brand.RECTS   # L2 on a 64 grid: x, y, w, h

# ---- the font: one, the brand's (the vendored OFL pixel font, read at build time): text tiles and the wordmark share its glyphs ----
FONT = brand.FONT   # {char: 8 rows of 8 'X'/'.'}, the 8x8 fix tile at 1:1
# The wordmark: its glyphs, kerning and layout are the brand's (branding/options/src/brand_core.py).
WORD = brand.WORD
WORD_GAP = brand.WORD_GAP
glyph = brand.FONT.__getitem__
CAP = brand.CAP
ink_cols = brand.ink_cols
word_layout = brand.word_layout
WORD_FONT_W = word_layout()[-1][2] + 1   # the word's width in font pixels
WORD_DX = (WORD_COLS * 8 - WORD_FONT_W * WORD_SCALE) // 2   # centred in its region, which is centred on the screen


# ---- tiles ----
def pack_tile(px):
    """px: 8 rows of 8 colour indexes (0-15) -> 32 bytes in fix ROM order."""
    out = bytearray(32)
    for line in range(8):
        for pair in range(4):
            left, right = px[line][2 * pair], px[line][2 * pair + 1]
            half = 1 if pair < 2 else 0        # pairs 0,1 (columns 0-3) are the left half
            col = pair & 1
            out[half * 16 + col * 8 + line] = (right << 4) | left
    return bytes(out)


def font_tile(ch, colour=1):
    return [[colour if c == "X" else 0 for c in row] for row in FONT[ch]]


def cut(grid, cols, rows):
    """A pixel grid (list of rows) -> list over map cells (row-major) of 8x8 pixel blocks."""
    return [[[grid[ty * 8 + y][tx * 8 + x] for x in range(8)] for y in range(8)] for ty in range(rows) for tx in range(cols)]


# ---- the animation ----
def clamp01(v):
    return max(0.0, min(1.0, v))


def mark_grid(t):
    """64x64 grid at time t (seconds): colour 2 where a bar is. Bars grow left to right, staggered, one pixel per step."""
    g = [[0] * 64 for _ in range(64)]
    for i, (x, y, w, h) in enumerate(RECTS):
        gw = brand.bar_width(i, w, t)
        for yy in range(y, y + h):
            for xx in range(x, x + gw):
                g[yy][xx] = 2
    return g


def word_step(t):
    """-1 before the wordmark, then 0..3."""
    if t < B4_WORD_T:
        return -1
    return min(3, int((t - B4_WORD_T) / B4_WORD_STEP))


word_step_frame = brand.word_step_frame


def word_grid(k):
    """The 160x32 wordmark region with the word at step k: each step moves it up one font pixel, so step 0 sits 3 pixels lower
    than step 1 and so on; at k=3 it is at rest. Colour 3."""
    g = [[0] * (WORD_COLS * 8) for _ in range(WORD_ROWS * 8)]
    top = WORD_DY + (3 - k) * WORD_SCALE
    for ch, x0, x1 in word_layout():
        rows = glyph(ch)
        a, _ = ink_cols(rows)
        for y in range(CAP):
            for x in range(x1 - x0 + 1):
                if rows[y][a + x] != "X":
                    continue
                for sy in range(WORD_SCALE):
                    for sx in range(WORD_SCALE):
                        g[top + y * WORD_SCALE + sy][WORD_DX + (x0 + x) * WORD_SCALE + sx] = 3
    return g


def hex2rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def ng_colour(rgb):
    """24-bit colour -> Neo Geo palette word (dark bit clear: R/G/B lsb in bits 14-12, the high four bits in 11-8, 7-4, 3-0)."""
    r, g, b = (round(c * 31 / 255) for c in rgb)
    return ((r & 1) << 14) | ((g & 1) << 13) | ((b & 1) << 12) | ((r >> 1) << 8) | ((g >> 1) << 4) | (b >> 1)


def mix(a, b, f):
    return tuple(round(x + (y - x) * f) for x, y in zip(a, b))


class Pool:
    """Tiles numbered from FIRST_ART, deduplicated; an all-blank block is BLANK."""
    def __init__(self):
        self.tiles, self.index = [], {}

    def number(self, block):
        key = tuple(tuple(r) for r in block)
        if not any(any(r) for r in key):
            return BLANK
        if key not in self.index:
            self.index[key] = FIRST_ART + len(self.tiles)
            self.tiles.append(key)
        return self.index[key]


def build_animation():
    """Returns (pool, records, word maps): one record per frame 0..LAST_CHANGE, (word step -1..3, mark map 8x8 column-major, as
    tile numbers). The finished picture is then held HOLD frames by the BIOS, which needs no record for them."""
    pool = Pool()
    recs = []
    for f in range(FRAMES):
        mark = cut(mark_grid(f / FPS), 8, 8)
        nums = [pool.number(b) for b in mark]               # row-major 8x8
        colmajor = [nums[r * 8 + c] for c in range(8) for r in range(8)]
        recs.append((word_step_frame(f), colmajor))
    word_maps = []
    for k in range(4):
        nums = [pool.number(b) for b in cut(word_grid(k), WORD_COLS, WORD_ROWS)]
        word_maps.append([nums[r * WORD_COLS + c] for c in range(WORD_COLS) for r in range(WORD_ROWS)])   # column-major
    return pool, recs, word_maps


def build_sfix():
    rom = bytearray(TILES * 32)
    for code in range(0x20, 0x7F):
        ch = chr(code)
        if ch in FONT:
            rom[code * 32:(code + 1) * 32] = pack_tile(font_tile(ch))
    pool, _, _ = build_animation()
    if FIRST_ART + len(pool.tiles) > TILES:
        raise ValueError("more art tiles than the ROM holds")
    for n, key in enumerate(pool.tiles):
        at = (FIRST_ART + n) * 32
        rom[at:at + 32] = pack_tile([list(r) for r in key])
    return bytes(rom)


def words(label, vals, per_line=8):
    lines = [label + ":"]
    for i in range(0, len(vals), per_line):
        lines.append("\t.word\t" + ", ".join("0x%04X" % v for v in vals[i:i + per_line]))
    return lines


def build_inc():
    """The BIOS data include. A frame record is: byte offset of the wordmark map to draw (-1 for none), the wordmark colour, then
    the 64 mark cells."""
    _, recs, word_maps = build_animation()
    ground, mark, word = hex2rgb(P_GROUND), hex2rgb(P_MARK), hex2rgb(P_WORD)
    out = ["/* SPDX-License-Identifier: MPL-2.0",
           " * Generated by neogeo/sfix/gen_sfix.py (neogeo/build.sh writes it into its temp dir at every build); never committed.",
           " * Boot animation data: palette words, the wordmark's four tile maps and one record per frame. Maps are column-major",
           " * (the fix map order: a column of cells has consecutive addresses). */",
           "\t.equ EC_FRAMES,    %d   /* frames with a record: 0 to the word's last step */" % FRAMES,
           "\t.equ EC_HOLD,      %d   /* then the finished picture stays up this many more vertical blanks */" % HOLD,
           "\t.equ EC_REC_SIZE,  %d" % (4 + 128),
           "\t.equ EC_MARK_ADDR, 0x%04X   /* fix map address of the mark's first cell */" % (0x7000 + MARK_COL * 32 + MARK_ROW),
           "\t.equ EC_WORD_ADDR, 0x%04X   /* fix map address of the wordmark region's first cell */" % (0x7000 + WORD_COL * 32 + WORD_ROW),
           "\t.equ EC_WORD_MAP_SIZE, %d   /* bytes per wordmark map (%d columns of %d cells) */" % (WORD_COLS * WORD_ROWS * 2, WORD_COLS, WORD_ROWS),
           "\t.equ EC_WORD_COLS, %d" % WORD_COLS, "\t.equ EC_WORD_ROWS, %d" % WORD_ROWS,
           "\t.equ EC_GROUND,    0x%04X" % ng_colour(ground),
           "\t.equ EC_TEXT,      0x%04X" % ng_colour(hex2rgb(TEXT_COLOUR)),
           "\t.equ EC_MARK,      0x%04X" % ng_colour(mark), ""]
    out += words("eyec_word_maps", [v for m in word_maps for v in m], 10)
    out.append("eyec_frames:")
    prev = -1
    for k, mp in recs:
        wc = ng_colour(mix(ground, word, (k + 1) / 4)) if k >= 0 else 0
        ctl = k * WORD_COLS * WORD_ROWS * 2 if k != prev else -1        # redraw the wordmark only when its step changes
        prev = k
        out.append("\t.word\t%d, 0x%04X" % (ctl, wc))
        out += ["\t.word\t" + ", ".join("0x%04X" % v for v in mp[i:i + 8]) for i in range(0, 64, 8)]
    return "\n".join(out) + "\n"


def main(argv):
    if len(argv) != 3 or argv[1] not in ("sfix", "inc"):
        print(__doc__, file=sys.stderr)
        return 2
    with open(argv[2], "wb" if argv[1] == "sfix" else "w") as f:
        f.write(build_sfix() if argv[1] == "sfix" else build_inc())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
