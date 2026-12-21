# SPDX-License-Identifier: MPL-2.0
import ast
import math
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gen_boot as g  # noqa: E402

brand = g.brand


class Charset(unittest.TestCase):
    def test_size_and_blank_space(self):
        cs = g.charset()
        self.assertEqual(len(cs), 1024)
        self.assertEqual(cs[:8], bytes(8))

    def test_ascii_order_comes_from_the_brand_font(self):
        cs = g.charset()
        for ch in "A0z@_`~":
            code = ord(ch) - 0x20 if ch < "`" else ord(ch)
            self.assertEqual(cs[code * 8:code * 8 + 8], g.glyph_bytes(brand.FONT[ch]), ch)

    def test_glyph_bytes_leftmost_pixel_is_the_high_bit(self):
        self.assertEqual(g.glyph_bytes(["X......."] + ["........"] * 7)[0], 0x80)
        self.assertEqual(g.glyph_bytes(["......X."] + ["........"] * 7)[0], 0x02)

    def test_graphics_and_the_arrow_are_never_blank(self):
        cs = g.charset()
        for code in list(range(0x40, 0x60)) + [0x7F]:
            self.assertTrue(any(cs[code * 8:code * 8 + 8]), hex(code))

    def test_left_fills_fill_the_pixels_the_bar_renderer_expects(self):
        cs = g.charset()
        for v in range(1, 9):
            glyph = cs[(0x40 + v) * 8:(0x40 + v) * 8 + 8]
            self.assertEqual(set(glyph), {(0xFF << (8 - v)) & 0xFF}, v)

    def test_bad_glyph_shape_is_refused(self):
        with self.assertRaises(AssertionError):
            g.glyph_bytes(["X" * 7] * 8)


class Timing(unittest.TestCase):
    def test_beats_are_the_brand_constants(self):
        self.assertEqual(g.BAR_START, [math.ceil(i * brand.BAR_STAGGER * 60 - 1e-9) for i in range(4)])
        self.assertEqual(g.WORD_STEP_FRAMES, [36, 44, 51, 59])
        self.assertEqual(g.GROW_FRAMES, 18)
        self.assertEqual(g.BOOT_FRAMES, 59 + 1 + 30)

    def test_boot_length_is_the_full_animation_plus_a_hold(self):
        # the last change is WORD_T + 3 * WORD_STEP seconds in: nothing may be cut
        last = math.ceil((brand.WORD_T + 3 * brand.WORD_STEP) * 60 - 1e-9)
        self.assertGreaterEqual(g.BOOT_FRAMES, last + g.HOLD)

    def test_a_changed_brand_constant_changes_the_frames(self):
        with mock.patch.object(brand, "WORD_STEP", 0.25):
            self.assertEqual(g.beat_frame(g.brand_constant("WORD_T") + 3 * g.brand_constant("WORD_STEP")), 81)


class Bars(unittest.TestCase):
    def test_bars_snap_to_cells_inside_the_mark(self):
        cells = g.bar_cells()
        self.assertEqual([(r, c0, n) for r, c0, n, _, _ in cells], [(2, 1, 14), (7, 1, 9), (12, 1, 3), (12, 12, 3)])
        for _, c0, n, _, _ in cells:
            self.assertLessEqual(c0 + n, 16)

    def test_bars_on_one_row_share_a_buffer(self):
        cells = g.bar_cells()
        self.assertEqual(cells[2][3], cells[3][3])
        self.assertEqual(len({c[3] for c in cells}), 3)

    def test_tables_grow_and_end_at_the_full_width(self):
        for i, (_, _, cols, _, _) in enumerate(g.bar_cells()):
            t = g.bar_table(i)
            self.assertEqual(len(t), g.GROW_FRAMES + 1)
            self.assertEqual(t, sorted(t))
            self.assertEqual(t[-1], cols * 8)
            self.assertLessEqual(max(t), 255)

    def test_ease_out_covers_most_of_the_width_early(self):
        t = g.bar_table(0)
        self.assertGreater(t[g.GROW_FRAMES // 2], t[-1] // 2)

    def test_destinations_stay_inside_the_cleared_buffers(self):
        for start, base, dest, cells in g.bar_params():
            self.assertLess(dest + cells, 0x100)
            self.assertLessEqual(dest + cells - (dest // 40) * 40, 40)


class Word(unittest.TestCase):
    def test_bitmap_has_the_brand_ink(self):
        bm = g.word_bitmap()
        rows = brand.word_rows()
        self.assertEqual(len(bm), len(rows))
        ink = sum(bin(b).count("1") for r in bm for b in r)
        self.assertEqual(ink, sum(r.count("X") for r in rows))
        self.assertTrue(all(b & (b >> 1) & 0x55 == 0 for r in bm for b in r))   # pixel value 1 only: never 10 or 11

    def test_bitmap_is_centred_in_a_window(self):
        bm = g.word_bitmap()
        self.assertEqual(g.word_dx() * 2 + len(bm[0]), g.SCREEN_COLS - (g.SCREEN_COLS - len(bm[0])) % 2)

    def test_rows_are_read_one_after_another_and_end_inside_the_cleared_pages(self):
        n = len(g.word_bitmap()[0])
        self.assertEqual(g.WSTRIDE, g.SCREEN_COLS)
        self.assertLessEqual(g.word_dx() + n, g.SCREEN_COLS)                          # the ink stays inside its own 40-byte window


def walk(dl):
    """(opcode, mode, address or None, scanlines) of each entry of an ANTIC list, up to its jump."""
    out, i = [], 0
    while i < len(dl):
        op = dl[i]
        mode = op & 0x0F
        if mode == 1:
            break
        if mode == 0:
            out.append((op, 0, None, ((op >> 4) & 7) + 1))
            i += 1
        elif op & 0x40:
            out.append((op, mode, dl[i + 1] | dl[i + 2] << 8, {2: 8, 7: 16, 0xD: 2}[mode]))
            i += 3
        else:
            out.append((op, mode, None, {2: 8, 7: 16, 0xD: 2}[mode]))
            i += 1
    return out


class DisplayList(unittest.TestCase):
    def test_ends_with_a_jump_to_its_own_start(self):
        dl = g.display_list()
        self.assertEqual(dl[-3:], bytes([0x41, g.DLIST & 255, g.DLIST >> 8]))

    def test_every_line_reads_the_buffers_the_bios_clears(self):
        """Each load-memory-scan entry starts in a cleared page; lines without an address read on from the one before, 40 bytes a mode D or mode 2 line."""
        nxt = None
        for op, mode, addr, lines in walk(g.display_list()):
            if mode == 0:
                continue
            if addr is not None:
                nxt = addr
            width = {2: 40, 7: 20, 0xD: 40}[mode]
            self.assertTrue(any(p <= nxt and nxt + width <= p + 0x100 + (0x100 if p == g.CLEARED[1] - 0x100 else 0) for p in g.CLEARED), hex(nxt))
            nxt += width

    def test_exactly_one_line_raises_a_dli_and_early_enough_for_the_default_dli_to_finish(self):
        lines, dli_at = 0, []
        for op, mode, addr, n in walk(g.display_list()):
            lines += n
            if op & 0x80:
                dli_at.append(lines)
        self.assertEqual(len(dli_at), 1)
        self.assertLessEqual(dli_at[0] + 114, 240)   # OSDLI holds 114 lines and must end before the vertical blank

    def test_the_cart_dependent_text_sits_in_its_own_window_and_the_word_follows_the_bars(self):
        self.assertTrue(0x3C80 <= g.TBUF and g.YBUF + 20 <= 0x3CA8)
        self.assertEqual(g.WSTRIDE, g.SCREEN_COLS)                                  # the word's rows are read one after another
        self.assertGreaterEqual(g.WBUF, max(g.RB) + g.SCREEN_COLS)                  # clear of the bar buffers
        self.assertLessEqual(g.WBUF + g.WSTRIDE * len(g.word_bitmap()), g.CLEARED[1] + 0x100)
        self.assertTrue(all(g.CLEARED[0] <= a < g.CLEARED[0] + 0x100 for a in g.RB))

    def test_scanlines_fit_the_screen(self):
        self.assertLessEqual(sum(n for *_, n in walk(g.display_list())), 192)

    def test_fits_the_loop_that_copies_it(self):
        self.assertLessEqual(len(g.display_list()), 128)   # ldx #n-1 ... bpl


class Palette(unittest.TestCase):
    def test_p2_is_read_from_make_options(self):
        src = open(os.path.join(g.SRC, "make_options.py"), encoding="utf-8").read()
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "PALETTES":
                _, mark, accent, ground, word = ast.literal_eval(node.value)["P2"]
        self.assertEqual(g.p2(), tuple(g.hex2rgb(c) for c in (mark, accent, ground, word)))

    def test_shadows_and_ramp(self):
        shadows, ramp = g.palette()
        self.assertEqual(len(shadows), 5)
        self.assertEqual(shadows[0], shadows[2])
        self.assertEqual(shadows[2], shadows[4])
        self.assertEqual(len(ramp), 4)
        lums = [c & 15 for c in ramp]
        self.assertEqual(lums, sorted(lums))
        self.assertGreater(lums[-1], lums[0])

    def test_nearest_finds_exact_grey(self):
        h, lum = g.nearest(g.gtia_rgb(0, 9))
        self.assertEqual((h, lum), (0, 9))


class FinalList(unittest.TestCase):
    def kinds(self):
        head, fill, tail = g.final_list()
        return b"\x70\x70" + head + bytes([0x0D]) * fill + tail

    def test_shape_is_the_hand_off_shape(self):
        dl = self.kinds()
        self.assertEqual(len(dl), 90)
        self.assertEqual(dl[:3], b"\x70\x70\x70")                      # 3 blank entries of 8 lines
        self.assertEqual(dl[3:6], bytes([0x4D, 0x00, 0x30]))             # one load-memory-scan mode D entry at the picture
        self.assertEqual(dl[6], 0x8D)                                    # entry 2: display-list interrupt flag only, no address
        self.assertEqual(dl[7], 0x0D)                                    # entry 3: no flags
        self.assertEqual(sum(1 for b in dl[6:85] if b & 0x0F == 0x0D), 79)   # 80 mode D lines in all
        self.assertEqual(dl[85:87], b"\x07\x07")                        # two 16-line text entries, sequential
        self.assertEqual(dl[87:], bytes([0x41, 0x00, 0x20]))             # jump and wait back to the start

    def test_one_dli_line_and_picture_ends_at_the_text(self):
        dl = self.kinds()
        self.assertEqual([i for i, b in enumerate(dl) if b & 0x80], [6])
        self.assertFalse(any(b & 0x20 for b in dl[6:85]))               # no vertical-scroll flag anywhere
        self.assertEqual(g.PIC + g.PIC_LINES * g.SCREEN_COLS, g.TBUF)


class BuiltImage(unittest.TestCase):
    def test_hand_off_list_flags_in_the_prebuilt_image(self):
        img = open(os.path.join(os.path.dirname(__file__), "..", "prebuilt", "5200.bin"), "rb").read()
        head = bytes([0x70, 0x4D, g.PIC & 255, g.PIC >> 8])
        at = img.find(head)
        self.assertEqual(img.count(head), 1)
        entries = img[at + 4:at + 6]
        self.assertEqual(entries[0], 0x8D)   # entry 2: display-list interrupt only (no vertical scroll)
        self.assertEqual(entries[1], 0x0D)   # entry 3: no flags


class Render(unittest.TestCase):
    def test_inc_is_deterministic_and_exports_the_pinned_set(self):
        a, b = g.render(), g.render()
        self.assertEqual(a, b)
        self.assertIn(".export CHRORG", a)
        self.assertIn("BOOT_FRAMES   = 90", a)
        self.assertTrue(a.startswith("; SPDX-License-Identifier: MPL-2.0"))

    def test_main_writes_the_file(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "boot_data.inc")
            self.assertEqual(g.main(["gen_boot.py", out]), 0)
            self.assertEqual(open(out, encoding="ascii").read(), g.render())
        self.assertEqual(g.main(["gen_boot.py"]), 2)


if __name__ == "__main__":
    unittest.main()
