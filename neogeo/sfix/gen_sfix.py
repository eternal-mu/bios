#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
"""Open Neo Geo fix ROM (sfix) and the boot animation's frame data, both generated here from original art.

  gen_sfix.py sfix OUT.bin    the 128 KiB system fix ROM: an original 8x8 font plus the tiles of the startup's picture
  gen_sfix.py inc OUT.inc     eyecatch_data.inc (generated into the build's temp dir, never committed): the palette and, per frame, the fix map cells that change

Nothing here is read from, or compared with, any vendor ROM. The art is the project's own: the brand's OFL pixel font (Press Start 2P, branding/fonts/, glyphs read at build time)
for text, and the modern startup (branding/options/src/modern_boot.py) at 320 x 224 in one 16 colour palette, played at its full
brand length (the bars and timings are imported from branding/options/src/brand_core.py, never retyped here). Standard library only.

Fix tile format (public Neo Geo development wiki, "Fix graphics format"): 8x8 pixels, 4 bits per pixel, 32 bytes. Byte offset in
the tile = H*16 + C*8 + line, with H=1 the left half and C the column pair within the half; a byte holds two pixels, the left
one in bits 0-3 and the right one in bits 4-7.
"""
import os
import re
import sys
from fractions import Fraction

# ---- the brand facts: one copy, imported at build time (a change under branding/ reaches the images on the next build) ----
# branding/options/src/brand_core.py is standard library only: the pixel font's glyph bitmaps, the wordmark kerning, the L2 bars and the Grow timing.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "branding", "options", "src"))
import brand_core as brand  # noqa: E402
import modern_boot as mb  # noqa: E402

LOOK = mb.Look(320, 224)

# ---- layout of the 4096-tile ROM ----
TILES = 4096
BLANK = 0xFF           # the cleared fix cell (FIX_CLEAR writes it); an all-zero tile
FIRST_ART = 0x100      # mark and wordmark tiles are numbered from here

# ---- screen (fix map cells are 8x8; the visible area is 40 columns by map rows 2..29) ----
SCREEN_W, SCREEN_H = 320, 224
TOP_ROW = 2                         # the fix map row of the first visible line

# ---- colours: palette P2 "Phosphor", for the BIOS's text screens. The startup's own 16 are modern_boot's ----
P_MARK, P_ACCENT, P_GROUND, P_WORD = "#23913F", "#7CFC9A", "#07110A", "#F1F7F0"
TEXT_COLOUR = P_WORD

# ---- timing: B4 "Grow" at 60 fps, at its full brand length (the repo rule in CONTRIBUTING.md, a BIOS that owns the boot screen plays it whole) ----
# Exact fractions, so a beat on a frame edge is exact.
def brand_constant(name):
    return Fraction(str(getattr(brand, name)))


FPS = 60                            # the brand animation's frame rate; the Neo Geo runs at about 59.18 Hz, so a frame is 16.9 ms there
BEAT_BAR_STAGGER, BEAT_BAR_GROW = brand_constant("BAR_STAGGER"), brand_constant("BAR_GROW")   # seconds: bar i starts at i*STAGGER, takes GROW
BEAT_WORD_T, BEAT_WORD_STEP = brand_constant("WORD_T"), brand_constant("WORD_STEP")           # the word starts once the bars settle, then 4 steps
HOLD = 30                           # frames the finished picture stays up: 0.5 s


beat_frame = brand.beat_frame   # one copy, in branding/options/src/brand_core.py


LAST_CHANGE = beat_frame(BEAT_WORD_T + 3 * BEAT_WORD_STEP)   # the frame of the word's last step: 59
FRAMES = LAST_CHANGE + 1                                     # frames with a record of their own, 0..LAST_CHANGE
BOOT_FRAMES = FRAMES + HOLD                                  # vertical blanks the start screen stays up: 90, 1.5 s

# ---- the font: one, the brand's (the vendored OFL pixel font, read at build time): the text tiles ----
FONT = brand.FONT   # {char: 8 rows of 8 'X'/'.'}, the 8x8 fix tile at 1:1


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


# ---- the animation ----
def hex2rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def ng_colour(rgb):
    """24-bit colour -> Neo Geo palette word (dark bit clear: R/G/B lsb in bits 14-12, the high four bits in 11-8, 7-4, 3-0)."""
    r, g, b = (round(c * 31 / 255) for c in rgb)
    return ((r & 1) << 14) | ((g & 1) << 13) | ((b & 1) << 12) | ((r >> 1) << 8) | ((g >> 1) << 4) | (b >> 1)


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
    """Returns (pool, records): one record per frame 0..LAST_CHANGE, the (fix map address, tile) of each cell that frame changes, from a
    cleared map. The finished picture is then held HOLD frames by the BIOS, which needs no record for them."""
    pool, paint = Pool(), mb.Sixteen(LOOK)
    marks, word = mb.regions(LOOK)
    none = (0,) * len(brand.RECTS)
    screen = paint(none, -1, (0, 0, SCREEN_W, SCREEN_H))
    shown: dict = {}
    records, boxes, step_shown = [], [(0, 0, SCREEN_W, SCREEN_H)], -1
    for widths, step in mb.states(FPS):
        for box in marks:
            screen.update(paint(widths, -1, box))
            boxes.append(box)
        if step != step_shown:
            step_shown = step
            screen.update(paint(none, step, word))
            boxes.append(word)
        record = []
        for cx, cy in sorted({(cx, cy) for x0, y0, x1, y1 in boxes for cx in range(x0 // 8, (x1 + 7) // 8) for cy in range(y0 // 8, (y1 + 7) // 8)}):
            tile = pool.number([[screen[cx * 8 + x, cy * 8 + y] for x in range(8)] for y in range(8)])
            if tile != shown.get((cx, cy), BLANK):
                shown[cx, cy] = tile
                record.append((0x7000 + cx * 32 + TOP_ROW + cy, tile))     # palette 0 in the word's top bits
        records.append(record)
        boxes = []
    return pool, records


def build_sfix():
    rom = bytearray(TILES * 32)
    for code in range(0x20, 0x7F):
        ch = chr(code)
        if ch in FONT:
            rom[code * 32:(code + 1) * 32] = pack_tile(font_tile(ch))
    pool, _ = build_animation()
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
    """The BIOS data include. A frame record is: the number of fix map cells it changes, then (map address, map word) for each."""
    _, records = build_animation()
    colours = [ng_colour(c) for c in mb.Sixteen(LOOK).table]
    out = ["/* SPDX-License-Identifier: MPL-2.0",
           " * Generated by neogeo/sfix/gen_sfix.py (neogeo/build.sh writes it into its temp dir at every build); never committed.",
           " * Boot animation data: the startup's sixteen colours (the first is the backdrop) and one record per frame. */",
           "\t.equ EC_FRAMES,    %d   /* frames with a record: 0 to the word's last step */" % FRAMES,
           "\t.equ EC_HOLD,      %d   /* then the finished picture stays up this many more vertical blanks */" % HOLD,
           "\t.equ EC_GROUND,    0x%04X   /* the text screens' colours */" % ng_colour(hex2rgb(P_GROUND)),
           "\t.equ EC_TEXT,      0x%04X" % ng_colour(hex2rgb(TEXT_COLOUR)),
           "\t.equ EC_MARK,      0x%04X" % ng_colour(hex2rgb(P_MARK)), ""]
    out += words("eyec_palette", colours, 16)
    out.append("eyec_frames:")
    for f, record in enumerate(records):
        out.append("\t.word\t%d   /* frame %d */" % (len(record), f))
        out += ["\t.word\t" + ", ".join("0x%04X, 0x%04X" % c for c in record[i:i + 5]) for i in range(0, len(record), 5)]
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
