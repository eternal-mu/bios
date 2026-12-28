# SPDX-License-Identifier: MPL-2.0
"""The program's card table into graphics RAM, on the committed images (or INTV_EXEC / INTV_GROM) run from reset by machine.py."""
import os
import unittest

import machine

HERE = os.path.dirname(os.path.abspath(__file__))


def _read(env, name):
    with open(os.environ.get(env) or os.path.join(HERE, "prebuilt", name), "rb") as f:
        return f.read()


IMAGE = _read("INTV_EXEC", "exec.bin")
GROM = _read("INTV_GROM", "grom.bin")
GRAM = 0x3800
PICTURES, TABLE, OTHER, MARK = 0x5100, 0x5200, 0x5300, 0x0230


def picture(i):
    """Program picture i: eight rows with no symmetry."""
    return [(i * 37 + r * r * 11 + r + 1) & 0xFF for r in range(8)]


def mirror(rows):
    return [int(f"{r:08b}"[::-1], 2) for r in rows]


def flip(rows):
    return rows[::-1]


def invert(rows):
    return [r ^ 0xFF for r in rows]


def rotate(rows):
    """A quarter turn clockwise."""
    return [sum((rows[7 - x] >> (7 - y) & 1) << (7 - x) for x in range(8)) for y in range(8)]


def grom(i):
    return list(GROM[8 * i:8 * i + 8])


def entry(i=0, *, inv=False, up=False, mir=False, rot=False, from_grom=False, from_gram=False, plus64=False, repeat=0):
    f = rot << 3 | from_grom << 4 | plus64 << 5 | from_gram << 6 | repeat << 7
    w = i << 1 | inv << 7 | up << 8 | mir << 9
    return (w | 1, f) if f else (w,)


def table(*entries, count=None):
    words = [w for e in entries for w in e]
    return [len(entries) if count is None else count] + words


def cart(header=None, program=(0x00AF,), other=None):
    extra = {PICTURES + 8 * i + r: v | 0x100 for i in range(70) for r, v in enumerate(picture(i))}  # only the low byte counts
    extra.update({machine.HDR + 6: PICTURES & 0xFF, machine.HDR + 7: PICTURES >> 8})
    for base, words in ((TABLE, header), (OTHER, other)):
        extra.update({base + i: w for i, w in enumerate(words or [])})
    if header is not None:
        extra.update({machine.HDR + 8: TABLE & 0xFF, machine.HDR + 9: TABLE >> 8})
    return machine.cartridge(program=program, extra=extra)


def call(entry_point, reg, r5=None):
    """A program that calls entry_point with `jsr reg`, marks its return and goes to the idle loop."""
    load = () if r5 is None else (0x001, 0x2BD, r5 & 0xFF, r5 >> 8)        # mvii r5 (with sdbd)
    jsr = (0x004, (reg - 4) << 8 | entry_point >> 10 << 2, entry_point & 0x3FF)
    return load + jsr + (0x280, MARK, 0x008, 0x240, MARK, 0x004, 0x310, 0x0A9)


def cards(m, n=64):
    return [[m.mem.get(GRAM + 8 * c + r, 0) & 0xFF for r in range(8)] for c in range(n)]


class Watched(dict):
    """Memory that notes, at each write to graphics RAM, whether interrupts were off and how long ago the last one was taken."""

    machine = None

    def __init__(self, *a):
        super().__init__(*a)
        self.writes = []

    def __setitem__(self, address, value):
        m = self.machine
        if m is not None and GRAM <= address < GRAM + 0x200:
            self.writes.append((m.cpu.ie, m.cpu.cycles - (m.next_frame - machine.FRAME)))
        super().__setitem__(address, value)


def watch(m):
    m.mem = m.cpu.mem = Watched(m.mem)
    m.mem.machine = m
    return m


def title(c, watched=False):
    m = machine.Machine(IMAGE, c)
    if watched:
        watch(m)
    m.mem.update({0x3000 + i: b for i, b in enumerate(GROM)})       # the graphics ROM, which the machine does not map itself
    m.frames(10)                            # the boot clears $01FE and $01FF with the RAM: they are ports on the machine
    for pad in machine.PADS:
        m.mem[pad] = machine.RELEASED
    m.frames(120)
    return m


def press(m):
    m.mem[machine.PADS[1]] = 0x5F           # the top button ends the title
    m.frames(3)
    m.mem[machine.PADS[1]] = machine.RELEASED
    m.frames(20)
    return m


ZERO = [0] * 8


class PictureForm(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        t = table(entry(1), entry(1, mir=True), entry(1, up=True), entry(1, inv=True), entry(1, rot=True),
                  entry(1, mir=True, up=True, inv=True, rot=True),
                  entry(33, from_grom=True), entry(1, from_gram=True, up=True), entry(1, plus64=True),
                  entry(2, mir=True, repeat=2), entry(6, from_grom=True, plus64=True), count=12)
        cls.cards = cards(title(cart(t)))

    def check(self, c, rows):
        self.assertEqual(self.cards[c], rows)

    def test_the_programs_own_picture(self):
        self.check(0, picture(1))

    def test_mirrored(self):
        self.check(1, mirror(picture(1)))

    def test_upside_down(self):
        self.check(2, flip(picture(1)))

    def test_inverted(self):
        self.check(3, invert(picture(1)))

    def test_turned(self):
        self.check(4, rotate(picture(1)))

    def test_all_four_in_order(self):
        self.check(5, rotate(invert(flip(mirror(picture(1))))))

    def test_from_the_graphics_rom(self):
        self.check(6, grom(33))

    def test_from_an_earlier_card(self):
        self.check(7, flip(mirror(picture(1))))

    def test_picture_64_and_up(self):
        self.check(8, picture(65))

    def test_a_repeating_entry(self):
        self.assertEqual(self.cards[9:12], [mirror(picture(i)) for i in (2, 3, 4)])

    def test_nothing_past_the_count(self):
        self.assertEqual(self.cards[12:], [ZERO] * 52)

    def test_graphics_rom_card_64_and_up(self):
        self.assertEqual(cards(title(cart(table(entry(6, from_grom=True, plus64=True)))), 1), [grom(70)])



def turned(rows, *, mir=False, up=False, inv=False, rot=False):
    """The order: mirrored, upside down, inverted, then a quarter turn."""
    rows = mirror(rows) if mir else rows
    rows = flip(rows) if up else rows
    rows = invert(rows) if inv else rows
    return rotate(rows) if rot else rows


COMBOS = [dict(mir=bool(k & 1), up=bool(k & 2), inv=bool(k & 4), rot=bool(k & 8)) for k in range(16)]


class EveryTransform(unittest.TestCase):
    def test_every_combination_from_the_programs_pictures(self):
        got = cards(title(cart(table(*[entry(5, **c) for c in COMBOS]))), 16)
        for k, combo in enumerate(COMBOS):
            with self.subTest(**combo):
                self.assertEqual(got[k], turned(picture(5), **combo))

    def test_every_combination_from_the_graphics_rom(self):
        got = cards(title(cart(table(*[entry(40, from_grom=True, **c) for c in COMBOS]))), 16)
        for k, combo in enumerate(COMBOS):
            with self.subTest(**combo):
                self.assertEqual(got[k], turned(grom(40), **combo))


class Repeats(unittest.TestCase):
    def test_eight_turned_cards_from_the_programs_pictures(self):
        got = cards(title(cart(table(entry(10, rot=True, inv=True, repeat=7), count=8))), 9)
        self.assertEqual(got, [turned(picture(10 + i), rot=True, inv=True) for i in range(8)] + [ZERO])

    def test_from_the_graphics_rom_from_card_128_up(self):
        got = cards(title(cart(table(entry(3, from_grom=True, from_gram=True, up=True, repeat=2), count=3))), 3)
        self.assertEqual(got, [flip(grom(131 + i)) for i in range(3)])

    def test_from_earlier_cards(self):
        t = table(entry(1, repeat=1), entry(0, from_gram=True, mir=True, repeat=1), count=4)
        got = cards(title(cart(t)), 4)
        self.assertEqual(got, [picture(1), picture(2), mirror(picture(1)), mirror(picture(2))])

    def test_the_count_cuts_a_repeat(self):
        got = cards(title(cart(table(entry(1, repeat=7), count=3))), 6)
        self.assertEqual(got, [picture(1), picture(2), picture(3), ZERO, ZERO, ZERO])

    def test_a_count_above_64_stops_at_64(self):
        m = title(cart(table(*[entry(0, repeat=7)] * 10, count=200)), watched=True)
        self.assertEqual(cards(m)[56:], [picture(i) for i in range(8)])
        self.assertEqual(len(m.mem.writes), 64 * 8)


class DrawnForms(unittest.TestCase):
    """The path, column and block forms are not written: a blank card each, and the next entry is read from the right word."""

    def test_each_leaves_a_blank_card_and_the_entries_after_it_load(self):
        for name, f in (("path", 1), ("column", 2), ("block", 4), ("path with every bit", 0x3FF)):
            with self.subTest(form=name):
                got = cards(title(cart(table((0x3FF, f), entry(2), count=2))), 3)
                self.assertEqual(got, [ZERO, picture(2), ZERO])


class Screen(unittest.TestCase):
    def test_1f35_keeps_the_screen(self):
        mark = (0x001, 0x240, 0x200, 0x004, 0x310, 0x0A9)        # one screen word, then the loop: the program's own picture
        program = call(0x1F35, 4, OTHER)
        m = press(title(cart(table(), program, table(entry(3, rot=True)))))
        before = press(title(cart(table(), program, table())))
        self.assertEqual(m.mem.get(MARK), 1)
        self.assertEqual(m.screen(), before.screen())

    def test_the_cards_are_there_when_the_code_after_the_title_runs(self):
        c = cart(table(entry(1)))
        c[machine.HDR + 0x0C] = 0x80
        after = machine.TITLE + 6                                   # behind "TEST" and its zero
        for i, w in enumerate((0x280, GRAM & 0x3FF)):
            c[after + i] = w
        # mvi $3800,r0 (through SDBD, as an address above 10 bits takes), store it, and go on: r5 returns to the key wait
        words = (0x001, 0x2BC, GRAM & 0xFF, GRAM >> 8, 0x2A0, 0x240, MARK, 0x0AF)
        for i, w in enumerate(words):
            c[after + i] = w
        self.assertEqual(press(title(c)).mem.get(MARK, 0) & 0xFF, picture(1)[0])

    def test_graphics_ram_is_written_with_the_display_off(self):
        """No interrupt, so no display enable strobe, for more than a frame before the first write."""
        m = title(cart(table(entry(1), entry(2, rot=True))), watched=True)
        self.assertEqual(len(m.mem.writes), 16)
        for ie, since in m.mem.writes:
            self.assertFalse(ie)
            self.assertGreater(since, machine.FRAME)


class NoFill(unittest.TestCase):
    def test_no_table_leaves_graphics_ram_alone(self):
        self.assertEqual(cards(press(title(cart()))), [ZERO] * 64)

    def test_an_empty_table(self):
        self.assertEqual(cards(press(title(cart(table())))), [ZERO] * 64)

    def test_a_table_outside_the_cartridge(self):
        c = cart()
        c[machine.HDR + 8], c[machine.HDR + 9] = 0x00, 0x02        # RAM
        self.assertEqual(cards(press(title(c))), [ZERO] * 64)


class Entries(unittest.TestCase):
    def test_1f35_loads_the_callers_table(self):
        m = press(title(cart(table(entry(1)), call(0x1F35, 4, OTHER), table(entry(3), entry(4)))))
        self.assertEqual(m.mem.get(MARK), 1)
        self.assertEqual(cards(m, 3), [picture(3), picture(4), ZERO])

    def test_1f2f_loads_the_headers_table(self):
        m = title(cart(table(entry(1)), call(0x1F2F, 5)))
        for r in range(8):
            m.mem[GRAM + r] = 0
        press(m)
        self.assertEqual(m.mem.get(MARK), 1)
        self.assertEqual(cards(m, 1), [picture(1)])

    def test_the_hook_is_as_before(self):
        m = press(title(cart(table(), call(0x1F35, 4, OTHER), table(entry(3)))))
        before = press(title(cart()))
        self.assertEqual([m.mem[0x100], m.mem[0x101]], [before.mem[0x100], before.mem[0x101]])


if __name__ == "__main__":
    unittest.main()
