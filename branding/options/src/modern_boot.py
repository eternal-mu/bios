# SPDX-License-Identifier: MPL-2.0
"""The modern startup converted for a system's picture: rounded bars with a gradient, a soft glow, the Plex wordmark and a dark ground with a soft
centre light (branding/README.md), on the retro Grow's beats. Every BIOS that shows it is built from this one module; a BIOS computes nothing of it.

Standard library only. The colours are read from tokens.json and the wordmark's outlines, its place and the mark's place from the committed boot
export (boot/grow-modern@2x.svg, made by src/make_brand.py from the vendored font), in its 640x448 design. A Look is that design fitted into a
target picture: 640x448 gives it 1:1, 320x224 at half."""
from __future__ import annotations

import collections
import json
import math
import os
import re
from fractions import Fraction
from functools import lru_cache

import brand_core

BRAND = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOKENS = os.path.join(BRAND, "tokens.json")
EXPORT = os.path.join(BRAND, "boot", "grow-modern@2x.svg")
W, H = 640, 448                      # the design
RX = 2.0                             # corner radius of a bar, in mark units (make_options.RX)
GLOW_SIGMA = 3.0                     # the glow's blur, in mark units, and its strength (make_options.modern_svg)
GLOW_ALPHA = 0.45
RISE = 10.0                          # how far the word rises as it fades in, in design pixels
CENTRE = (0.5, 0.42, 0.7)            # the centre light: cx, cy, r as parts of the design (grow-modern@2x.svg)
SUB = 4                              # sub-scanlines per pixel for the edges


@lru_cache(maxsize=None)
def colours() -> dict:
    with open(TOKENS, encoding="utf-8") as f:
        p = json.load(f)["palette"]

    def rgb(h):
        return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))
    return {"primary": rgb(p["primary"]), "glow": rgb(p["glow"]), "ground": rgb(p["dark"]), "centre": rgb(p["ground-glow"]), "light": rgb(p["light"])}


@lru_cache(maxsize=None)
def export() -> str:
    with open(EXPORT, encoding="utf-8") as f:
        return f.read()


def mark_place() -> "tuple[float, float, float]":
    """(x, y, scale) of the 64 grid in the design."""
    m = re.search(r'<g transform="translate\(([\d.]+) ([\d.]+)\) scale\(([\d.]+)\)">', export())
    return float(m.group(1)), float(m.group(2)), float(m.group(3))


def _curve(points, steps=8):
    """Points along a Bezier of any degree, without its start."""
    out = []
    for i in range(1, steps + 1):
        t, p = i / steps, list(points)
        while len(p) > 1:
            p = [((1 - t) * a[0] + t * b[0], (1 - t) * a[1] + t * b[1]) for a, b in zip(p, p[1:])]
        out.append(p[0])
    return out


def path_contours(d: str) -> list:
    """The closed contours of an SVG path (the M L H V Q C Z that the brand export writes) as point lists."""
    tokens = re.findall(r"[MLHVQCZ]|-?\d*\.?\d+(?:e-?\d+)?", d)
    contours, pts, cmd, i, at = [], [], None, 0, (0.0, 0.0)

    def take(n):
        nonlocal i
        v = [float(t) for t in tokens[i:i + n]]
        i += n
        return v
    while i < len(tokens):
        if tokens[i].isalpha():
            cmd = tokens[i]
            i += 1
        if cmd == "Z":
            if pts:
                contours.append(pts)
            pts = []
            continue
        if cmd in "ML":
            at = tuple(take(2))
            if cmd == "M" and pts:
                contours.append(pts)
                pts = []
            pts.append(at)
            cmd = "L"
        elif cmd == "H":
            at = (take(1)[0], at[1])
            pts.append(at)
        elif cmd == "V":
            at = (at[0], take(1)[0])
            pts.append(at)
        else:
            n = 2 if cmd == "Q" else 3
            v = take(2 * n)
            ctrl = [at] + [(v[k], v[k + 1]) for k in range(0, 2 * n, 2)]
            pts += _curve(ctrl)
            at = ctrl[-1]
    if pts:
        contours.append(pts)
    return contours


@lru_cache(maxsize=None)
def word_outlines() -> list:
    """The wordmark at rest: one list of contours per letter, in design pixels."""
    s = export()
    g = re.search(r'<g transform="translate\(([\d.]+) ([\d.]+)\)" fill="#F1F7F0">(.*?)</g>', s, re.S)
    ox, oy = float(g.group(1)), float(g.group(2))
    out = []
    for m in re.finditer(r'<path transform="translate\(([\d.]+) 0\) scale\(([\d.]+) (-[\d.]+)\)" d="([^"]+)"', g.group(3)):
        x, sx, sy = float(m.group(1)), float(m.group(2)), float(m.group(3))
        out.append([[(ox + x + px * sx, oy + py * sy) for px, py in c] for c in path_contours(m.group(4))])
    return out


def rounded_rect(x, y, w, h, r) -> list:
    """The contour of a rectangle with round corners."""
    r = min(r, w / 2, h / 2)
    pts = []
    for cx, cy, start in ((x + w - r, y + r, -90), (x + w - r, y + h - r, 0), (x + r, y + h - r, 90), (x + r, y + r, 180)):
        pts += [(cx + r * math.cos(math.radians(start + a)), cy + r * math.sin(math.radians(start + a))) for a in range(0, 91, 15)]
    return pts


def coverage(contours, width: int, height: int) -> dict:
    """{(x, y): 0..1}: the part of each pixel the contours cover (nonzero winding), exact along x and SUB samples down."""
    edges = []
    for c in contours:
        for (x0, y0), (x1, y1) in zip(c, c[1:] + c[:1]):
            if y0 != y1:
                edges.append((min(y0, y1), max(y0, y1), x0, y0, (x1 - x0) / (y1 - y0), 1 if y1 > y0 else -1))
    out: dict = {}
    if not edges:
        return out
    top = max(0, int(min(e[0] for e in edges)))
    bottom = min(height, int(math.ceil(max(e[1] for e in edges))))
    for row in range(top, bottom):
        for k in range(SUB):
            sy = row + (k + 0.5) / SUB
            xs = sorted((x0 + (sy - y0) * slope, way) for lo, hi, x0, y0, slope, way in edges if lo <= sy < hi)
            wind, start = 0, 0.0
            for x, way in xs:
                if wind == 0:
                    start = x
                wind += way
                if wind == 0:
                    a, b = max(0.0, start), min(float(width), x)
                    for px in range(int(a), int(math.ceil(b))):
                        out[(px, row)] = out.get((px, row), 0.0) + (min(b, px + 1) - max(a, px)) / SUB
    return out


def states(fps: int = 60) -> list:
    """(bar widths in mark units, word step -1..3) per frame, from the first to the last change: the retro Grow's own numbers."""
    last = brand_core.beat_frame(Fraction(str(brand_core.WORD_T)) + 3 * Fraction(str(brand_core.WORD_STEP)), fps)
    return [(tuple(brand_core.bar_width(i, r[2], f / fps) for i, r in enumerate(brand_core.RECTS)), brand_core.word_step_frame(f, fps))
            for f in range(last + 1)]


def _mix(a, b, f):
    return tuple(x + (y - x) * f for x, y in zip(a, b))


class Look:
    """The design fitted into a width x height picture, centred. `light` and `glow` off are the drop steps of a system that cannot show them."""

    def __init__(self, width: int, height: int, light: bool = True, glow: bool = True):
        self.width, self.height, self.light, self.glowing = width, height, light, glow
        self.scale = min(width / W, height / H)
        self.left, self.top = (width - W * self.scale) / 2, (height - H * self.scale) / 2
        mx, my, k = mark_place()
        self.unit = k * self.scale                                  # target pixels per mark unit
        self.mark_x, self.mark_y = round(self.left + mx * self.scale), round(self.top + my * self.scale)
        self.colours = colours()
        self._word: dict = {}

    def design(self, x: float, y: float) -> "tuple[float, float]":
        return (x - self.left) / self.scale, (y - self.top) / self.scale

    def ground(self, x: int, y: int):
        c = self.colours
        if not self.light:
            return c["ground"]
        dx, dy = self.design(x + 0.5, y + 0.5)
        cx, cy, r = CENTRE
        d = math.hypot(dx / W - cx, dy / H - cy) / r
        return _mix(c["centre"], c["ground"], min(1.0, d))

    def bar(self, i: int, width: float) -> "tuple[float, float, float, float]":
        """(x, y, w, h) in target pixels of bar i grown to `width` mark units."""
        x, y, _, h = brand_core.RECTS[i]
        u = self.unit
        return self.mark_x + x * u, self.mark_y + y * u, round(width * u), h * u

    def gradient(self, x: int, y: int):
        u = self.unit
        gx, gy = (x + 0.5 - self.mark_x) / u, (y + 0.5 - self.mark_y) / u
        t = min(1.0, max(0.0, (gx + 64 - gy) / 128))
        return _mix(self.colours["primary"], self.colours["glow"], t)

    def glow_reach(self) -> int:
        return int(math.ceil(2.5 * GLOW_SIGMA * self.unit))

    def _blur(self, lo: float, hi: float, a: int, b: int) -> list:
        """A blurred edge pair along one axis: the value for each pixel a..b-1 of a span lo..hi."""
        s = GLOW_SIGMA * self.unit * math.sqrt(2)
        return [(math.erf((p + 0.5 - lo) / s) - math.erf((p + 0.5 - hi) / s)) / 2 for p in range(a, b)]

    def word(self, step: int) -> dict:
        """{(x, y): coverage x alpha} of the wordmark at a word step (0..3)."""
        if step < 0:
            return {}
        if step not in self._word:
            dy = round(RISE * (3 - step) / 3 * self.scale)
            contours = [[(self.left + x * self.scale, self.top + y * self.scale + dy) for x, y in c] for g in word_outlines() for c in g]
            self._word[step] = {p: min(1.0, a) * (step + 1) / 4 for p, a in coverage(contours, self.width, self.height).items()}
        return self._word[step]

    def word_box(self) -> "tuple[int, int, int, int]":
        cells = self.word(3)
        xs, ys = [x for x, _ in cells], [y for _, y in cells]
        return min(xs), min(ys), max(xs) + 1, max(ys) + 1

    def render(self, widths, step: int, box=None) -> list:
        """Rows of (r, g, b) of the picture with the bars at `widths` (mark units) and the word at `step`; `box` = (x0, y0, x1, y1) for a part."""
        x0, y0, x1, y1 = box or (0, 0, self.width, self.height)
        rows = [[self.ground(x, y) for x in range(x0, x1)] for y in range(y0, y1)]
        bars = [self.bar(i, w) for i, w in enumerate(widths) if w > 0]
        bars = [b for b in bars if b[2] >= 1]
        if self.glowing and bars:
            reach, strength = self.glow_reach(), {}
            for bx, by, bw, bh in bars:
                ax, bx1 = max(x0, int(bx) - reach), min(x1, int(bx + bw) + reach + 1)
                ay, by1 = max(y0, int(by) - reach), min(y1, int(by + bh) + reach + 1)
                gx, gy = self._blur(bx, bx + bw, ax, bx1), self._blur(by, by + bh, ay, by1)
                for j, vy in enumerate(gy):
                    for k, vx in enumerate(gx):
                        p = (ax + k, ay + j)
                        strength[p] = strength.get(p, 0.0) + vx * vy
            primary = self.colours["primary"]
            for (x, y), v in strength.items():
                rows[y - y0][x - x0] = _mix(rows[y - y0][x - x0], primary, GLOW_ALPHA * min(1.0, v))
        if bars:
            shapes = [rounded_rect(bx, by, bw, bh, RX * self.unit) for bx, by, bw, bh in bars]
            for (x, y), a in coverage(shapes, self.width, self.height).items():
                if x0 <= x < x1 and y0 <= y < y1:
                    rows[y - y0][x - x0] = _mix(rows[y - y0][x - x0], self.gradient(x, y), min(1.0, a))
        light = self.colours["light"]
        for (x, y), a in self.word(step).items():
            if x0 <= x < x1 and y0 <= y < y1:
                rows[y - y0][x - x0] = _mix(rows[y - y0][x - x0], light, a)
        return [[tuple(int(v + 0.5) for v in c) for c in row] for row in rows]


BAYER = ((0, 8, 2, 10), (12, 4, 14, 6), (3, 11, 1, 9), (15, 7, 13, 5))     # ordered dither, 4x4


def level(index: int, bits: int) -> int:
    """The 8-bit value of a colour level."""
    return (index * 255 + ((1 << bits) - 1) // 2) // ((1 << bits) - 1)


def to_depth(rgb, x: int, y: int, bits: int, dither: bool = True) -> tuple:
    """rgb (8 bits a channel) at (x, y) as a colour of `bits` a channel, ordered-dithered; the result again in 8-bit values."""
    top = (1 << bits) - 1
    threshold = (BAYER[y & 3][x & 3] + 0.5) / 16 if dither else 0.5
    out = []
    for v in rgb:
        low = min(top, int(v * top / 255))
        if level(low, bits) > v:
            low -= 1
        if low < top:
            span = level(low + 1, bits) - level(low, bits)
            if (v - level(low, bits)) / span > threshold or (not dither and (v - level(low, bits)) / span >= 0.5):
                low += 1
        out.append(level(low, bits))
    return tuple(out)


# ---- sixteen colours ----------------------------------------------------------------------------------------------------------------------
# the palette of a system that draws the startup in one 16 colour palette. BACK is the bare ground, TEXT the light (a system's own text uses it too),
# ACCENT is left black for the system to fill.
BACK, LIT_1, LIT_2, TEXT, ACCENT, RAMP, GLOW_1, GLOW_2, WORD_1, WORD_2, WORD_3 = 0, 1, 2, 3, 4, 5, 11, 12, 13, 14, 15
RAMP_STEPS = GLOW_1 - RAMP
# the ramps a picture's colour can lie on; each pixel dithers between the two ends of the nearest step
GROUND_STEPS = ((BACK, LIT_1), (LIT_1, LIT_2))
STEPS = (GROUND_STEPS + tuple((RAMP + k, RAMP + k + 1) for k in range(RAMP_STEPS - 1))
         + ((BACK, GLOW_1), (LIT_1, GLOW_1), (GLOW_1, GLOW_2), (GLOW_2, RAMP))
         + ((LIT_1, WORD_1), (WORD_1, WORD_2), (WORD_2, WORD_3), (WORD_3, TEXT)))


class Sixteen:
    """A Look in 16 colours. table: the colours, 8 bits a channel; calling it paints a part: {(x, y): colour index}, a paint for animate()."""

    def __init__(self, look):
        c = colours()
        lit = [_mix(c["ground"], c["centre"], f) for f in (0.5, 1.0)]
        ramp = [_mix(c["primary"], c["glow"], k / (RAMP_STEPS - 1)) for k in range(RAMP_STEPS)]
        glow = [_mix(lit[0], c["primary"], f) for f in (0.15, 0.35)]
        word = [_mix(lit[0], c["light"], f) for f in (0.25, 0.5, 0.75)]
        self.look = look
        self.table = [tuple(int(v + 0.5) for v in col) for col in [c["ground"]] + lit + [c["light"], (0, 0, 0)] + ramp + glow + word]
        self.seen: dict = {}

    def nearest(self, rgb, steps) -> tuple:
        """(index, index, how far from the first towards the second) of the nearest of `steps`."""
        if (rgb, steps) not in self.seen:
            best = None
            for i, j in steps:
                a, b = self.table[i], self.table[j]
                way = [q - p for p, q in zip(a, b)]
                length = sum(w * w for w in way)
                t = max(0.0, min(1.0, sum((v - p) * w for v, p, w in zip(rgb, a, way)) / length)) if length else 0.0
                d = sum((v - p - t * w) ** 2 for v, p, w in zip(rgb, a, way))
                if best is None or d < best[0]:
                    best = (d, i, j, t)
            self.seen[rgb, steps] = best[1:]
        return self.seen[rgb, steps]

    def __call__(self, widths, step, box) -> dict:
        x0, y0, x1, y1 = box
        out = {}
        for j, row in enumerate(self.look.render(widths, step, box)):
            y = y0 + j
            for k, rgb in enumerate(row):
                x = x0 + k
                bare = all(abs(v - g) <= 1 for v, g in zip(rgb, self.look.ground(x, y)))
                a, b, t = self.nearest(rgb, GROUND_STEPS if bare else STEPS)   # the ground never borrows a glow colour: that bands
                out[(x, y)] = b if t > (BAYER[y & 3][x & 3] + 0.5) / 16 else a
        return out


# ---- nine bit colour -------------------------------------------------------------------------------------------------------------------
def _three(rgb) -> tuple:
    """The nearest colour of three bits a channel, as levels 0..7."""
    return tuple(int(v * 7 / 255 + 0.5) for v in rgb)


class Nine:
    """A Look (no centre light, no glow: at these steps both band) on a console of three bits a channel. The ground is flat, colour 0 of both
    palettes; the bars are ordered-dithered between neighbouring levels in one palette of 16; the letters are greys in another (their green
    channel's level), which keeps their soft edges free of tints. bars and greys are the palettes as (r, g, b) levels."""

    def __init__(self, look):
        self.look = look
        self.ground = tuple(int(v + 0.5) for v in look.colours["ground"])
        self.greys = [(n, n, n) for n in range(8)]
        counts: collections.Counter = collections.Counter()
        marks, _ = regions(look)
        for widths in sorted({widths for fps in (60, 50) for widths, _ in states(fps)}):
            for box in marks:
                counts.update(c for c in self._levels(widths, box).values() if c != (0, 0, 0))
        kept = sorted(counts, key=lambda c: (-counts[c], c))[:15]
        self.bars = [(0, 0, 0)] + sorted(kept, key=lambda c: (c[1], c[0], c[2]))
        self.index: dict = {}

    def _levels(self, widths, box) -> dict:
        x0, y0, x1, y1 = box
        out = {}
        for j, row in enumerate(self.look.render(widths, -1, box)):
            y = y0 + j
            for k, rgb in enumerate(row):
                x = x0 + k
                if rgb == self.ground:
                    out[(x, y)] = (0, 0, 0)
                    continue
                inside = rgb == tuple(int(v + 0.5) for v in self.look.gradient(x, y))      # a smoothed edge is not dithered: it speckles
                out[(x, y)] = _three(to_depth(rgb, x, y, 3) if inside else rgb)
        return out

    def _nearest(self, colour) -> int:
        if colour not in self.index:
            self.index[colour] = min(range(len(self.bars)), key=lambda i: sum((a - b) ** 2 for a, b in zip(self.bars[i], colour)))
        return self.index[colour]

    def __call__(self, widths, step, box) -> dict:
        """{(x, y): colour index} of a part. Step -1 paints the bars (indexes of `bars`); a step paints the word (indexes of `greys`)."""
        if step < 0:
            return {p: self._nearest(c) for p, c in self._levels(widths, box).items()}
        x0, y0, x1, y1 = box
        rows = self.look.render((0,) * len(brand_core.RECTS), step, box)
        return {(x0 + k, y0 + j): 0 if rgb == self.ground else _three(rgb)[1] for j, row in enumerate(rows) for k, rgb in enumerate(row)}


# ---- a console's upload list --------------------------------------------------------------------------------------------------------------

def regions(look: Look, align: int = 1) -> "tuple[list, tuple]":
    """(a box per bar, its glow included, no two overlapping; the wordmark's box over every step), as (x0, y0, x1, y1) with x in multiples of
    `align` (a frame buffer's word)."""
    def down(v):
        return int(v) // align * align

    def up(v):
        return -(-int(v) // align) * align
    reach = look.glow_reach() if look.glowing else 1
    bars = [look.bar(i, r[2]) for i, r in enumerate(brand_core.RECTS)]
    left, right = down(int(bars[0][0]) - reach), up(int(bars[0][0] + bars[0][2]) + reach + 1)     # as far as render() lets the glow go
    top, bottom = int(bars[0][1]) - reach, int(bars[2][1] + bars[2][3]) + reach + 1
    first = int(bars[0][1] + bars[0][3] + bars[1][1]) // 2
    second = int(bars[1][1] + bars[1][3] + bars[2][1]) // 2
    middle = down(int(bars[2][0] + bars[2][2] + bars[3][0]) // 2)
    marks = [(left, top, right, first), (left, first, right, second), (left, second, middle, bottom), (middle, second, right, bottom)]
    cells = [p for step in range(4) for p in look.word(step)]
    xs, ys = [x for x, _ in cells], [y for _, y in cells]
    return marks, (down(min(xs)), min(ys), up(max(xs) + 1), max(ys) + 1)


class Patches:
    """The rectangles a console uploads, each kept once: rects are (x, y, width, height, offset into pixels), pixels are whatever values the
    system's painter gives."""

    def __init__(self):
        self.rects, self.pixels, self.index = [], [], {}

    def add(self, box, picture: dict) -> int:
        x0, y0, x1, y1 = box
        data = tuple(picture[(x, y)] for y in range(y0, y1) for x in range(x0, x1))
        key = (box, data)
        if key not in self.index:
            self.index[key] = len(self.rects)
            self.rects.append((x0, y0, x1 - x0, y1 - y0, len(self.pixels)))
            self.pixels += data
        return self.index[key]


def animate(look: Look, fps: int, paint, align: int, patches: Patches, cache: dict, hold: int) -> "tuple[list, list]":
    """(patch ids in drawing order, how many of them are on screen before each frame), for the frames of one rate and `hold` more that draw
    nothing. `paint(widths, step, box)` is {(x, y): value} of that part of the picture; `cache` is shared between rates."""
    marks, word = regions(look, align)

    def painted(box, widths, step):
        key = (box, widths, step)
        if key not in cache:
            cache[key] = paint(widths, step, box)
        return cache[key]
    none = (0,) * len(brand_core.RECTS)
    screen: dict = {}
    for box in marks + [word]:
        screen.update(painted(box, none, -1))
    draws, upto, step_shown = [], [0], -1
    for widths, step in states(fps):
        for box in marks:
            now = painted(box, widths, -1)
            changed = [p for p, v in now.items() if screen[p] != v]
            if changed:
                xs, ys = [p[0] for p in changed], [p[1] for p in changed]
                part = (min(xs) // align * align, min(ys), (max(xs) // align + 1) * align, max(ys) + 1)
                draws.append(patches.add(part, now))
                screen.update({(x, y): now[(x, y)] for y in range(part[1], part[3]) for x in range(part[0], part[2])})
        if step != step_shown:
            step_shown = step
            now = painted(word, none, step)
            draws.append(patches.add(word, now))
            screen.update(now)
        upto.append(len(draws))
    return draws, upto + [len(draws)] * hold
