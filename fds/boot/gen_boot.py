#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
"""Generates boot_data.inc for the open Famicom Disk System BIOS: the tables of the boot animation, the wordmark and prompt tiles and the palette.

  gen_boot.py OUT.inc    (fds/build.sh writes it into the build's temp dir at every build; it is never committed)

Everything is read from the brand source at build time, never copied by hand (CONTRIBUTING.md, "Boot visuals come from branding/ at build time"): the pixel font's
glyph bitmaps, the wordmark and its kerning, the L2 bars and the Grow timing from branding/options/src/brand_core.py (standard library only); palette P2 from
branding/options/src/make_options.py (read by regex, so its imaging imports are not needed).

Screen model (the console's PPU, 8x8 tiles of 2 bits a pixel, background only):
  * the mark is the brand's 64-unit grid at 1 unit = 1 pixel: eight tile rows of eight tile columns. The bars are plane-0 tiles built by the BIOS from a row
    profile (which pixel rows of the tile a bar covers) and a column mask (which pixels), so a bar grows pixel by pixel; the tile ids are profile * 16 + mask index;
  * the word is the brand's proportional wordmark, 1 font pixel = 1 pixel, sliced into 8-pixel tile columns; its colour steps up through palette 1 in four beats;
  * the prompts are lines of 16 tiles of the same font (glyphs of the characters the messages use).
"""
import math
import os
import re
import sys
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SRC = os.path.join(ROOT, "branding", "options", "src")
sys.path.insert(0, SRC)
import brand_core as brand  # noqa: E402

# ---- timing: the brand's Grow boot at 60 frames a second, played whole, then a 25-frame hold (CONTRIBUTING.md, "Boot length") ----
FPS = 60
HOLD = 25


def brand_constant(name):
    return Fraction(str(getattr(brand, name)))


def beat_frame(seconds):
    """The first frame at or after a beat (seconds): a beat between two frames lands on the next one."""
    return math.ceil(Fraction(seconds) * FPS)


STAGGER, GROW = brand_constant("BAR_STAGGER"), brand_constant("BAR_GROW")
WORD_T, WORD_STEP = brand_constant("WORD_T"), brand_constant("WORD_STEP")
WORD_FRAMES = [beat_frame(WORD_T + k * WORD_STEP) for k in range(4)]     # first frame of each of the word's four colour steps
LAST_CHANGE = WORD_FRAMES[-1]
BOOT_FRAMES = LAST_CHANGE + 1 + HOLD                                      # 85
GROW_END = beat_frame((len(brand.RECTS) - 1) * STAGGER + GROW)            # the first frame every bar is full
BAR_FRAMES = GROW_END + 1                                                 # frames 0 .. GROW_END of the width tables

# ---- screen layout (nametable 0, 32 x 30 tiles) ----
MARK_ROW, MARK_COL = 5, 12     # the mark's top-left tile (8 x 8 tiles)
WORD_ROW = 16
MSG_ROW, MSG_COL, MSG_LEN = 15, 8, 16
TILE_WORD = 80                 # first tile id of the wordmark
TILE_GLYPH = 128               # first tile id of the prompt glyphs

# The messages (in-BIOS text: plain sentence-case American English, no maker or product); each is one line of MSG_LEN tiles. Two prompts exist:
# the insert-disk screen and the one error screen, whose last two characters are the error number in hexadecimal, put there by the BIOS (the record holds 00).
MESSAGES = ["Insert a disk", "Disk error 00"]
HEX = "0123456789ABCDEF"

# ---- palette P2 and the console's palette ----
NES_RGB = [
    (84, 84, 84), (0, 30, 116), (8, 16, 144), (48, 0, 136), (68, 0, 100), (92, 0, 48), (84, 4, 0), (60, 24, 0), (32, 42, 0), (8, 58, 0), (0, 64, 0), (0, 60, 0), (0, 50, 60), (0, 0, 0), (0, 0, 0), (0, 0, 0),
    (152, 150, 152), (8, 76, 196), (48, 50, 236), (92, 30, 228), (136, 20, 176), (160, 20, 100), (152, 34, 32), (120, 60, 0), (84, 90, 0), (40, 114, 0), (8, 124, 0), (0, 118, 40), (0, 102, 120), (0, 0, 0), (0, 0, 0), (0, 0, 0),
    (236, 238, 236), (76, 154, 236), (120, 124, 236), (176, 98, 236), (228, 84, 236), (236, 88, 180), (236, 106, 100), (212, 136, 32), (160, 170, 0), (116, 196, 0), (76, 208, 32), (56, 204, 108), (56, 180, 204), (60, 60, 60), (0, 0, 0), (0, 0, 0),
    (236, 238, 236), (168, 204, 236), (188, 188, 236), (212, 178, 236), (236, 174, 236), (236, 174, 212), (236, 180, 176), (228, 196, 144), (204, 210, 120), (180, 222, 120), (168, 226, 144), (152, 226, 180), (160, 214, 228), (160, 162, 160), (0, 0, 0), (0, 0, 0),
]
assert len(NES_RGB) == 64


def hex2rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def p2():
    """(mark, accent, ground, word) of palette P2, read from make_options.py's PALETTES table."""
    text = open(os.path.join(SRC, "make_options.py"), encoding="utf-8").read()
    m = re.search(r'"P2":\s*\("[^"]*",\s*"(#[0-9A-Fa-f]{6})",\s*"(#[0-9A-Fa-f]{6})",\s*"(#[0-9A-Fa-f]{6})",\s*"(#[0-9A-Fa-f]{6})"\)', text)
    if not m:
        raise SystemExit("gen_boot: palette P2 not found in branding/options/src/make_options.py")
    return tuple(hex2rgb(g) for g in m.groups())


def nearest(rgb):
    """The console colour (0-63) nearest to rgb by squared distance in RGB; the repeated blacks resolve to $0F."""
    best = None
    for i, c in enumerate(NES_RGB):
        if c == (0, 0, 0) and i != 0x0F:
            continue
        d = sum((a - b) ** 2 for a, b in zip(c, rgb))
        if best is None or d < best[0]:
            best = (d, i)
    return best[1]


def palette():
    """(ground, mark, accent, word, ramp): console colours; ramp is the word's four steps from the ground towards the word colour."""
    mark, accent, ground, word = p2()
    ramp = []
    for k in range(4):
        f = (k + 1) / 4
        ramp.append(nearest(tuple(g + (w - g) * f for g, w in zip(ground, word))))
    return nearest(ground), nearest(mark), nearest(accent), nearest(word), ramp


# ---- the mark ----
def tile_rows():
    """Per tile row 0-7 of the 64-unit mark: the bars that touch it and the pixel rows (bit 7 = the tile's top row) the union covers."""
    rows = []
    for r in range(8):
        bars, covered = [], 0
        for i, (x, y, w, h) in enumerate(brand.RECTS):
            lo, hi = max(y, 8 * r), min(y + h, 8 * r + 8)
            if hi > lo:
                bars.append(i)
                for p in range(lo - 8 * r, hi - 8 * r):
                    covered |= 0x80 >> p
        rows.append((tuple(bars), covered))
    return rows


def lines_and_profiles():
    """(row_line, row_prof, bar_line, prof_masks): the bars sharing tile rows form a line; each row's pixel-row coverage is a profile."""
    rows = tile_rows()
    line_of = {}
    prof_masks = []
    row_line, row_prof = [], []
    for bars, covered in rows:
        assert bars, "every tile row of the mark carries a bar"
        line_of.setdefault(bars, len(line_of))
        row_line.append(line_of[bars])
        if covered not in prof_masks:
            prof_masks.append(covered)
        row_prof.append(prof_masks.index(covered))
    bar_line = [None] * len(brand.RECTS)
    for bars, line in line_of.items():
        for b in bars:
            assert bar_line[b] in (None, line), "a bar sits in one line"
            bar_line[b] = line
    return row_line, row_prof, bar_line, prof_masks


def lfill(n):
    """The top n bits of a byte: the pixels 0 to n-1 of a tile row."""
    return (0xFF << (8 - n)) & 0xFF


def bar_width(i, f):
    x, y, w, h = brand.RECTS[i]
    return brand.bar_width(i, w, Fraction(f, FPS))


def cell_mask(i, k, width):
    """The mask of tile column k of bar i at a given width, as the BIOS computes it: LFILL[hi] and not LFILL[lo]."""
    x0 = brand.RECTS[i][0]
    lo = min(8, max(0, x0 - 8 * k))
    hi = min(8, max(0, x0 + width - 8 * k))
    return lfill(hi) & ~lfill(lo) & 0xFF


def masks():
    """Every distinct column mask the animation produces, 0 first (so a blank cell is index 0); at most 16."""
    seen = {0}
    for i in range(len(brand.RECTS)):
        for f in range(BAR_FRAMES):
            for k in range(8):
                seen.add(cell_mask(i, k, bar_width(i, f)))
    out = [0] + sorted(seen - {0}, reverse=True)
    assert len(out) <= 16, "more than 16 distinct bar masks: %d" % len(out)
    return out


def width_table(i):
    t = [bar_width(i, f) for f in range(BAR_FRAMES)]
    assert t[-1] == brand.RECTS[i][2], "bar %d is full on the last table frame" % i
    return t


# ---- the wordmark ----
def word_tiles():
    """8 bytes a tile: the wordmark's 7 rows sliced into 8-pixel columns (bit 7 the leftmost pixel), row 7 blank."""
    rows = brand.word_rows()
    width = len(rows[0])
    n = -(-width // 8)
    out = []
    for t in range(n):
        for r in range(8):
            if r >= len(rows):
                out.append(0)
                continue
            seg = rows[r][8 * t:8 * t + 8].ljust(8, ".")
            out.append(int("".join("1" if c == "X" else "0" for c in seg), 2))
    return n, width, bytes(out)


def glyph_rows(ch):
    return bytes(int("".join("1" if c == "X" else "0" for c in row), 2) for row in brand.FONT[ch])


def glyph_set():
    """(chars, tiles): the distinct non-space characters of the messages in order of first use, then the sixteen hexadecimal digits in order (so their tiles are
    contiguous: the digits of an error number are TILE_HEX + the nibble), and their glyph bytes."""
    chars = []
    for m in MESSAGES:
        for ch in m:
            if ch != " " and ch not in chars and ch not in HEX:
                chars.append(ch)
    chars += list(HEX)
    return chars, b"".join(glyph_rows(c) for c in chars)


def err_offset():
    """The offset in the error message's record of its first digit: the message is centred, its last two characters are the digits."""
    m = MESSAGES[1]
    return (MSG_LEN - len(m)) // 2 + len(m) - 2


def message_records():
    """One MSG_LEN-byte record of tile ids per message, centred, 0 (the blank tile) for space and padding."""
    chars, _ = glyph_set()
    recs = []
    for m in MESSAGES:
        assert len(m) <= MSG_LEN
        pad = (MSG_LEN - len(m)) // 2
        ids = [0] * pad + [0 if ch == " " else TILE_GLYPH + chars.index(ch) for ch in m]
        recs.append(ids + [0] * (MSG_LEN - len(ids)))
    return recs


# ---- the include file ----
def byte_lines(label, values, per=16):
    out = [label + ":"]
    for i in range(0, len(values), per):
        out.append("        .byte " + ", ".join("$%02X" % v for v in values[i:i + per]))
    return out


def render():
    ground, mark, accent, word, ramp = palette()
    row_line, row_prof, bar_line, prof_masks = lines_and_profiles()
    mk = masks()
    nw, word_px, wt = word_tiles()
    word_col = (32 - nw) // 2
    chars, gl = glyph_set()
    attr_row = WORD_ROW // 4
    attr = []                                    # attribute bytes that put the word's tile row on palette 1 (rows WORD_ROW and WORD_ROW + 1 of a 4-row band)
    for c in range(word_col, word_col + nw):
        a = attr_row * 8 + c // 4
        quad = (c % 4) // 2                      # 0 left, 1 right quadrant of the 4 x 4 tile block
        val = 0x01 << (2 * quad)                 # top quadrants only (WORD_ROW is the first row of its band)
        attr.append((a, val))
    merged = {}
    for a, v in attr:
        merged[a] = merged.get(a, 0) | v
    # message rows attribute (palette 1, as the word): row MSG_ROW is the last row of band 3 and spans two bands: the line sits in band 3's bottom quadrants
    msg_attr = {}
    mcols = range(MSG_COL, MSG_COL + MSG_LEN)
    for c in mcols:
        a = (MSG_ROW // 4) * 8 + c // 4
        quad = (c % 4) // 2
        shift = 4 + 2 * quad                     # MSG_ROW % 4 == 3: the bottom quadrants (bits 4-7)
        msg_attr[a] = msg_attr.get(a, 0) | (0x01 << shift)
    assert MSG_ROW % 4 == 3
    lines = [
        "; SPDX-License-Identifier: MPL-2.0",
        "; Generated by fds/boot/gen_boot.py from branding/ at every build: do not edit, never commit.",
        "BOOT_FRAMES   = %d" % BOOT_FRAMES,
        "BAR_FRAMES    = %d" % BAR_FRAMES,
        "NBARS         = %d" % len(brand.RECTS),
        "NMASKS        = %d" % len(mk),
        "NPROF         = %d" % len(prof_masks),
        "MARK_ROW      = %d" % MARK_ROW,
        "MARK_COL      = %d" % MARK_COL,
        "WORD_ROW      = %d" % WORD_ROW,
        "WORD_COL      = %d" % word_col,
        "WORD_NTILES   = %d" % nw,
        "TILE_WORD     = %d" % TILE_WORD,
        "TILE_GLYPH    = %d" % TILE_GLYPH,
        "NGLYPHS       = %d" % len(chars),
        "TILE_HEX      = %d" % (TILE_GLYPH + chars.index("0")),
        "ERR_OFF       = %d" % err_offset(),
        "MSG_ROW       = %d" % MSG_ROW,
        "MSG_COL       = %d" % MSG_COL,
        "MSG_LEN       = %d" % MSG_LEN,
        "PAL_GROUND    = $%02X" % ground,
        "PAL_MARK      = $%02X" % mark,
        "PAL_ACCENT    = $%02X" % accent,
        "PAL_WORD      = $%02X" % word,
        "NATTR         = %d" % len(merged),
        "NMSGATTR      = %d" % len(msg_attr),
    ]
    lines += byte_lines("BarX0", [r[0] for r in brand.RECTS])
    lines += byte_lines("BarLine", bar_line)
    lines += byte_lines("RowLine", row_line)
    lines += byte_lines("RowProf", row_prof)
    lines += byte_lines("ProfMask", prof_masks)
    lines += byte_lines("MaskTab", mk)
    lines += byte_lines("Lfill", [lfill(n) for n in range(9)])
    for i in range(len(brand.RECTS)):
        lines += byte_lines("BarW%d" % i, width_table(i))
    lines += byte_lines("WordFrames", WORD_FRAMES)
    lines += byte_lines("WordRamp", ramp)
    lines += byte_lines("WordTiles", list(wt))
    lines += byte_lines("GlyphTiles", list(gl))
    lines += byte_lines("AttrTab", [x for a, v in sorted(merged.items()) for x in (0xC0 + a, v)])     # low byte of the PPU address $23C0 + a
    lines += byte_lines("MsgAttrTab", [x for a, v in sorted(msg_attr.items()) for x in (a, v)])
    flat = [t for rec in message_records() for t in rec]
    lines += byte_lines("MsgTab", flat, per=MSG_LEN)
    return "\n".join(lines) + "\n"


def main(argv):
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    with open(argv[1], "w", encoding="utf-8") as f:
        f.write(render())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
