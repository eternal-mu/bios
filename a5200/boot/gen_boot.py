#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
"""Generates boot_data.inc for the open Atari 5200 BIOS: the 1 KiB character set and the boot animation's tables.

  gen_boot.py OUT.inc    (build.sh writes it into the build's temp dir at every build; it is never committed)

Everything is generated from the brand source at build time, never copied by hand (CONTRIBUTING.md, "Boot visuals come from branding/ at build time"):
the pixel font's glyph bitmaps, the wordmark and its kerning, the L2 bars and the Grow timing come from branding/options/src/brand_core.py
(standard library only); palette P2 from branding/options/src/make_options.py (read by regex, so its imaging imports are not needed).
The art that is not the font (the block graphics at $40-$5F, the bar fills) is the project's own simple geometry.

Screen model (ANTIC, all of it from the character set at $F800 or from RAM bitmaps built by the BIOS):
  * the mark: three text rows of 8 scanlines per bar (ANTIC mode 2), one unit of the brand's 64 grid = 2 hires pixels; the bar rows are
    cells holding the left-fill glyphs $41-$48 (1 to 8 pixels), so a bar grows pixel by pixel, not cell by cell. Bars are snapped to the cell grid
    (start rounded up, end rounded down), which keeps the bars' rows and the mark's 16 x 16 cell footprint;
  * the word: the brand's proportional wordmark (kerning from brand_core.word_layout) as a 2-bit bitmap (ANTIC mode D), pixel value 1 = COLPF0;
  * the cart's title and year: ANTIC mode 7 text, from the character set.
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

# ---- timing: the brand's Grow boot at 60 frames a second, played whole, then a 0.5 s hold (CONTRIBUTING.md, "Boot length") ----
FPS = 60
HOLD = 30
HANDOFF_SETTLE = 2   # frames the BIOS waits after it zeroes the colour shadows, so the next vertical blank writes them to the chips


def brand_constant(name):
    return Fraction(str(getattr(brand, name)))


def beat_frame(seconds):
    """The first frame at or after a beat (seconds, a Fraction or a string): a beat between two frames lands on the next one."""
    return math.ceil(Fraction(seconds) * FPS)


STAGGER, GROW = brand_constant("BAR_STAGGER"), brand_constant("BAR_GROW")
WORD_T, WORD_STEP = brand_constant("WORD_T"), brand_constant("WORD_STEP")
BAR_START = [beat_frame(i * STAGGER) for i in range(len(brand.RECTS))]     # frame each bar starts to grow
GROW_FRAMES = beat_frame(GROW)                                              # frames a bar takes (the table has GROW_FRAMES + 1 entries)
WORD_STEP_FRAMES = [beat_frame(WORD_T + k * WORD_STEP) for k in range(4)]   # frames the word steps up
LAST_CHANGE = WORD_STEP_FRAMES[-1]
BOOT_FRAMES = LAST_CHANGE + 1 + HOLD                                        # 90: the frame the BIOS ends the title (hand-off follows HANDOFF_SETTLE frames later)

# ---- screen layout (RAM the BIOS builds; all of it inside $3000-$3CFF) ----
UNIT_PX = 2                  # hires pixels per unit of the brand's 64-unit grid
CELL = 8
SCREEN_COLS = 40
MARK_COL = (SCREEN_COLS - 64 * UNIT_PX // CELL) // 2     # first text column of the mark: 12
RB = [0x3000, 0x3028, 0x3050]   # the three bar row buffers, 40 bytes each (text rows are shared by the bars on the same rows)
TBUF, YBUF = 0x3C80, 0x3C94     # the cart's title (20 bytes) and the year line (20 bytes, the digits in the last 4): the only cart-dependent title RAM
WBUF, WSTRIDE = 0x3078, 40      # word bitmap rows, 40 bytes read per row (a window), one after the other: one load-memory-scan entry then plain ones
DLIST = 0x2000
DLI_ROW = 1                     # the bar row (counting from 0) whose last scanline raises the DLI: the default DLI (OSDLI) then runs once a frame after hand-off while this list is still ANTIC's
CLEARED = (0x3000, 0x3100, 0x3C00)   # the pages the reset clears: the bars and the word (right after them), the cart's title


def hex2rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def p2():
    """(mark, accent, ground, word) of palette P2, read from make_options.py's PALETTES table."""
    text = open(os.path.join(SRC, "make_options.py"), encoding="utf-8").read()
    m = re.search(r'"P2":\s*\("[^"]*",\s*"(#[0-9A-Fa-f]{6})",\s*"(#[0-9A-Fa-f]{6})",\s*"(#[0-9A-Fa-f]{6})",\s*"(#[0-9A-Fa-f]{6})"\)', text)
    if not m:
        raise SystemExit("gen_boot: palette P2 not found in branding/options/src/make_options.py")
    return tuple(hex2rgb(g) for g in m.groups())


# ---- GTIA colours: nearest to a palette entry. NTSC model: luminance 0-15, hue 0 grey and hues 1-15 spaced 24 degrees round the YIQ plane ----
def gtia_rgb(hue, lum):
    y = 0.05 + 0.95 * lum / 15
    if hue == 0:
        i = q = 0.0
    else:
        a = math.radians(-20 + 24 * (hue - 1))
        i, q = 0.26 * math.cos(a), 0.26 * math.sin(a)
    r, g, b = y + 0.956 * i + 0.621 * q, y - 0.272 * i - 0.647 * q, y - 1.106 * i + 1.703 * q
    return tuple(255 * min(1.0, max(0.0, c)) for c in (r, g, b))


def nearest(rgb, hue=None):
    """(hue, lum) of the GTIA colour nearest to rgb (squared distance in RGB); hue fixed when given."""
    best = None
    for h in ([hue] if hue is not None else range(16)):
        for lum in range(16):
            c = gtia_rgb(h, lum)
            d = sum((a - b) ** 2 for a, b in zip(c, rgb))
            if best is None or d < best[0]:
                best = (d, h, lum)
    return best[1], best[2]


def colour_byte(hue, lum):
    return hue << 4 | lum


def palette():
    """Colour shadow values $0C-$10 (COLOR0 the word's start colour, COLOR1 the mark's, COLOR2 the text ground, COLOR3 the accent, COLOR4 the background),
    and the word's four fade steps. ANTIC mode 2 inks take COLPF2's hue and COLPF1's luminance, so COLOR2 carries the mark's hue at the ground's luminance."""
    mark, accent, ground, word = p2()
    mh, ml = nearest(mark)
    _, gl = nearest(ground)
    ah, al = nearest(accent)
    ground_byte = colour_byte(mh, gl)
    shadows = [ground_byte, colour_byte(mh, ml), ground_byte, colour_byte(ah, al), ground_byte]
    ramp = []
    for k in range(4):
        f = (k + 1) / 4
        mixed = tuple(g + (w - g) * f for g, w in zip(ground, word))
        ramp.append(colour_byte(*nearest(mixed)))
    return shadows, ramp


# ---- the character set: 128 glyphs of 8 bytes in ANTIC internal-code order ----
def glyph_bytes(rows):
    """8 rows of 8 'X' or '.' (row 0 on top, the leftmost pixel the high bit) -> 8 bytes."""
    assert len(rows) == 8 and all(len(r) == 8 for r in rows), "a glyph is 8 x 8"
    return bytes(int("".join("1" if c == "X" else "0" for c in r), 2) for r in rows)


def graphic(i):
    """Block graphics for $40 + i (i = 0-31): the project's own geometry. 1-8 left fills of i pixels (the bars), 9-15 right fills, 16-22 top fills, 23-29 bottom fills."""
    full = ["X" * 8] * 8
    blank = "." * 8
    if i == 0:
        return ["X" * 8] + ["X......X"] * 6 + ["X" * 8]
    if 1 <= i <= 8:
        return ["X" * i + "." * (8 - i)] * 8
    if 9 <= i <= 15:
        k = i - 8
        return ["." * (8 - k) + "X" * k] * 8
    if 16 <= i <= 22:
        k = i - 15
        return full[:k] + [blank] * (8 - k)
    if 23 <= i <= 29:
        k = i - 22
        return [blank] * (8 - k) + full[:k]
    if i == 30:
        return ["X.X.X.X.", ".X.X.X.X"] * 4
    return ["XXXX....", "XXXX...."] * 2 + ["....XXXX", "....XXXX"] * 2


def glyph_for(code):
    """The 8 rows of internal code 0-127: $00-$3F ASCII $20-$5F, $40-$5F block graphics, $60-$7E ASCII $60-$7E, $7F a solid arrow."""
    if code == 1:   # a cart tests the first 16 bytes of the set for $00 and $18 only: the font's '!' squared onto the two centre columns
        return ["...XX..." if "X" in row else "........" for row in brand.FONT["!"]]
    if code < 64:
        return brand.FONT[chr(0x20 + code)]
    if code < 96:
        return graphic(code - 64)
    if code < 127:
        return brand.FONT[chr(code)]
    return ["...X....", "...XX...", "XXXXXX..", "XXXXXXX.", "XXXXXX..", "...XX...", "...X....", "........"]


def charset():
    out = b"".join(glyph_bytes(glyph_for(c)) for c in range(128))
    assert len(out) == 1024
    return out


# ---- the mark: bars snapped to the cell grid ----
def bar_cells():
    """[(row, first col, cols, buffer index)] per bar: rows are text rows of the mark (16 rows high), cols relative to the mark's left edge."""
    out, buffers = [], {}
    for x, y, w, h in brand.RECTS:
        row = math.floor((y * UNIT_PX) / CELL + 0.5)
        rows = math.floor((h * UNIT_PX) / CELL + 0.5)
        c0 = math.ceil(x * UNIT_PX / CELL)
        c1 = math.floor((x + w) * UNIT_PX / CELL)
        buf = buffers.setdefault(row, len(buffers))
        out.append((row, c0, c1 - c0, buf, rows))
    return out


def bar_table(i):
    """Width in hires pixels of bar i on each of its GROW_FRAMES + 1 frames: the brand's ease-out (1 - (1 - x)^3), the bar's own start."""
    row, c0, cols, buf, rows = bar_cells()[i]
    full = cols * CELL
    out = []
    for j in range(GROW_FRAMES + 1):
        t = Fraction(BAR_START[i] + j, FPS) - i * STAGGER
        x = float(max(Fraction(0), min(Fraction(1), t / GROW)))
        out.append(round(full * (1 - (1 - x) ** 3)))
    return out


# ---- the wordmark as an ANTIC mode D bitmap: 4 pixels a byte, value 1 for ink ----
def word_bitmap():
    rows = brand.word_rows()
    width = len(rows[0])
    nbytes = -(-width // 4)
    out = []
    for r in rows:
        r = r + "." * (nbytes * 4 - width)
        out.append(bytes(sum((1 if r[b * 4 + k] == "X" else 0) << (6 - 2 * k) for k in range(4)) for b in range(nbytes)))
    return out


# ---- the display list (ANTIC) the BIOS copies to $2000 ----
def display_list():
    """Bytes of the title's display list: the mark's bar rows with blank rows between, the word (one mode D line a row, each with its window), the title, the year, jump to start."""
    dl = []
    bars = bar_cells()
    rows_done = 2   # the first two rows of the 16-row mark are blank margin
    dl += [0x70] * 2
    seen = set()
    bar_row = 0
    for row, c0, cols, buf, rows in bars:
        if row in seen:
            continue
        seen.add(row)
        dl += [0x70] * (row - rows_done)
        for _ in range(rows):
            dli = 0x80 if bar_row == DLI_ROW else 0
            bar_row += 1
            dl += [0x42 | dli, RB[buf] & 255, RB[buf] >> 8]
        rows_done = row + rows
    dl += [0x70] * (16 - rows_done)
    dl += [0x70]   # a row of air before the word
    dl += [0x4D, WBUF & 255, WBUF >> 8] + [0x0D] * (len(brand.word_rows()) - 1)
    dl += [0x70]
    dl += [0x47, TBUF & 255, TBUF >> 8, 0x07]   # the year line follows the title in memory
    dl += [0x41, DLIST & 255, DLIST >> 8]
    return bytes(dl)


# ---- the final list the BIOS writes over the animation's at the end of the title: ANTIC runs it at hand-off ----
PIC = 0x3000                 # the title picture: 80 lines of ANTIC mode D, 40 bytes each, ends where the cart's title text (TBUF) begins
PIC_LINES = 80
assert PIC + PIC_LINES * SCREEN_COLS == TBUF and TBUF + 20 == YBUF


def final_list():
    """(head, fill, tail): the final list is 90 bytes at DLIST: 3 blank rows of 8 lines, one load-memory-scan mode D entry at the picture, one with the
    display-list-interrupt flag (the line the default DLI rides on; no vertical-scroll flag anywhere), 78 plain mode D entries, then two plain 16-line text entries (the title, the year: sequential) and the jump back with the wait for vertical blank.
    The animation's list already starts with two blank rows, so the BIOS writes bytes 2 to 7 (head) and the last 6 (tail, the same length: one
    copy loop), and fills the plain entries between."""
    assert display_list()[:2] == bytes([0x70, 0x70])
    head = bytes([0x70, 0x4D, PIC & 255, PIC >> 8, 0x8D, 0x0D])
    tail = bytes([0x0D, 0x07, 0x07, 0x41, DLIST & 255, DLIST >> 8])
    return head, 90 - 2 - len(head) - len(tail), tail


def word_dx():
    """Byte offset of the word inside its 40-byte window: centred."""
    return (SCREEN_COLS - len(word_bitmap()[0])) // 2


def table_owners():
    """Per bar, the bar whose growth table it reads. A bar of the same width as an earlier one, whose table is within one pixel of it on every
    frame (the starts differ by a fraction of a frame), reads the earlier table: 19 bytes of the monitor saved."""
    owners = []
    for i in range(len(bar_cells())):
        for j in range(i):
            if owners[j] == j and bar_cells()[j][2] == bar_cells()[i][2] and all(abs(a - b) <= 1 for a, b in zip(bar_table(i), bar_table(j))):
                owners.append(j)
                break
        else:
            owners.append(i)
    return owners


def table_len():
    """Entries each stored table needs: the index clamps to the last, so trailing repeats of the final width are dropped (the same bars, 6 bytes less)."""
    n = 1
    for i in set(table_owners()):
        t = bar_table(i)
        k = len(t)
        while k > 1 and t[k - 1] == t[k - 2]:
            k -= 1
        n = max(n, k)
    return n


def bar_params():
    """Per bar: start frame, table base, destination index in $3000, cell count. Tables are stored for the owners only, in bar order."""
    owners = table_owners()
    base = {o: k * table_len() for k, o in enumerate(sorted(set(owners)))}
    out = []
    for i, (row, c0, cols, buf, rows) in enumerate(bar_cells()):
        out.append((BAR_START[i], base[owners[i]], RB[buf] - 0x3000 + MARK_COL + c0, cols))
    return out


def bytes_lines(label, data, per=16):
    lines = [label + ":"] if label else []
    for i in range(0, len(data), per):
        lines.append("    .byte " + ", ".join("$%02X" % b for b in data[i:i + per]))
    return lines


def render():
    shadows, ramp = palette()
    params = bar_params()
    wbm = word_bitmap()
    dl = display_list()
    fhead, ffill, ftail = final_list()
    L = ["; SPDX-License-Identifier: MPL-2.0",
         "; Generated by a5200/boot/gen_boot.py at every build from branding/options/src (brand_core.py, make_options.py): never edit, never commit.",
         "BOOT_FRAMES   = %d      ; frames the title plays (the brand animation whole, then the hold)" % BOOT_FRAMES,
         "HANDOFF_SETTLE = %d" % HANDOFF_SETTLE,
         "GROW_ENTRIES  = %d" % table_len(),
         "NBARS         = %d" % len(params),
         "DL_LEN        = %d" % len(dl),
         "FL_HEAD_LEN   = %d" % len(fhead),
         "FL_FILL       = %d" % ffill,
         "FL_TAIL_LEN   = %d" % len(ftail),
         "WORD_BYTES    = %d" % len(wbm[0]),
         "WORD_ROWS     = %d" % len(wbm),
         "WORD_STRIDE   = %d" % WSTRIDE,
         "WORD_DEST     = $%04X" % (WBUF + word_dx()),
         "TBUF          = $%04X" % TBUF,
         "YBUF          = $%04X" % YBUF,
         "DLIST_ADDR    = $%04X" % DLIST,
         "CLEAR_0       = $%04X" % CLEARED[0],
         "CLEAR_1       = $%04X" % CLEARED[1],
         "CLEAR_2       = $%04X" % CLEARED[2],
         ".export CHRORG",
         "",
         '.segment "CHRORG"']
    L += bytes_lines("CHRORG", charset())
    L += ["", '.segment "DLDATA"'] + bytes_lines("DLDATA", dl)
    L += ["", '.segment "FLDATA"'] + bytes_lines("FLHEAD", fhead) + bytes_lines("FLTAIL", ftail)
    L += ["", '.segment "WORDDATA"'] + bytes_lines("WORDDATA", b"".join(wbm), per=len(wbm[0]))
    L += ["", '.segment "BARTAB"']   # the first three tables: the 12 bytes after the IRQ routine
    L += bytes_lines("BSTART", bytes(p[0] for p in params))
    L += bytes_lines("BTBASE", bytes(p[1] for p in params))
    L += bytes_lines("BDEST", bytes(p[2] for p in params))
    L += ["", '.segment "BARDATA"']
    L += bytes_lines("BCELLS", bytes(p[3] for p in params))
    L += bytes_lines("WTAB", bytes(v for i in sorted(set(table_owners())) for v in bar_table(i)[:table_len()]), per=table_len())
    L += ["", '.segment "GAPDATA"']
    L += bytes_lines("PAL", bytes(shadows))
    L += ["", '.segment "SMALLDATA"']
    L += bytes_lines("STEPF", bytes(WORD_STEP_FRAMES))
    L += ["", '.segment "BARDATA"']
    L += bytes_lines("LUM", bytes(ramp))
    return "\n".join(L) + "\n"


def main(argv):
    if len(argv) != 2:
        print(__doc__.strip().splitlines()[0], file=sys.stderr)
        print("usage: gen_boot.py OUT.inc", file=sys.stderr)
        return 2
    with open(argv[1], "w", encoding="ascii") as f:
        f.write(render())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
