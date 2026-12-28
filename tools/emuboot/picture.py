# SPDX-License-Identifier: MPL-2.0
"""Looks at the drawn boot picture: the lit pixels must be the mark's bars and the whole word where branding/ puts them (plus the cart's title
lines where a BIOS draws them) and nothing else. A boot check that only reads the cart's result block cannot see a screen that draws wrong.

Geometry and glyphs are the brand's (branding/options/src/brand_core.py); each system's placement is written here, apart from the BIOS's own
generator, so a generator that moves or cuts something fails."""
from __future__ import annotations

import collections
import math
import os
import sys
from dataclasses import dataclass
from typing import Callable, Optional, Set, Tuple

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "branding", "options", "src"))
import brand_core as brand  # noqa: E402
import modern_boot  # noqa: E402  (its shapes: the rounded bars and the wordmark's outlines; where they go is written here)

from .trace import Check

Ink = Set[Tuple[int, int]]
LIT = 40        # a pixel is lit when a channel differs from the ground's by more than this
BRIGHT = 115    # modern startup: green above this is a bar or a letter; its ground and glow stay under it
SLOPE = 20      # modern startup: the bars' green climbs at least this much from the bottom left of the mark to the top right


def rect(x: int, y: int, w: int, h: int) -> Ink:
    return {(i, j) for i in range(x, x + w) for j in range(y, y + h)}


def mark(x: int, y: int, sx: int = 1, sy: int = 1, snap: Optional[Tuple[int, int]] = None) -> Ink:
    """The finished L2 mark with its 64 grid at (x, y), sx by sy pixels a unit. `snap` (cell width, height): a system that draws the bars in
    character cells rounds a bar's start up and its end down to whole cells, and its rows to the nearest."""
    out: Ink = set()
    for bx, by, bw, bh in brand.RECTS:
        x0, x1, y0, rows = bx * sx, (bx + bw) * sx, by * sy, bh * sy
        if snap:
            x0, x1 = math.ceil(x0 / snap[0]) * snap[0], x1 // snap[0] * snap[0]
            y0, rows = math.floor(y0 / snap[1] + 0.5) * snap[1], math.floor(rows / snap[1] + 0.5) * snap[1]
        out |= rect(x + x0, y + y0, x1 - x0, rows)
    return out


def _pixels(rows, x: int, y: int, sx: int, sy: int) -> Ink:
    out: Ink = set()
    for j, row in enumerate(rows):
        for i, c in enumerate(row):
            if c == "X":
                out |= rect(x + i * sx, y + j * sy, sx, sy)
    return out


def word(x: int, y: int, sx: int, sy: int) -> Ink:
    """The whole wordmark, its first ink at (x, y)."""
    return _pixels(brand.word_rows(), x, y, sx, sy)


def text(s: str, x: int, y: int, sx: int = 1, sy: int = 1) -> Ink:
    """A line in the pixel font, one 8 x 8 cell a character."""
    out: Ink = set()
    for n, ch in enumerate(s):
        out |= _pixels(brand.FONT[ch], x + n * 8 * sx, y, sx, sy)
    return out


def lit(shot: Tuple[int, int, bytes]) -> Ink:
    """The pixels that stand out from the ground (the most common colour)."""
    w, h, px = shot
    pixels = [px[i:i + 3] for i in range(0, w * h * 4, 4)]
    counts = collections.Counter(pixels)
    ground = counts.most_common(1)[0][0]
    other = {c for c in counts if max(abs(a - b) for a, b in zip(c, ground)) > LIT}
    return {(i % w, i // w) for i, c in enumerate(pixels) if c in other}


def _box(ink: Ink) -> str:
    xs, ys = [x for x, _ in ink], [y for _, y in ink]
    return "%d px in %d..%d x %d..%d" % (len(ink), min(xs), max(xs), min(ys), max(ys))


def check(shot: Optional[Tuple[int, int, bytes]], want: Ink, screen_width: Optional[int] = None, screen_height: Optional[int] = None) -> Check:
    """`want` is in the system's own screen pixels; `screen_width` and `screen_height` give that screen's size when a core shows a centred part of it."""
    if not shot:
        return Check("picture", False, "no frame")
    dx, dy = ((screen_width or shot[0]) - shot[0]) // 2, ((screen_height or shot[1]) - shot[1]) // 2
    got = {(x + dx, y + dy) for x, y in lit(shot)}
    problems = ["%s %s" % (what, _box(ink)) for what, ink in (("missing", want - got), ("stray", got - want)) if ink]
    return Check("picture", not problems, "; ".join(problems) or "%d px, as expected" % len(want))


@dataclass(frozen=True)
class Modern:
    """Where a system puts the modern startup, in its own screen pixels."""
    screen: Tuple[int, int]
    mark: Tuple[int, int]                                    # the 64 grid's origin
    unit: float                                              # pixels a grid unit
    word: Tuple[float, float, float]                         # where the design's (0, 0) lands, and pixels a design pixel: (left, top, scale)
    lines: Tuple[Tuple[str, int, int, int], ...] = ()        # pixel-font lines the BIOS also draws: (line, x, y, pixel size)
    frame: int = 0                                           # a frame on which the finished picture is up
    tops: Tuple[Tuple[int, int], ...] = ()                   # (frame height, lines above the screen) of a core frame that is not centred
    ignore: Tuple[Tuple[int, int, int, int], ...] = ()       # (x, y, width, height) of what moves while the screen is up: not judged


def modern_ink(spec: Modern) -> Tuple[Ink, Ink]:
    """(pixels that must be bright, pixels that may be): the covered and the touched pixels of the rounded bars and the word, plus the line."""
    (w, h), (x, y), u, (left, top, scale) = spec.screen, spec.mark, spec.unit, spec.word
    shapes = [[modern_boot.rounded_rect(x + bx * u, y + by * u, bw * u, bh * u, modern_boot.RX * u)] for bx, by, bw, bh in brand.RECTS]
    shapes.append([[(left + px * scale, top + py * scale) for px, py in c] for letter in modern_boot.word_outlines() for c in letter])
    cover: dict = {}
    for contours in shapes:
        cover.update(modern_boot.coverage(contours, w, h))
    line = set().union(*(text(s, tx, ty, size, size) for s, tx, ty, size in spec.lines)) if spec.lines else set()
    return {p for p, a in cover.items() if a >= 0.9} | line, set(cover) | line


def check_modern(shot: Optional[Tuple[int, int, bytes]], spec: Modern) -> Check:
    """The bars and the whole word are bright where branding/ puts them, nothing else is, and the bars carry the gradient."""
    if not shot:
        return Check("picture", False, "no frame")
    w, h, px = shot
    dx, dy = (spec.screen[0] - w) // 2, -dict(spec.tops).get(h, (h - spec.screen[1]) // 2)
    green = {(i % w + dx, i // w + dy): px[i * 4 + 1] for i in range(w * h)}
    got = {p for p, g in green.items() if g > BRIGHT}
    core, allowed = modern_ink(spec)
    for box in spec.ignore:
        got -= rect(*box)
    problems = ["%s %s" % (what, _box(ink)) for what, ink in (("missing", core - got), ("stray", got - allowed)) if ink]
    (x, y), u = spec.mark, spec.unit
    along: Tuple[list, list] = ([], [])
    for i, j in core:                                        # 0 at the gradient's dark end (bottom left), 1 at its light end
        t = ((i - x) / u + 64 - (j - y) / u) / 128
        if j < y + 64 * u and (t < 0.35 or t > 0.65) and (i, j) in green:
            along[t > 0.5].append(green[i, j])
    if not problems and not (along[0] and along[1] and sum(along[1]) / len(along[1]) - sum(along[0]) / len(along[0]) >= SLOPE):
        problems.append("no gradient across the bars")
    return Check("picture", not problems, "; ".join(problems) or "%d px bright, as expected" % len(core))


@dataclass
class Layout:
    frame: int                                 # a frame on which the finished picture is up
    ink: Callable[[bytes], Ink]                # the lit pixels for a cart (its title lines are part of the picture)
    screen_width: Optional[int] = None
    screen_height: Optional[int] = None
    cart: Optional[str] = None                 # the cart to boot instead of the boot check's (one whose header lets the BIOS show its screen)


def _a5200_line(codes: bytes, y: int) -> Ink:
    """A line of ANTIC mode 7: 16 x 16 cells; a screen code's low six bits are ASCII $20-$5F."""
    out: Ink = set()
    for n, c in enumerate(codes):
        rows = brand.FONT[chr(0x20 + (c & 0x3F))]
        if c & 0x3F == 1:                      # the set's '!' is squared onto the two centre columns
            rows = ["...XX..." if "X" in r else "........" for r in brand.FONT["!"]]
        out |= _pixels(rows, n * 16, y, 2, 2)
    return out


def _a5200(cart: bytes) -> Ink:
    title, digits = cart[-24:-4], cart[-4:-2]  # $BFE8 and $BFFC of a cart that ends at $BFFF
    year = bytes(8) + bytes([0x11, 0x19]) + digits + bytes(8)        # "19yy" centred
    return (mark(96, -8, 2, 2, snap=(8, 8)) | word(88, 128, 2, 2) | _a5200_line(title, 150) | _a5200_line(year, 166))


def _coleco(cart: bytes) -> Ink:
    """256 x 192. The header's "A/B/C" title, centred on text rows 17, 19 and 21 while the boot screen is up."""
    out = mark(96, 24) | word(57, 105, 2, 2)
    for row, line in zip((17, 19, 21), cart[0x24:0x44].split(b"\0")[0].split(b"/")):
        out |= text(line.decode("ascii"), (32 - len(line)) // 2 * 8, row * 8)
    return out


LAYOUTS = {
    "a5200": Layout(80, _a5200),
    "coleco": Layout(200, _coleco, cart="testcarts/coleco/prebuilt/coleco-calltest-title.rom"),
    "a7800": Layout(80, lambda cart: mark(96, 23, 2, 2, snap=(8, 1)) | word(92, 163, 2, 2)),      # bars snap to 4-pixel bytes
    "fds": Layout(80, lambda cart: mark(96, 40) | word(88, 128, 1, 1), screen_height=240),
}

MODERN = {
    # the visible part of the fix layer; frame 310 is in the hold, after the MVS self-test
    "neogeo": Modern((320, 224), mark=(128, 42), unit=1, word=(0, 0, 0.5), frame=310),
    # 640 x 480 interlaced: the 640 x 448 design 16 lines down, and the line the BIOS writes with the lid open
    "ps1": Modern((640, 480), mark=(256, 100), unit=2, word=(0, 16, 1), lines=(("NO DISC", 264, 340, 2),), frame=600,
                  tops=((576, 46),)),                        # Beetle's PAL frame
    # 320 x 224, the design at half size; the two lines of the screen without a disc, and the three dots under them that move
    "saturn": Modern((320, 224), mark=(128, 42), unit=1, word=(0, 0, 0.5), frame=600,
                     lines=(("No disc", 132, 176, 1), ("A Settings   C Saved data", 60, 212, 1)), ignore=((148, 196, 20, 4),)),
}
