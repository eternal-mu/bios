#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
"""Brand data for the open ColecoVision BIOS, generated at build time into the build's temp dir (never committed):

  gen_boot.py inc OUT.inc    boot_data.inc: the character block (codes 29 to 124), the wordmark tiles, the L2 mark's bars, the per-frame records and the colours

Nothing here is read from a console maker's ROM or art. The font is the brand's one OFL pixel font (Press Start 2P, branding/fonts/; the glyph
bitmaps come from branding/options/src/brand_core.py at every build), the mark is the four L2 bars on a 64 grid, the wordmark is "reliaBIOS"
with the brand's kerning, and the timings are the Grow constants (bars, then the word in four steps), played at their full length. Standard library only.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "branding", "options", "src"))
import brand_core as brand  # noqa: E402

FIRST_CODE, LAST_CODE = 29, 124          # the character block LOAD_ASCII loads: 96 patterns
MARK_CODE, WORD_CODE = 128, 192          # first pattern code of the mark (64 cells, 8 x 8) and of the wordmark (2 rows)
MARK_COL, MARK_ROW = 12, 3               # name-table cell of the mark's top-left tile (64 x 64 px centred on a 256 x 192 screen)
WORD_ROW = 13                            # first name-table row of the wordmark (two tile rows)
WORD_SCALE = 2                           # one font pixel = 2 screen pixels (the Neo Geo draws the same word at 2 on 320 x 224)
HOLD = 30                                # frames the finished picture stays up: 0.5 s (a floor; the BIOS holds up to 2 x the line frequency)
FRAMES = brand.beat_frame(brand.WORD_T + 3 * brand.WORD_STEP) + 1   # frames with a record, 0 to the word's last step

# TMS9918A colours: 1 black, 2 medium green, 3 light green, 12 dark green, 15 white. P2 "Phosphor": mark green on near-black, white word.
COL_BG, COL_MARK, COL_TEXT = 1, 12, 15
WORD_STEPS = (12, 2, 3, 15)              # the word fades up in four steps: dark green, medium green, light green, white

COPYRIGHT = ["..XXXX..", ".X....X.", "X..XX..X", "X.X....X", "X.X....X", "X..XX..X", ".X....X.", "..XXXX.."]
TM_LEFT = ["........", ".XXXXX..", "...X....", "...X....", "...X....", "........", "........", "........"]
TM_RIGHT = ["........", ".X...X..", ".XX.XX..", ".X.X.X..", ".X...X..", "........", "........", "........"]
BLANK = ["." * 8] * 8


def row_byte(row):
    return sum(1 << (7 - i) for i, c in enumerate(row) if c == "X")


def glyph(code):
    """8 rows of 8 X/. for a character code of the block: the brand font for printable ASCII, three own tiles for $1D-$1F."""
    if code == 29:
        return COPYRIGHT
    if code == 30:
        return TM_LEFT
    if code == 31:
        return TM_RIGHT
    ch = chr(code)
    return brand.FONT.get(ch, BLANK) if code != 32 else BLANK


def char_block():
    return [row_byte(r) for code in range(FIRST_CODE, LAST_CODE + 1) for r in glyph(code)]


def word_tiles():
    """The wordmark at WORD_SCALE, centred in two tile rows: returns (columns, bytes row-major by tile: row 0 tiles left to right, then row 1)."""
    rows = brand.word_rows()
    w = len(rows[0]) * WORD_SCALE
    cols = (w + 7) // 8
    grid = [[0] * (cols * 8) for _ in range(16)]
    left, top = (cols * 8 - w) // 2, (16 - brand.CAP * WORD_SCALE) // 2
    for y, r in enumerate(rows):
        for x, c in enumerate(r):
            if c == "X":
                for sy in range(WORD_SCALE):
                    for sx in range(WORD_SCALE):
                        grid[top + y * WORD_SCALE + sy][left + x * WORD_SCALE + sx] = 1
    out = []
    for tr in range(2):
        for tc in range(cols):
            for y in range(8):
                out.append(sum(1 << (7 - x) for x in range(8) if grid[tr * 8 + y][tc * 8 + x]))
    return cols, out


def bars():
    """Per bar: x0, full width, then the tile rows it touches as (tile row, row mask with bit 7 = pixel row 0 of the tile)."""
    out = []
    for x, y, w, h in brand.RECTS:
        rows = []
        for ty in range(y // 8, (y + h - 1) // 8 + 1):
            mask = sum(1 << (7 - r) for r in range(8) if y <= ty * 8 + r < y + h)
            rows.append((ty, mask))
        out.append((x, w, rows))
    return out


def frame_records():
    """One record per frame 0..FRAMES-1: the four bar widths in pixels and the word step shown (0 none, 1-4 the four steps)."""
    recs = []
    for f in range(FRAMES):
        t = f / brand.FPS
        recs.append([brand.bar_width(i, w, t) for i, (_, _, w, _) in enumerate(brand.RECTS)] + [brand.word_step_frame(f) + 1])
    return recs


def byte_lines(vals, per_line=8):
    return ["\t.byte\t" + ", ".join("0x%02X" % v for v in vals[i:i + per_line]) for i in range(0, len(vals), per_line)]


def build_inc():
    cols, wtiles = word_tiles()
    groups = (2 * cols + 7) // 8        # colour-table groups the wordmark tiles span
    assert WORD_CODE + 2 * cols <= 256
    colour = [(COL_TEXT << 4) | COL_BG] * 32
    for g in range(MARK_CODE // 8, WORD_CODE // 8):
        colour[g] = (COL_MARK << 4) | COL_BG
    for g in range(WORD_CODE // 8, WORD_CODE // 8 + groups):
        colour[g] = (COL_BG << 4) | COL_BG                # the word starts hidden
    out = ["/* SPDX-License-Identifier: MPL-2.0",
           " * Generated by coleco/gen_boot.py (coleco/build.sh writes it into its temp dir at every build); never committed.",
           " * Brand data for the boot screen: the character block, the wordmark tiles, the L2 bars, the Grow frame records, the colours. */",
           "\t.equ BR_FIRST_CODE, %d" % FIRST_CODE, "\t.equ BR_GLYPHS, %d" % (LAST_CODE - FIRST_CODE + 1),
           "\t.equ BR_MARK_CODE, %d" % MARK_CODE, "\t.equ BR_WORD_CODE, %d" % WORD_CODE,
           "\t.equ BR_MARK_AT, 0x%04X   /* name-table offset of the mark's first cell */" % (0x1800 + MARK_ROW * 32 + MARK_COL),
           "\t.equ BR_WORD_COLS, %d" % cols, "\t.equ BR_WORD_GROUPS, %d" % groups,
           "\t.equ BR_WORD_AT, 0x%04X   /* name-table offset of the wordmark's first cell */" % (0x1800 + WORD_ROW * 32 + (32 - cols) // 2),
           "\t.equ BR_FRAMES, %d   /* frames with a record: the bars, then the word's four steps */" % FRAMES,
           "\t.equ BR_HOLD, %d   /* then the finished picture stays up this many more frames (a floor) */" % HOLD,
           "\t.equ BR_REC_SIZE, 5", "",
           "br_chars:\t/* codes %d to %d, 8 bytes each, in code order */" % (FIRST_CODE, LAST_CODE)] + byte_lines(char_block())
    out += ["br_word_tiles:\t/* %d x 2 tiles, row-major */" % cols] + byte_lines(wtiles)
    out += ["br_colours:\t/* the colour table, 32 groups of 8 codes */"] + byte_lines(colour)
    out += ["br_word_colours:"] + byte_lines([(c << 4) | COL_BG for c in WORD_STEPS])
    out += ["br_bars:\t/* x of the bar's left edge, count of tile rows, then (tile row, row mask) each; four bars */"]
    for x, _, rows in bars():
        out += byte_lines([x, len(rows)] + [v for r in rows for v in r])
    out += ["br_frames:\t/* four bar widths in pixels, then the word step (0 none, 1 to 4) */"]
    for rec in frame_records():
        out += byte_lines(rec, 5)
    return "\n".join(out) + "\n"


def main(argv):
    if len(argv) != 3 or argv[1] != "inc":
        print(__doc__, file=sys.stderr)
        return 2
    with open(argv[2], "w") as f:
        f.write(build_inc())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
