#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
"""Brand data for the open Intellivision Executive, generated at build time (never committed):

  gen_boot.py inc OUT.inc    boot_data.inc: the palette, the frame count, the hold and the per-frame BACKTAB commands of the boot animation

The animation is the reliaBIOS Grow boot: the L2 mark's four bars grow in, then the wordmark fades up in four steps (palette P2, "Phosphor": mark green on black, word dark green to white),
played at the brand's full length (0.975 s of motion: 60 frames at 60 Hz) and held 30 frames (0.5 s). Nothing here is read from a console maker's ROM or art. The font is the brand's one OFL
pixel font (branding/fonts/, glyph bitmaps from branding/options/src/brand_core.py), the mark is the four L2 bars, the timings are the Grow constants.

The STIC draws the picture from BACKTAB cards of the graphics ROM (GRAM is not needed): every cell the mark or the word covers is a pattern of 8 bytes, and `boot_cards()` says which graphics
ROM card number holds which pattern, so gen_grom.py can put them there and the Executive can name them. A pattern whose shape the graphics ROM's card classes reserve a number for (a solid fill,
a half, a single vertical line: takes that number, so the open image carries its own class table. The mark's bars are drawn two cells at a time (a cell and the one a row below it
change together: `mark_pairs`), and the free card numbers are handed out so that the lower cell's card is the upper cell's plus one wherever both are ordinary glyph cards (`boot_cards`), which lets the
packed stream carry one card number for a pair. Standard library only."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "branding", "options", "src"))
import brand_core as brand  # noqa: E402

COLS, ROWS = 20, 12                        # the BACKTAB
BACKTAB = 0x200                            # its first cell's address
SCREEN_W = COLS * 8
MARK_DX, MARK_DY = 48, 6                   # the 64 grid's origin on screen: the bars' ink spans x 52..107 (centred on 80), y 12..63
WORD_Y = 72                                # top pixel row of the wordmark
HOLD = 30                                  # frames the finished picture stays up: 0.5 s at 60 Hz
FRAMES = brand.beat_frame(brand.WORD_T + 3 * brand.WORD_STEP) + 1   # frames with a record: 0 to the word's last step (60)
# STIC foreground colours of the four palette entries (colour-stack mode, bits 0-2, so the eight primaries only): dark green, green, yellow (the nearest to the brand's light green), white.
PALETTE = (4, 5, 6, 7)
MARK_COLOUR = 1                            # palette index of the mark: green
FIRST_FREE_CARD = 96                       # first graphics ROM card the boot art may take (ASCII is 0-94, the solid fill 95)
# Cards the graphics ROM's class table reserves: the numbers whose class a boot pattern of that shape must take.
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


def mark_image(f):
    """Pixels {(x, y): 1} of the mark's bars at frame f."""
    img = {}
    for i, (x0, y0, w, h) in enumerate(bar_rects()):
        _blit(img, x0, y0, brand.bar_width(i, brand.RECTS[i][2], f / brand.FPS), h)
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


def frame_states():
    """Per frame f in 0..FRAMES-1: {cell: (pattern, palette index)}: the mark (palette MARK_COLOUR) and, from the word's first step, the wordmark in that step's colour."""
    word = cells_of(word_image())
    out = []
    for f in range(FRAMES):
        state = {c: (p, MARK_COLOUR) for c, p in cells_of(mark_image(f)).items()}
        step = brand.word_step_frame(f)
        if step >= 0:
            for c, p in word.items():
                assert c not in state, "the wordmark overlaps the mark"
                state[c] = (p, step)
        out.append(state)
    return out


def _changes():
    """Per frame: [(cell, pattern, palette index)] the cells whose pattern or colour changes from the frame before (frame -1 is an empty screen)."""
    prev, out = {}, []
    for st in frame_states():
        out.append([(c, st[c][0], st[c][1]) for c in sorted(st) if prev.get(c) != st[c]])
        prev = st
    return out


PAIR_STEP = 20                             # the lower cell of a pair sits one BACKTAB row (20 cells) below the upper


def mark_pairs(cs):
    """Split one frame's changes [(cell, x, ci)] into (pairs, rest): a pair is a mark cell and the cell PAIR_STEP below it, both in the mark's colour, changing in the same frame;
    each pair is (upper cell, upper x, lower x); the rest are the other changes."""
    d = {c: (x, ci) for c, x, ci in cs}
    pairs, used = [], set()
    for c in sorted(d):
        if c in used or c + PAIR_STEP not in d or c + PAIR_STEP in used:
            continue
        if d[c][1] == MARK_COLOUR and d[c + PAIR_STEP][1] == MARK_COLOUR:
            pairs.append((c, d[c][0], d[c + PAIR_STEP][0]))
            used |= {c, c + PAIR_STEP}
    return pairs, [(c, x, ci) for c, x, ci in cs if c not in used]


def boot_cards():
    """{card number: 8 row bytes} of every graphics ROM card the animation draws with, in the numbers the Executive uses.
    Reserved shapes take their reserved number. The other (glyph) patterns take free numbers from FIRST_FREE_CARD up in chains: where a pair's upper pattern and lower pattern are both glyphs,
    the lower takes the number after the upper (a pattern that is the lower of one pair and the upper of another continues the chain), so the stream needs no second card number there."""
    patterns, succ = [], {}
    for frame in _changes():
        for c, p, ci in frame:
            if p not in patterns:
                patterns.append(p)
        for c, pa, pb in mark_pairs(frame)[0]:
            if card_class(pa) == "glyph" and card_class(pb) == "glyph":
                assert succ.setdefault(pa, pb) == pb, "a pattern with two successors"
    assert len(set(succ.values())) == len(succ), "a pattern with two predecessors"
    cards, free, vlines = {}, [n for n in range(FIRST_FREE_CARD, 256) if n not in RESERVED], list(VLINE_CARDS)
    for p in patterns:
        cls = card_class(p)
        if cls == "solid":
            n = SOLID_CARD
        elif cls == "vertical half":
            n = VHALF_CARDS[0] if p[0] == 0xF0 else VHALF_CARDS[1]
        elif cls == "horizontal half":
            n = HHALF_CARDS[0] if p[0] == 0xFF else HHALF_CARDS[1]
        elif cls == "vertical line":
            n = vlines.pop(0)
        elif cls == "glyph":
            if p in cards.values() or p in succ.values():
                continue                   # a chain's later link: numbered with its head
            chain = [p]
            while chain[-1] in succ:
                chain.append(succ[chain[-1]])
            i = next(i for i in range(len(free)) if free[i:i + len(chain)] == list(range(free[i], free[i] + len(chain))) and len(free[i:i + len(chain)]) == len(chain))
            for k, q in enumerate(chain):
                cards[free[i + k]] = q
            del free[i:i + len(chain)]
            continue
        else:
            raise ValueError("boot pattern of class %s has no card number" % cls)
        cards[n] = p
    return cards


def frame_commands():
    """Per frame: [(cell, card number, palette index)] the cells whose card or colour changes from the frame before (frame -1 is an empty screen)."""
    by_pattern = {p: n for n, p in boot_cards().items()}
    return [[(c, by_pattern[p], ci) for c, p, ci in frame] for frame in _changes()]


def _elements(cs):
    """One frame's commands as elements: a run of two or more cells (three words against four) with consecutive numbers and card numbers (the wordmark's colour steps) is one element, else a single cell each.
    Each element is (cell, value, count) with value = card << 2 | colour; the cells are cell + k and the values value + 4 k."""
    out, i = [], 0
    while i < len(cs):
        j = i
        while j + 1 < len(cs) and cs[j + 1][0] == cs[j][0] + 1 and cs[j + 1][1] == cs[j][1] + 1 and cs[j + 1][2] == cs[j][2]:
            j += 1
        n = j - i + 1
        out.append((cs[i][0], cs[i][1] << 2 | cs[i][2], n))
        i += n
    return out


def _bases():
    """The mark's upper cells sit on a few BACKTAB rows and in a window of at most 8 columns: (the column of the window's left edge, the sorted rows)."""
    cells = [p[0] for f in frame_commands() for p in mark_pairs(f)[0]]
    cols = [c % COLS for c in cells]
    left = min(cols)
    assert max(cols) - left < 8, "the mark's cells span more than 8 columns"
    rows = sorted({c // COLS for c in cells})
    assert len(rows) <= 4, "the mark's cells span more than 4 rows"
    return left, rows


def pair_table():
    """The distinct (upper card, lower card) pairs the mark's cells take, in the order they first occur."""
    seen = []
    for f in frame_commands():
        for cell, a, b in mark_pairs(f)[0]:
            if (a, b) not in seen:
                seen.append((a, b))
    return seen


def word_step():
    """The wordmark's colour steps: (first cell, first card, cell count). Every step rewrites the same run of cells, one card after another, in the next colour."""
    steps = set()
    for f in frame_commands():
        rest = mark_pairs(f)[1]
        if rest:
            steps.add((rest[0][0], rest[0][1], len(rest)))
            assert [(c, k) for c, k, _ in rest] == [(rest[0][0] + i, rest[0][1] + i) for i in range(len(rest))], "a wordmark step is not a run of consecutive cards"
            assert len({ci for _, _, ci in rest}) == 1
    assert len(steps) == 1, "the wordmark's steps differ in more than their colour"
    return steps.pop()


def packed_words():
    """The animation's stream (read by `play` in exec.s): one word an element, 5 bits of kind (above), the rest the cell or a count.
    - A pair (kind = its index in `pair_table`, below N = len(pair_table)): bits 3-4 the row (an index into the rows `_bases` gives), bits 0-2 the column from the window's left edge; the upper cell is that
      cell, the lower the cell 20 on. The elements of a frame are in ascending cell order, so an element whose cell is not above the one before it starts the next frame.
    - Kind N, a skip: the low 5 bits are the number of frames with no change (each is one wait). Kind N + 1, a wordmark step: one wait, then the step's colour in the low bits.
    - Kind N + 2: the end. After a skip or a step the next element always starts a frame."""
    left, rows = _bases()
    table = pair_table()
    n = len(table)
    assert n + 2 < 32
    sw = word_step()
    words, f, last = [], 0, None
    cmds = frame_commands()
    while f < len(cmds):
        if not cmds[f]:
            k = 0
            while f < len(cmds) and not cmds[f] and k < 31:
                k, f = k + 1, f + 1
            words.append(n << 5 | k)
            last = None
            continue
        pairs, rest = mark_pairs(cmds[f])
        if rest:
            assert not pairs and len(rest) == sw[2], "a frame mixes the mark and the wordmark"
            assert rest[0][0] == sw[0] and rest[0][1] == sw[1]
            words.append((n + 1) << 5 | rest[0][2])
            last = None
        else:
            cells = [c for c, _, _ in pairs]
            assert cells == sorted(cells)
            assert last is None or cells[0] <= last, "a frame would read as a continuation of the one before it"
            for cell, a, b in pairs:
                words.append(table.index((a, b)) << 5 | rows.index(cell // COLS) << 3 | (cell % COLS - left))
            last = cells[-1]
        f += 1
    words.append((n + 2) << 5)
    return words


def build_inc():
    words = packed_words()
    left, rows = _bases()
    table = pair_table()
    wcell, wcard, wn = word_step()
    out = ["; SPDX-License-Identifier: MPL-2.0",
           "; Generated by intv/gen_boot.py (intv/build.sh writes it into its temp dir at every build); never committed.",
           "; Brand data for the boot animation: the frame count, the hold, the pair table, the rows and the packed stream (see packed_words in gen_boot.py).",
           "BR_FRAMES equ %d" % FRAMES, "BR_HOLD equ %d" % HOLD, "BR_MARK_COLOUR equ %d" % MARK_COLOUR, "BR_WORDS equ %d" % len(words),
           "BR_PAIRS equ %d" % len(table), "BR_WORD_CELL equ %d" % wcell, "BR_WORD_CARD equ %d" % wcard, "BR_WORD_N equ %d" % wn, "",
           "br_rows:", "        word    " + ",".join(str(BACKTAB + r * COLS + left) for r in rows), "br_pairs:"]
    for a, b in table:
        out.append("        word    %d,%d" % (a << 2, b << 2))
    out.append("br_frames:")
    for i in range(0, len(words), 8):
        out.append("        word    " + ",".join(str(w) for w in words[i:i + 8]))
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
