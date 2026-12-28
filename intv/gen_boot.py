#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
"""Brand data for the open Intellivision Executive, generated at build time (never committed):

  gen_boot.py inc OUT.inc    boot_data.inc: how long the startup picture is up, and the picture as a short stream of BACKTAB runs

The startup is a still picture: the last frame of the reliaBIOS Grow boot, the L2 mark's four bars above the wordmark (palette P2, "Phosphor": mark green on black, word white), up for the Grow's
whole length (0.975 s of motion and the half-second hold). The system does not move it: the words the motion took hold the program's graphics loader. Nothing here is read from a console maker's ROM
or art. The font is the brand's one OFL pixel font (branding/fonts/, glyph bitmaps from branding/options/src/brand_core.py), the mark is the four L2 bars, the length is the Grow constants'.

The STIC draws the picture from BACKTAB cards of the graphics ROM (GRAM is not needed): every cell the mark or the word covers is a pattern of 8 bytes, and `boot_cards()` says which graphics
ROM card number holds which pattern, so gen_grom.py can put them there and the Executive can name them. A pattern whose shape the graphics ROM's card classes reserve a number for (a solid fill,
a half, a single vertical line) takes that number, so the open image carries its own class table. The bytes that say which card goes in which cell sit in spare cards of the graphics ROM too
(still_bytes): the Executive reads them there. Standard library only."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "branding", "options", "src"))
import brand_core as brand  # noqa: E402

COLS, ROWS = 20, 12                        # the BACKTAB
BACKTAB = 0x200                            # its first cell's address
SCREEN_W = COLS * 8
MARK_DX, MARK_DY = 48, 6                   # the 64 grid's origin on screen: the bars' ink spans x 52..107 (centred on 80), y 12..63
WORD_Y = 72                                # top pixel row of the wordmark
HOLD = 30                                  # frames the finished picture is held after the Grow's motion: 0.5 s at 60 Hz
SHOWN = brand.beat_frame(brand.WORD_T + 3 * brand.WORD_STEP) - 1 + HOLD    # frames the picture is up (88): the Grow's pictures and the hold
# STIC foreground colours of the four palette entries (colour-stack mode, bits 0-2, so the eight primaries only): dark green, green, yellow (the nearest to the brand's light green), white.
PALETTE = (4, 5, 6, 7)
MARK_COLOUR = 1                            # palette index of the mark: green
WORD_COLOUR = 3                            # of the wordmark: white, the Grow's last step
FIRST_FREE_CARD = 96                       # first graphics ROM card the boot art may take (ASCII is 0-94, the solid fill 95)
SKIP_BELOW = 95                            # a picture byte under this skips that many cells; any other is a card, and no card under 95 is drawn
DATA_CARD = 248                            # the first of the graphics ROM's spare cards that carry the picture's bytes (the Executive has no room for them)
GROM = 0x3000                              # the graphics ROM's address# Cards the graphics ROM's class table reserves: the numbers whose class a boot pattern of that shape must take.
SOLID_CARD, VHALF_CARDS, VLINE_CARDS, HLINE_CARDS, HHALF_CARDS = 95, (164, 165), (192, 193, 194, 195), (204, 205, 206, 207), (208, 209)
RESERVED = set([SOLID_CARD] + list(VHALF_CARDS) + list(VLINE_CARDS) + list(HLINE_CARDS) + list(HHALF_CARDS))


def card_class(rows):
    """A card's class by its eight rows: by the rule the graphics ROM's class table follows."""
    if all(b == 0 for b in rows):
        return "blank"
    if all(b == 0xFF for b in rows):
        return "solid"
    if all(b == rows[0] for b in rows):
        return "vertical half" if rows[0] in (0xF0, 0x0F) else "vertical line" if bin(rows[0]).count("1") == 1 else "glyph"
    if list(rows[:4]) == [0xFF] * 4 and list(rows[4:]) == [0] * 4 or list(rows[:4]) == [0] * 4 and list(rows[4:]) == [0xFF] * 4:
        return "horizontal half"
    if sum(1 for b in rows if b == 0xFF) == 1 and sum(1 for b in rows if b == 0) == 7:
        return "horizontal line"
    return "glyph"


def bar_rects():
    """The four bars on screen: (x0, y0, full width, height)."""
    return [(x + MARK_DX, y + MARK_DY, w, h) for x, y, w, h in brand.RECTS]


def word_origin():
    rows = brand.word_rows()
    return (SCREEN_W - len(rows[0])) // 2, WORD_Y


def _blit(img, x0, y0, w, h):
    for y in range(y0, y0 + h):
        for x in range(x0, x0 + w):
            img[(x, y)] = 1


def mark_image():
    """Pixels {(x, y): 1} of the mark's four full bars."""
    img = {}
    for x0, y0, w, h in bar_rects():
        _blit(img, x0, y0, w, h)
    return img


def word_image():
    wx, wy = word_origin()
    return {(wx + x, wy + y): 1 for y, r in enumerate(brand.word_rows()) for x, c in enumerate(r) if c == "X"}


def cells_of(img):
    """{cell index: 8 row bytes} for every BACKTAB cell the image touches."""
    cells = {}
    for (x, y), _ in img.items():
        idx = (y // 8) * COLS + x // 8
        rows = cells.setdefault(idx, [0] * 8)
        rows[y % 8] |= 0x80 >> (x % 8)
    return {k: tuple(v) for k, v in cells.items()}


def picture():
    """{cell: (pattern, palette index)} of the startup picture."""
    out = {c: (p, MARK_COLOUR) for c, p in cells_of(mark_image()).items()}
    for c, p in cells_of(word_image()).items():
        assert c not in out, "the wordmark overlaps the mark"
        out[c] = (p, WORD_COLOUR)
    return out


def _reserved_card(pattern, vlines):
    """The number the class table gives a pattern of this shape, or None for a "glyph"."""
    cls = card_class(pattern)
    if cls == "glyph":
        return None
    if cls == "solid":
        return SOLID_CARD
    if cls == "vertical half":
        return VHALF_CARDS[0] if pattern[0] == 0xF0 else VHALF_CARDS[1]
    if cls == "horizontal half":
        return HHALF_CARDS[0] if pattern[0] == 0xFF else HHALF_CARDS[1]
    if cls == "vertical line":
        return vlines.pop(0)
    raise ValueError("boot pattern of class %s has no card number" % cls)


def boot_cards():
    """{card number: 8 row bytes} of every graphics ROM card the picture draws with: the wordmark's cells first, then the mark's."""
    pic = picture()
    word = [p for _, (p, ci) in sorted(pic.items()) if ci == WORD_COLOUR]
    mark = [p for _, (p, ci) in sorted(pic.items()) if ci == MARK_COLOUR]
    free = (n for n in range(FIRST_FREE_CARD, 256) if n not in RESERVED)
    vlines = list(VLINE_CARDS)
    cards, numbers = {}, {}
    for p in word + mark:
        if p in numbers:
            continue
        n = _reserved_card(p, vlines)
        numbers[p] = n = next(free) if n is None else n
        cards[n] = p
    return cards


def _cells(colour):
    """[(cell, card)] of one colour, in cell order."""
    by_pattern = {p: n for n, p in boot_cards().items()}
    return [(c, by_pattern[p]) for c, (p, ci) in sorted(picture().items()) if ci == colour]


def still_cell():
    """The first cell the stream draws."""
    return _cells(MARK_COLOUR)[0][0]


def still_bytes():
    """The picture as `play` in exec_title.s reads it from the graphics ROM, from still_cell() up to BR_END (the cell after its last): a byte under SKIP_BELOW skips that many cells, any other is the
    card of the next cell. A zero ends the mark: the cells that follow are the wordmark's colour. It moves one cell on too, so whatever a graphics ROM holds, every byte moves and the end comes."""
    out, at = bytearray(), still_cell()
    for n, colour in enumerate((MARK_COLOUR, WORD_COLOUR)):
        if n:
            out.append(0)
            at += 1
        for cell, card in _cells(colour):
            assert card >= SKIP_BELOW and 0 <= cell - at < SKIP_BELOW
            if cell > at:
                out.append(cell - at)
            out.append(card)
            at = cell + 1
    return bytes(out)


def build_inc():
    mark, word = PALETTE[MARK_COLOUR], PALETTE[WORD_COLOUR]
    out = ["; SPDX-License-Identifier: MPL-2.0",
           "; Generated by intv/gen_boot.py (intv/build.sh writes it into its temp dir at every build); never committed.",
           "; Brand data for the startup picture (see still_bytes in gen_boot.py; gen_grom.py puts the bytes in the graphics ROM).",
           "BR_SHOWN equ %d" % SHOWN, "BR_DATA equ %d" % (GROM + DATA_CARD * 8), "BR_CELL equ %d" % (BACKTAB + still_cell()),
           "BR_END equ %d" % (BACKTAB + max(picture()) + 1), "BR_SKIP equ %d" % SKIP_BELOW,
           "BR_MARK_FG equ %d" % mark, "BR_STEP_FG equ %d" % (word - mark)]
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
