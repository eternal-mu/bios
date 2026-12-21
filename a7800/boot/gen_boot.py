#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
"""Generates boot_data.inc for the open Atari 7800 BIOS: the reliaBIOS boot animation's tables for MARIA.

  gen_boot.py ntsc|pal OUT.inc    (build.sh writes it into the build's temp dir at every build; it is never committed)

Everything is generated from the brand source at build time, never copied by hand (CONTRIBUTING.md, "Boot visuals come from branding/ at build time"):
the wordmark bitmap and its kerning, the L2 bars and the Grow timing come from branding/options/src/brand_core.py (standard library only; its
`beat_frame(seconds, fps)` turns each beat into a frame of the region's rate, 60 NTSC and 50 PAL; palette P2 from make_options.py (read by regex).

Only the NTSC image plays the animation (the PAL BIOS does not own the screen: no animation, no delay), so the PAL include holds the timing constants
and no data. Screen model (MARIA, 160A: 4 pixels of 2 bits a byte, 160 pixels a line, 4-byte headers):
  * a pixel is twice as wide as a line is tall, so one unit of the brand's 64 grid is 1 pixel across and 2 lines down: the mark is 64 x 128 and square;
  * the display list list is in ROM, one zone a line wherever the picture changes (the solid bars and the word rows) and long zones for the blank bands;
    the bars' display lists are in RAM (the bar's width is the header's width field, written once a frame); the word rows' lists are in ROM;
  * a bar is a run of solid bytes (pixel value 3, palette 0 colour 3); bars snap to the 4-pixel byte grid (start rounded up, end rounded down);
    a width of zero is a header whose second byte is zero, which ends the list: the bar is not there yet;
  * the word is the brand's proportional wordmark, ink = pixel value 1 (palette 1 colour 1), every font row drawn on two lines; it fades up in four steps
    by writing that colour, so the picture needs no per-frame data beyond the bars.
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

# ---- timing: the brand's Grow boot played whole, then a half-second hold (CONTRIBUTING.md, "Boot length") ----
FPS = {"ntsc": 60, "pal": 50}
HOLD = {"ntsc": 30, "pal": 25}
HANDOFF_SETTLE = 2   # frames the BIOS waits after the picture ends before it writes the hand-off registers


def brand_constant(name):
    return Fraction(str(getattr(brand, name)))


def beat_frame(seconds, region):
    return brand.beat_frame(seconds, FPS[region])


STAGGER, GROW = brand_constant("BAR_STAGGER"), brand_constant("BAR_GROW")
WORD_T, WORD_STEP = brand_constant("WORD_T"), brand_constant("WORD_STEP")


def bar_starts(region):
    return [beat_frame(i * STAGGER, region) for i in range(len(brand.RECTS))]


def grow_frames(region):
    return beat_frame(GROW, region)


def word_step_frames(region):
    return [beat_frame(WORD_T + k * WORD_STEP, region) for k in range(4)]


def boot_frames(region):
    """Frames the picture plays: the last change, one frame to show it, then the hold. Hand-off follows HANDOFF_SETTLE frames later."""
    return word_step_frames(region)[-1] + 1 + HOLD[region]


# ---- screen layout ----
SCREEN_PX = 160
LINES_PER_UNIT = 2           # the grid's vertical unit in lines (a 160 pixel is twice as wide as a line is tall)
BYTE_PX = 4
MARK_PX = 64
MARK_X = (SCREEN_PX - MARK_PX) // 2      # 48: hpos of the mark's left edge
TOP_LINES = 32               # blank lines above the mark
WORD_GAP_LINES = 12          # between the mark and the word
MIN_LINES = 256              # the list covers at least this many lines: more than any display area, so MARIA never reads past the list
ZONE_MAX = 16
DLRAM = 0x2100               # the bars' display lists in RAM: inside the footprint our hand-off reserves ($2100-$213F)
NO_NMI = 0


def hex2rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def p2():
    """(mark, accent, ground, word) of palette P2, read from make_options.py's PALETTES table."""
    text = open(os.path.join(SRC, "make_options.py"), encoding="utf-8").read()
    m = re.search(r'"P2":\s*\("[^"]*",\s*"(#[0-9A-Fa-f]{6})",\s*"(#[0-9A-Fa-f]{6})",\s*"(#[0-9A-Fa-f]{6})",\s*"(#[0-9A-Fa-f]{6})"\)', text)
    if not m:
        raise SystemExit("gen_boot: palette P2 not found in branding/options/src/make_options.py")
    return tuple(hex2rgb(g) for g in m.groups())


# ---- MARIA colours: a hue 0-15 (0 grey) and a luminance 0-15. A model of each region's colour wheel, not a table of any console: hues 1-15 are spaced
# round the YIQ plane (NTSC 24 degrees apart; PAL the same wheel with its own start), so "nearest" picks the colour closest to the brand's. ----
HUE_START = {"ntsc": -35.0, "pal": 15.0}


def maria_rgb(region, hue, lum):
    y = 0.04 + 0.96 * lum / 15
    if hue == 0:
        i = q = 0.0
    else:
        a = math.radians(HUE_START[region] + 24.0 * (hue - 1))
        i, q = 0.30 * math.cos(a), 0.30 * math.sin(a)
    r, g, b = y + 0.956 * i + 0.621 * q, y - 0.272 * i - 0.647 * q, y - 1.106 * i + 1.703 * q
    return tuple(255 * min(1.0, max(0.0, c)) for c in (r, g, b))


def nearest(region, rgb):
    best = None
    for h in range(16):
        for lum in range(16):
            c = maria_rgb(region, h, lum)
            d = sum((a - b) ** 2 for a, b in zip(c, rgb))
            if best is None or d < best[0]:
                best = (d, h, lum)
    return best[1], best[2]


def colour_byte(hue, lum):
    return hue << 4 | lum


def palette(region):
    """(ground, mark, ramp): the background and bar colours, and the word's four fade steps (ground towards the word colour)."""
    mark, accent, ground, word = p2()
    ramp = []
    for k in range(4):
        f = (k + 1) / 4
        mixed = tuple(g + (w - g) * f for g, w in zip(ground, word))
        ramp.append(colour_byte(*nearest(region, mixed)))
    return colour_byte(*nearest(region, ground)), colour_byte(*nearest(region, mark)), ramp


# ---- the bars ----
def bar_geometry():
    """[(row, left px in the mark, bytes, first line, lines)] per bar: bars snap to the 4-pixel grid (start up, end down); `row` numbers the bars' distinct line spans."""
    out, rows = [], {}
    for x, y, w, h in brand.RECTS:
        c0 = -(-x // BYTE_PX)
        c1 = (x + w) // BYTE_PX
        key = (y, h)
        row = rows.setdefault(key, len(rows))
        out.append((row, c0 * BYTE_PX, c1 - c0, y * LINES_PER_UNIT, h * LINES_PER_UNIT))
    return out


def width_byte(n):
    """The header's second byte for a bar of n data bytes, palette 0: the width field is 32 - n; zero bytes is a zero second byte, which ends the list."""
    return 0 if n == 0 else (32 - n) & 31


def bar_table(i, region):
    """Header width byte of bar i on each of its grow_frames + 1 frames: the brand's ease-out (1 - (1 - x)^3) from the bar's own start."""
    full = bar_geometry()[i][2]
    starts = bar_starts(region)
    g = grow_frames(region)
    out = []
    for j in range(g + 1):
        t = Fraction(starts[i] + j, FPS[region]) - i * STAGGER
        x = float(max(Fraction(0), min(Fraction(1), t / GROW)))
        out.append(width_byte(round(full * (1 - (1 - x) ** 3))))
    return out


def ram_template():
    """(items, [offset of each bar's width byte], [offset of each bar row's list]): the bars' display lists as the BIOS copies them to DLRAM.
    One list a bar row; the bars on one row follow each other and the list ends with a zero second byte. An item is ('bar', hpos) (a 4-byte header)
    or ('end',) (2 bytes)."""
    bars = bar_geometry()
    items, dest, row_at, size = [], {}, {}, 0
    for row in range(max(b[0] for b in bars) + 1):
        row_at[row] = size
        for i, (r, left, n, line, lines) in enumerate(bars):
            if r == row:
                items.append(("bar", MARK_X + left))
                dest[i] = size + 1
                size += 4
        items.append(("end",))
        size += 2
    return items, [dest[i] for i in sorted(dest)], [row_at[r] for r in range(len(row_at))], size


def template_lines(items):
    """The template as source: a header is the SOLID address, the width byte (zero: the bar is not there yet) and the position."""
    return ["    .byte <SOLID, 0, >SOLID, %d" % it[1] if it[0] == "bar" else "    .byte 0, 0" for it in items]


# ---- the wordmark ----
def word_bitmap():
    """Rows of the wordmark as 160A bytes: 4 pixels a byte, pixel value 1 for ink, left pixel in the top bits."""
    rows = brand.word_rows()
    nbytes = -(-len(rows[0]) // BYTE_PX)
    out = []
    for r in rows:
        r = r + "." * (nbytes * BYTE_PX - len(r))
        out.append(bytes(sum((1 if r[b * BYTE_PX + k] == "X" else 0) << (6 - 2 * k) for k in range(BYTE_PX)) for b in range(nbytes)))
    return out


def word_hpos():
    return (SCREEN_PX - len(word_bitmap()[0]) * BYTE_PX) // 2


# ---- the display list list ----
def zones():
    """[(lines, list)] top to bottom; `list` is 'blank', ('bar', row) or ('word', row). Bars and word rows are drawn a line a zone."""
    z = []

    def blank(n):
        while n > 0:
            take = min(n, ZONE_MAX)
            z.append((take, "blank"))
            n -= take

    blank(TOP_LINES)
    bars = bar_geometry()
    spans = {}
    for r, left, n, line, lines in bars:
        spans[r] = (line, lines)
    y = 0
    for r in sorted(spans):
        line, lines = spans[r]
        blank(line - y)
        z += [(1, ("bar", r))] * lines
        y = line + lines
    blank(MARK_PX * LINES_PER_UNIT - y)
    blank(WORD_GAP_LINES)
    for r in range(len(brand.word_rows())):
        z += [(1, ("word", r))] * LINES_PER_UNIT
    total = sum(n for n, _ in z)
    blank(max(0, -(-(MIN_LINES - total) // ZONE_MAX) * ZONE_MAX))
    return z


def bytes_lines(label, data, per=16):
    lines = [label + ":"] if label else []
    for i in range(0, len(data), per):
        lines.append("    .byte " + ", ".join("$%02X" % b for b in data[i:i + per]))
    return lines


def render(region):
    L = ["; SPDX-License-Identifier: MPL-2.0",
         "; Generated by a7800/boot/gen_boot.py at every build from branding/options/src (brand_core.py, make_options.py): never edit, never commit.",
         "BOOT_FRAMES   = %d      ; frames the picture plays (the brand animation whole, then the hold)" % boot_frames(region),
         "HANDOFF_SETTLE = %d" % HANDOFF_SETTLE]
    if region == "pal":
        return "\n".join(L) + "\n"        # the PAL image shows no animation: no data
    ground, mark, ramp = palette(region)
    bars = bar_geometry()
    items, dest, row_at, tmpl_len = ram_template()
    wbm = word_bitmap()
    nbytes = len(wbm[0])
    z = zones()
    g = grow_frames(region)
    L += ["GROW_ENTRIES  = %d" % (g + 1),
          "NBARS         = %d" % len(bars),
          "DLRAM         = $%04X" % DLRAM,
          "DLRAM_LEN     = %d" % tmpl_len,
          "COL_GROUND    = $%02X" % ground,
          "COL_MARK      = $%02X" % mark,
          "SOLID_BYTES   = %d" % max(b[2] for b in bars),
          "",
          "; the bars' lists as they are in RAM; the BIOS fills the three bytes the ROM address decides (graphic low and high, and the width byte starts zero)",
          "DLTMPL:"]
    L += template_lines(items)
    L += bytes_lines("BDEST", bytes(dest))
    L += bytes_lines("BSTART", bytes(bar_starts(region)))
    L += bytes_lines("BTBASE", bytes(i * (g + 1) for i in range(len(bars))))
    L += bytes_lines("STEPF", bytes(word_step_frames(region)))
    L += bytes_lines("LUM", bytes(ramp))
    L += bytes_lines("WTAB", bytes(v for i in range(len(bars)) for v in bar_table(i, region)), per=g + 1)
    L += ["", "; the solid bar graphic: pixel value 3 in every pixel, as many bytes as the widest bar"]
    L += bytes_lines("SOLID", bytes([0xFF]) * max(b[2] for b in bars))
    L += ["", "; the wordmark rows, %d bytes each, and each row's display list (palette 1, width field 32 - %d), a zero second byte after it" % (nbytes, nbytes)]
    L += bytes_lines("WORDGFX", b"".join(wbm), per=nbytes)
    for r in range(len(wbm)):
        L += ["WDL%d:" % r,
              "    .byte <(WORDGFX + %d), $%02X, >(WORDGFX + %d), %d, 0, 0" % (r * nbytes, 1 << 5 | (32 - nbytes) & 31, r * nbytes, word_hpos())]
    L += ["", "; one blank list for every empty zone: a zero second byte ends it", "DLBLANK:", "    .byte 0, 0", "", "; the display list list: flags and height - 1, the list's address high and low"]
    L += ["DLL:"]
    for lines, what in z:
        if what == "blank":
            ref = "DLBLANK"
            hi, lo = ">%s" % ref, "<%s" % ref
        elif what[0] == "bar":
            a = DLRAM + row_at[what[1]]
            hi, lo = "$%02X" % (a >> 8), "$%02X" % (a & 255)
        else:
            ref = "WDL%d" % what[1]
            hi, lo = ">%s" % ref, "<%s" % ref
        L.append("    .byte $%02X, %s, %s" % (NO_NMI | (lines - 1), hi, lo))
    L += ["DLL_END:", "DLL_LINES = %d" % sum(n for n, _ in z)]
    return "\n".join(L) + "\n"


def main(argv):
    if len(argv) != 3 or argv[1] not in FPS:
        print("usage: gen_boot.py ntsc|pal OUT.inc", file=sys.stderr)
        return 2
    with open(argv[2], "w", encoding="ascii") as f:
        f.write(render(argv[1]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
