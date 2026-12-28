# SPDX-License-Identifier: MPL-2.0
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gen_boot as gb  # noqa: E402
import gen_grom as gg  # noqa: E402


class GenGrom(unittest.TestCase):
    def setUp(self):
        self.rom = gg.build()

    def test_size_is_256_cards_of_8_bytes(self):
        self.assertEqual(len(self.rom), 2048)

    def test_class_table_of_the_reserved_cards(self):
        cls = [gb.card_class(self.rom[i * 8:i * 8 + 8]) for i in range(256)]
        self.assertEqual(cls[0], "blank")
        self.assertEqual(cls[95], "solid")
        self.assertEqual({cls[164], cls[165]}, {"vertical half"})
        self.assertEqual(set(cls[192:196]), {"vertical line"})
        self.assertEqual(set(cls[204:208]), {"horizontal line"})
        self.assertEqual({cls[208], cls[209]}, {"horizontal half"})
        reserved = {0, 95, 164, 165, 208, 209} | set(range(192, 196)) | set(range(204, 208))
        for i in range(256):
            if i not in reserved:
                self.assertEqual(cls[i], "glyph", i)

    def test_ascii_cards_are_not_blank_except_space(self):
        for code in range(33, 127):
            self.assertNotEqual(gb.card_class(self.rom[(code - 32) * 8:(code - 32) * 8 + 8]), "blank", code)


class GenBoot(unittest.TestCase):
    def test_the_picture_is_up_as_long_as_the_brand_grow_and_half_a_second(self):
        self.assertEqual(gb.HOLD, 30)
        self.assertEqual(gb.SHOWN, 88)

    def test_the_picture_is_the_mark_and_the_word_in_its_last_step(self):
        states = gb.picture()
        mark = gb.cells_of(gb.mark_image())
        word = gb.cells_of(gb.word_image())
        self.assertEqual(states, {**{c: (p, gb.MARK_COLOUR) for c, p in mark.items()}, **{c: (p, 3) for c, p in word.items()}})

    def test_palette_is_what_the_executive_assumes(self):
        self.assertEqual(gb.PALETTE, (4, 5, 6, 7))

    def test_boot_cards_are_the_pictures_and_keep_their_class(self):
        cards = gb.boot_cards()
        self.assertEqual(set(cards.values()), {p for p, _ in gb.picture().values()})
        rom = gg.build()
        for num, pattern in cards.items():
            self.assertLess(num, 256)
            self.assertEqual(gb.card_class(rom[num * 8:num * 8 + 8]), gb.card_class(pattern), num)
            self.assertEqual(list(rom[num * 8:num * 8 + 8]), list(pattern))

    def decode(self):
        """The player's rules (exec_title.s `play`): bytes from the graphics ROM, from BR_CELL, while the cell is under BR_END: under 95 skips that many cells, else it is a card. A zero moves
        to the next colour and one cell on, so that any bytes at all come to the end."""
        rom, at = gg.build(), gb.DATA_CARD * 8
        cell, colour, screen = gb.still_cell(), gb.MARK_COLOUR, {}
        while cell < max(gb.picture()) + 1:
            b = rom[at]
            at += 1
            if b == 0:
                colour = gb.WORD_COLOUR
                cell += 1
            elif b < 95:
                cell += b
            else:
                screen[cell] = (b, colour)
                cell += 1
        return screen, at

    def test_the_bytes_in_the_graphics_rom_decode_to_the_picture(self):
        by_pattern = {p: n for n, p in gb.boot_cards().items()}
        screen, end = self.decode()
        self.assertEqual(screen, {c: (by_pattern[p], ci) for c, (p, ci) in gb.picture().items()})
        self.assertEqual(end, gb.DATA_CARD * 8 + len(gb.still_bytes()))

    def test_the_bytes_fill_spare_cards_that_keep_the_filler_class(self):
        self.assertLessEqual(gb.DATA_CARD * 8 + len(gb.still_bytes()), 2048)
        rom, cards = gg.build(), gb.boot_cards()
        for n in range(gb.DATA_CARD, 256):
            self.assertNotIn(n, cards)
            self.assertEqual(gb.card_class(rom[n * 8:n * 8 + 8]), "glyph", n)

    def test_inc_header_constants(self):
        text = gb.build_inc()
        self.assertIn("BR_SHOWN equ 88", text)
        self.assertIn("BR_DATA equ %d" % (0x3000 + gb.DATA_CARD * 8), text)
        self.assertIn("BR_END equ %d" % (0x200 + max(gb.picture()) + 1), text)


if __name__ == "__main__":
    unittest.main()
