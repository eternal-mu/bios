#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
"""The open Intellivision graphics ROM (2048 bytes: 256 8x8 cards, eight bytes a card, the top row first, bit 7 the left pixel), generated at build time (never committed):

  gen_grom.py OUT.bin

Cards 0-94 are ASCII 32-126 (card = code - 32) from the brand's one OFL pixel font (branding/fonts/, read at build time through branding/options/src/brand_core.py), 1:1 in the 8x8 cell.
Cards 95-255 are our own simple shapes in the classes the public documentation gives: 95 a solid fill, 164 and 165 the vertical halves, 192-195 four vertical lines, 204-207 four horizontal
lines, 208 and 209 the horizontal halves, the startup picture's cards (intv/gen_boot.py), from card 248 the bytes that lay the picture out (the Executive reads them) and, in every other card, a
patterned filler of the "glyph" class. No code lives in the graphics ROM.
Standard library only."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gen_boot  # noqa: E402
from gen_boot import card_class  # noqa: E402

brand = gen_boot.brand

VHALF = {164: 0xF0, 165: 0x0F}
VLINE_BITS = (0x80, 0x08, 0x02, 0x01)           # 192-195; the boot art takes the ones it needs first (gen_boot.boot_cards), the rest are filled below
HLINE_ROWS = (0, 2, 5, 7)                       # 204-207: the row that is inked
HHALF = {208: (0xFF,) * 4 + (0,) * 4, 209: (0,) * 4 + (0xFF,) * 4}


def row_byte(row):
    return sum(0x80 >> i for i, c in enumerate(row) if c == "X")


def ascii_card(code):
    return tuple(row_byte(r) for r in brand.FONT[chr(code)])


def filler(k):
    """The k-th patterned card for the numbers nothing else claims: a family of dithers, stripes, diagonals and frames, every one of the "glyph" class."""
    shape, shift = k % 8, (k // 8) % 8
    if shape == 0:      # diagonal
        rows = [0x80 >> ((i + shift) % 8) for i in range(8)]
    elif shape == 1:    # anti-diagonal
        rows = [0x01 << ((i + shift) % 8) for i in range(8)]
    elif shape == 2:    # checker
        rows = [(0xAA if (i + shift) % 2 else 0x55) for i in range(8)]
    elif shape == 3:    # vertical stripes of two pixels
        rows = [(0xCC >> (shift % 4)) & 0xFF] * 8 if shift % 4 else [0xCC, 0x33] * 4
    elif shape == 4:    # horizontal stripes
        rows = [0xFF if (i + shift) % 3 == 0 else 0x00 for i in range(8)]
    elif shape == 5:    # a frame inset by shift // 2
        m = min(shift // 2, 3)
        rows = [(0xFF if i in (m, 7 - m) else (0x80 >> m) | (0x01 << m)) if m <= i <= 7 - m else 0 for i in range(8)]
    elif shape == 6:    # corner
        rows = [0xFF if i == shift % 8 else 0x80 for i in range(8)]
    else:               # sparse dots
        rows = [(0x11 << (shift % 4)) & 0xFF if i % 2 == 0 else 0 for i in range(8)]
    rows = tuple(rows)
    if card_class(rows) != "glyph":
        rows = tuple((r ^ 0x24) if i == 3 else r for i, r in enumerate(rows))
        rows = rows if card_class(rows) == "glyph" else (0x81, 0x42, 0x24, 0x18, 0x18, 0x24, 0x42, 0x81)
    return rows


def build():
    """The 2048 bytes."""
    cards = {}
    for code in range(32, 127):
        cards[code - 32] = ascii_card(code)
    cards[0] = (0,) * 8                          # the space is blank whatever the font draws
    cards[gen_boot.SOLID_CARD] = (0xFF,) * 8
    for n, b in VHALF.items():
        cards[n] = (b,) * 8
    boot = gen_boot.boot_cards()
    used_bits = {p[0] for n, p in boot.items() if n in gen_boot.VLINE_CARDS}
    spare = [b for b in VLINE_BITS if b not in used_bits]
    for n in gen_boot.VLINE_CARDS:
        cards[n] = (boot[n] if n in boot else (spare.pop(0),) * 8)
    for n, row in zip(gen_boot.HLINE_CARDS, HLINE_ROWS):
        cards[n] = tuple(0xFF if i == row else 0 for i in range(8))
    for n, rows in HHALF.items():
        cards[n] = rows
    for n, p in boot.items():
        if n in cards and cards[n] != p:
            raise ValueError("boot card %d clashes with the reserved shape" % n)
        cards[n] = p
    data = gen_boot.still_bytes()
    pad = (0x81, 0x42, 0x24, 0x18, 0x18, 0x24, 0x42, 0x81)      # behind the last byte: nothing reads it
    for k in range((len(data) + 7) // 8):
        n = gen_boot.DATA_CARD + k
        rows = tuple(data[8 * k:8 * k + 8])
        rows += pad[len(rows):]
        if n in cards or card_class(rows) != "glyph":
            raise ValueError("the picture's bytes do not fit card %d" % n)
        cards[n] = rows
    k = 0
    for n in range(256):
        if n not in cards:
            cards[n] = filler(k)
            k += 1
    out = bytearray()
    for n in range(256):
        out += bytes(cards[n])
    return bytes(out)


def main(argv):
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    with open(argv[1], "wb") as f:
        f.write(build())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
