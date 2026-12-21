# SPDX-License-Identifier: MPL-2.0
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "tools"))
import gen_boot as gb  # noqa: E402
import gen_grom as gg  # noqa: E402
card_class = gb.card_class


class GenGrom(unittest.TestCase):
    def setUp(self):
        self.rom = gg.build()

    def test_size_is_256_cards_of_8_bytes(self):
        self.assertEqual(len(self.rom), 2048)

    def test_class_table_of_the_reserved_cards(self):
        cls = [card_class(self.rom[i * 8:i * 8 + 8]) for i in range(256)]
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
            self.assertNotEqual(card_class(self.rom[(code - 32) * 8:(code - 32) * 8 + 8]), "blank", code)


class GenBoot(unittest.TestCase):
    def test_timing_is_the_brand_grow_plus_half_a_second(self):
        self.assertEqual(gb.HOLD, 30)
        self.assertEqual(gb.FRAMES, 60)

    def test_palette_is_what_the_executive_assumes(self):
        self.assertEqual(gb.PALETTE, (4, 5, 6, 7))

    def test_boot_cards_fit_and_keep_their_class(self):
        cards = gb.boot_cards()
        self.assertTrue(cards)
        rom = gg.build()
        for num, pattern in cards.items():
            self.assertGreaterEqual(num, 0)
            self.assertLess(num, 256)
            self.assertEqual(card_class(rom[num * 8:num * 8 + 8]), card_class(pattern), num)
            self.assertEqual(list(rom[num * 8:num * 8 + 8]), list(pattern))

    def test_inc_header_constants(self):
        text = gb.build_inc()
        self.assertIn("BR_FRAMES equ 60", text)
        self.assertIn("BR_HOLD equ 30", text)

    def decode(self):
        """The player's rules (exec.s `play`): an element is a word, kind in bits 5-9. A kind below the pair count is a pair (bits 3-4 the row, bits 0-2 the column; the lower cell 20 on); an element whose cell is
        not above the one before it starts a frame. The next kind is a skip of the low 5 bits in frames, then a wordmark step (a frame of its own: the same run of cards in the colour of the low bits), then the end."""
        words, table = gb.packed_words(), gb.pair_table()
        left, rows = gb._bases()
        wcell, wcard, wn = gb.word_step()
        n = len(table)
        frames, cur, prev, i = [], None, 1 << 10, 0
        while True:
            w = words[i]
            i += 1
            kind = w >> 5
            if kind < n:
                cell = rows[w >> 3 & 3] * gb.COLS + left + (w & 7)
                if cell <= prev:
                    cur = []
                    frames.append(cur)
                a, b = table[kind]
                cur += [(cell, a, gb.MARK_COLOUR), (cell + gb.PAIR_STEP, b, gb.MARK_COLOUR)]
                prev = cell
                continue
            prev = 1 << 10
            if kind == n:
                frames += [[] for _ in range(w & 31)]
            elif kind == n + 1:
                frames.append([(wcell + k, wcard + k, w & 3) for k in range(wn)])
            else:
                self.assertEqual(i, len(words))
                return frames

    def test_packed_stream_decodes_to_the_frame_commands(self):
        self.assertTrue(all(0 <= w <= 0x3FF for w in gb.packed_words()))
        frames = self.decode()
        self.assertEqual([sorted(f) for f in frames], [sorted(tuple(c) for c in f) for f in gb.frame_commands()])
        self.assertEqual(len(frames), gb.FRAMES)

    def test_every_table_word_and_row_fits_a_decle(self):
        for a, b in gb.pair_table():
            self.assertLess(b << 2, 1024)
            self.assertLess(a << 2, 1024)
        left, rows = gb._bases()
        self.assertTrue(all(gb.BACKTAB + r * gb.COLS + left < 1024 for r in rows))

    def test_mark_pairs_takes_a_cell_and_the_cell_below_in_the_mark_colour(self):
        pairs, rest = gb.mark_pairs([(10, 5, gb.MARK_COLOUR), (30, 6, gb.MARK_COLOUR), (11, 7, gb.MARK_COLOUR), (50, 8, 0)])
        self.assertEqual(pairs, [(10, 5, 6)])
        self.assertEqual(rest, [(11, 7, gb.MARK_COLOUR), (50, 8, 0)])

    def test_mark_pairs_leaves_other_colours_alone(self):
        pairs, rest = gb.mark_pairs([(10, 5, 0), (30, 6, 0)])
        self.assertEqual(pairs, [])
        self.assertEqual(len(rest), 2)

    def test_a_pair_is_one_word(self):
        """Every pair is one stream word: the cards come from the pair table."""
        pairs = sum(len(gb.mark_pairs(f)[0]) for f in gb.frame_commands())
        self.assertLessEqual(len(gb.packed_words()), pairs + 12)

    def test_chain_allocation_gives_a_pair_consecutive_cards_when_both_are_glyphs(self):
        by_pattern = {p: n for n, p in gb.boot_cards().items()}
        together = 0
        for frame in gb._changes():
            pairs, _ = gb.mark_pairs(frame)
            for _, a, b in pairs:
                if by_pattern[b] == by_pattern[a] + 1:
                    together += 1
        self.assertGreater(together, 0)

    def test_a_run_of_two_cells_is_one_element(self):
        self.assertEqual(gb._elements([(5, 10, 1), (6, 11, 1)]), [(5, 10 << 2 | 1, 2)])
        self.assertEqual(gb._elements([(5, 10, 1), (7, 11, 1)]), [(5, 10 << 2 | 1, 1), (7, 11 << 2 | 1, 1)])
        self.assertEqual(gb._elements([(5, 10, 1), (6, 11, 2)]), [(5, 10 << 2 | 1, 1), (6, 11 << 2 | 2, 1)])

    def test_packed_stream_is_smaller_than_the_plain_records(self):
        plain = gb.FRAMES + 2 * sum(len(f) for f in gb.frame_commands())
        self.assertLess(len(gb.packed_words()) + 2 * len(gb.pair_table()), plain * 7 // 10)

    def test_every_command_cell_is_on_screen(self):
        for frame in gb.frame_commands():
            for cell, card, ci in frame:
                self.assertLess(cell, 240)
                self.assertLess(card, 256)
                self.assertLess(ci, 4)


if __name__ == "__main__":
    unittest.main()
