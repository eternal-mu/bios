# SPDX-License-Identifier: MPL-2.0
"""Glyph bitmaps from a pixel-grid TrueType font, at build time, with the standard library only (no Pillow, no fontTools).

A pixel font draws every glyph as axis-aligned squares on a grid of `unit` font units per pixel. This reads the font file, checks that every
point sits on that grid (a font that only fits after resampling is rejected, not smoothed), and returns each glyph as a CELL x CELL cell of
'X' and '.' at 1:1: row 0 is the top of the em box. Simple glyphs only (the printable ASCII of the font this repo pins is all simple)."""
import hashlib
import struct

CELL = 8


class FontError(ValueError):
    pass


def _tables(data):
    n = struct.unpack(">H", data[4:6])[0]
    return {data[12 + 16 * i:16 + 16 * i].decode("latin-1"): struct.unpack(">II", data[20 + 16 * i:28 + 16 * i]) for i in range(n)}


def _cmap(data, off):
    """{codepoint: glyph id} from the first Unicode format 4 or 12 subtable."""
    n = struct.unpack(">H", data[off + 2:off + 4])[0]
    subs = [struct.unpack(">HHI", data[off + 4 + 8 * i:off + 12 + 8 * i]) for i in range(n)]
    for plat, enc, rel in sorted(subs, key=lambda s: (s[0] != 3, s[1] not in (1, 10))):
        if plat not in (0, 3):
            continue
        t = off + rel
        fmt = struct.unpack(">H", data[t:t + 2])[0]
        out = {}
        if fmt == 4:
            segs = struct.unpack(">H", data[t + 6:t + 8])[0] // 2
            end = struct.unpack(">%dH" % segs, data[t + 14:t + 14 + 2 * segs])
            start = struct.unpack(">%dH" % segs, data[t + 16 + 2 * segs:t + 16 + 4 * segs])
            delta = struct.unpack(">%dh" % segs, data[t + 16 + 4 * segs:t + 16 + 6 * segs])
            rpos = t + 16 + 6 * segs
            rng = struct.unpack(">%dH" % segs, data[rpos:rpos + 2 * segs])
            for i in range(segs):
                for c in range(start[i], end[i] + 1):
                    if c == 0xFFFF:
                        continue
                    if rng[i] == 0:
                        g = (c + delta[i]) & 0xFFFF
                    else:
                        p = rpos + 2 * i + rng[i] + 2 * (c - start[i])
                        g = struct.unpack(">H", data[p:p + 2])[0]
                        g = (g + delta[i]) & 0xFFFF if g else 0
                    if g:
                        out[c] = g
            return out
        if fmt == 12:
            ng = struct.unpack(">I", data[t + 12:t + 16])[0]
            for i in range(ng):
                s, e, g = struct.unpack(">III", data[t + 16 + 12 * i:t + 28 + 12 * i])
                for c in range(s, e + 1):
                    out[c] = g + c - s
            return out
    raise FontError("no Unicode cmap (format 4 or 12)")


def _contours(data, glyf, loca, gid):
    """[[(x, y), ...]] of a simple glyph, every point on-curve; [] for an empty glyph."""
    a, b = loca[gid], loca[gid + 1]
    if a == b:
        return []
    g = glyf + a
    nc = struct.unpack(">h", data[g:g + 2])[0]
    if nc < 0:
        raise FontError("composite glyph %d" % gid)
    ends = struct.unpack(">%dH" % nc, data[g + 10:g + 10 + 2 * nc])
    p = g + 10 + 2 * nc
    p += 2 + struct.unpack(">H", data[p:p + 2])[0]
    npts = ends[-1] + 1
    flags = []
    while len(flags) < npts:
        f = data[p]; p += 1
        flags.append(f)
        if f & 8:
            flags += [f] * data[p]; p += 1
    pts = [[0, 0] for _ in range(npts)]
    for axis, short, same in ((0, 2, 16), (1, 4, 32)):
        v = 0
        for i, f in enumerate(flags):
            if f & short:
                d = data[p]; p += 1
                v += d if f & same else -d
            elif not f & same:
                v += struct.unpack(">h", data[p:p + 2])[0]; p += 2
            pts[i][axis] = v
    if any(not f & 1 for f in flags):
        raise FontError("glyph %d has curve points: not a pixel-grid glyph" % gid)
    out, s = [], 0
    for e in ends:
        out.append([tuple(q) for q in pts[s:e + 1]]); s = e + 1
    return out


def _inside(contours, x, y):
    """Non-zero winding of the point (x, y) against straight-edged contours."""
    w = 0
    for c in contours:
        for i, (x0, y0) in enumerate(c):
            x1, y1 = c[(i + 1) % len(c)]
            if (y0 <= y) != (y1 <= y):
                cross = (x1 - x0) * (y - y0) - (x - x0) * (y1 - y0)
                if (cross > 0) == (y1 > y0):
                    w += 1 if y1 > y0 else -1
    return w != 0


class PixelFont:
    """cells: {char: [CELL strings of CELL 'X'/'.']}, advance: {char: pixels}, unit: font units per pixel, cap: cap height in pixels."""

    def __init__(self, path, sha256=None):
        with open(path, "rb") as f:
            data = f.read()
        if sha256 and hashlib.sha256(data).hexdigest() != sha256:
            raise FontError("%s is not the pinned font file (sha256 differs)" % path)
        t = _tables(data)
        head, hhea, hmtx, cmap = (t[k][0] for k in ("head", "hhea", "hmtx", "cmap"))
        upm = struct.unpack(">H", data[head + 18:head + 20])[0]
        if upm % CELL:
            raise FontError("unitsPerEm %d is not a multiple of %d" % (upm, CELL))
        self.unit = unit = upm // CELL
        long_loca = struct.unpack(">h", data[head + 50:head + 52])[0]
        lo, ln = t["loca"]
        loca = list(struct.unpack(">%d%s" % (ln // (4 if long_loca else 2), "I" if long_loca else "H"), data[lo:lo + ln]))
        if not long_loca:
            loca = [v * 2 for v in loca]
        nh = struct.unpack(">H", data[hhea + 34:hhea + 36])[0]
        gids = _cmap(data, cmap)
        self.cells, self.advance = {}, {}
        for c in range(0x20, 0x7F):
            gid = gids.get(c)
            if gid is None:
                raise FontError("no glyph for %r" % chr(c))
            cons = _contours(data, t["glyf"][0], loca, gid)
            for con in cons:
                for x, y in con:
                    if x % unit or y % unit:
                        raise FontError("glyph %r is off the %d-unit pixel grid: it would need resampling" % (chr(c), unit))
            if any(not 0 <= x <= upm or not 0 <= y <= upm for con in cons for x, y in con):
                raise FontError("glyph %r leaves the %dx%d cell" % (chr(c), CELL, CELL))
            self.cells[chr(c)] = ["".join("X" if _inside(cons, (x + 0.5) * unit, (CELL - 1 - r + 0.5) * unit) else "." for x in range(CELL))
                                  for r in range(CELL)]
            adv = struct.unpack(">H", data[hmtx + 4 * min(gid, nh - 1):hmtx + 4 * min(gid, nh - 1) + 2])[0]
            if adv % unit:
                raise FontError("advance of %r is off the pixel grid" % chr(c))
            self.advance[chr(c)] = adv // unit
        rows = [r for r, row in enumerate(self.cells["H"]) if "X" in row]
        self.cap = rows[-1] - rows[0] + 1
