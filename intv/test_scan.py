# SPDX-License-Identifier: MPL-2.0
"""The controller scan ($14F1) pass by pass: which handlers of the table at $035D a held and released pad calls, with what, and where they return to."""
from __future__ import annotations

import os
import subprocess
import tempfile
import unittest

import cp1610

HERE = os.path.dirname(os.path.abspath(__file__))
SCAN, TABLE_PTR, TABLE, STUBS, LOG, LOG_PTR = 0x14F1, 0x035D, 0x8000, 0x8200, 0x8100, 0x80FF
LEFT, RIGHT = 0x1FF, 0x1FE
PRESS, REPEAT, RELEASE = 1, 0, 0xFFFF
BUTTON_RET, BUTTON_UP_RET, DISC_RET = 0x158E, 0x155E, 0x152A       # DISC_RET: the left pad's
AFTER = cp1610.STUB + 3             # where the scan's own caller goes on
SP_LOG, R5_LOG, R0_LOG, R1_LOG, SNAP = 0x8300, 0x8310, 0x8320, 0x8330, 0x8340
LAST, SIDE, SAMPLE = 0x011F, 0x0121, 0x0123        # the pad cells, left then right
DEFAULT, HEAD = 0x1906, 0x1902      # the table a program starts with, and the four words before it
PADS = (0x5F, 0x9F, 0x3F, 0xFB, 0xF3, 0x7E)    # side and top buttons, disc, keypad


def image() -> bytes:
    env = os.environ.get("INTV_EXEC")
    if env:
        with open(env, "rb") as f:
            return f.read()
    with tempfile.TemporaryDirectory() as out:
        subprocess.run([os.path.join(HERE, "build.sh"), out], check=True, stdout=subprocess.DEVNULL)
        with open(os.path.join(out, "exec.bin"), "rb") as f:
            return f.read()


class Scan(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.image = image()

    def passes(self, pads):
        """One scan pass for each left pad byte; returns the calls of every pass as (entry, R0, controller, return)."""
        mem = {TABLE_PTR: TABLE, RIGHT: 0xFF, LAST: 0x40, LAST + 1: 0x40}
        for entry in range(5):
            at = STUBS + 0x20 * entry
            mem[TABLE + 2 * entry], mem[TABLE + 2 * entry + 1] = at & 0xFF, at >> 8
            # pshr r4; mvi LOG_PTR,r4; mvii entry,r3; mvo@ r3,r4; mvo@ r0,r4; mvo@ r1,r4; mvo@ r5,r4; mvo r4,LOG_PTR; pulr r4; jr r5
            for i, word in enumerate([0x274, 0x284, LOG_PTR, 0x2BB, entry, 0x263, 0x260, 0x261, 0x265, 0x244, LOG_PTR, 0x2B4, 0x00AF]):
                mem[at + i] = word
        out = []
        for pad in pads:
            mem[LEFT], mem[LOG_PTR] = pad, LOG
            mem = dict(cp1610.call(self.image, SCAN, [0] * 6, mem, limit=200000).mem)
            out.append([tuple(mem[a + i] for i in range(4)) for a in range(LOG, mem[LOG_PTR], 4)])
        return out

    def test_a_side_button_is_pressed_repeats_and_releases(self):
        self.assertEqual(self.passes([0x5F, 0x5F, 0x5F, 0x5F, 0xFF, 0xFF]),
                         [[], [(2, PRESS, 0, BUTTON_RET)], [(2, REPEAT, 0, BUTTON_RET)], [(2, REPEAT, 0, BUTTON_RET)], [(2, RELEASE, 0, BUTTON_UP_RET)], []])

    def test_the_disc_is_pressed_once_and_releases(self):
        calls = self.passes([0xFB, 0xFB, 0xFB, 0xFF, 0xFF])
        self.assertEqual([len(c) for c in calls], [0, 1, 0, 1, 0])
        (entry, _, pad, ret), (entry_up, up, _, ret_up) = calls[1][0], calls[3][0]
        self.assertEqual((entry, pad, ret, entry_up, up, ret_up), (0, 0, DISC_RET, 0, RELEASE, DISC_RET))

    def test_a_keypad_key_is_pressed_once_and_never_releases(self):
        calls = self.passes([0x7E, 0x7E, 0x7E, 0xFF, 0xFF])
        self.assertEqual([len(c) for c in calls], [0, 1, 0, 0, 0])
        self.assertEqual((calls[1][0][0], calls[1][0][3]), (1, DISC_RET))

    def test_a_state_held_for_one_pass_calls_nothing(self):
        self.assertEqual(self.passes([0x5F, 0xFF, 0xFF]), [[], [], []])


    def run_scan(self, table, pads):
        mem, out = {TABLE_PTR: table, RIGHT: 0xFF, LAST: 0x40, LAST + 1: 0x40}, []
        for pad in pads:
            mem[LEFT] = pad
            mem = dict(cp1610.call(self.image, SCAN, [0] * 6, mem, limit=200000).mem)
            out.append({a: v for a, v in mem.items() if 0x100 <= a < 0x360 and a != TABLE_PTR and a < 0x2F0})
        return out

    def test_the_default_table_is_empty_and_input_only_updates_the_cells(self):
        words = [(self.image[2 * a] << 8) | self.image[2 * a + 1] for a in range(HEAD - 0x1000, HEAD - 0x1000 + 14)]
        self.assertEqual(words, [0] * 14)
        for pad in PADS:
            with self.subTest(pad=hex(pad)):
                pads = [pad] * 4 + [0xFF] * 3
                self.assertEqual(self.run_scan(DEFAULT, pads), self.run_scan(TABLE, pads))   # TABLE: all zero in RAM


class Pads(unittest.TestCase):
    """One scan at a time over kept memory, with a handler per entry that notes the stack pointer and the registers and returns as told."""

    @classmethod
    def setUpClass(cls):
        cls.image = image()

    def setUp(self):
        self.mem = {TABLE_PTR: TABLE, LEFT: 0xFF, RIGHT: 0xFF, LAST: 0x40, LAST + 1: 0x40}
        self.handlers([0x0AF])          # jr r5

    def handlers(self, leave, entries=range(5)):
        for entry in entries:
            at = STUBS + 0x20 * entry
            self.mem[TABLE + 2 * entry], self.mem[TABLE + 2 * entry + 1] = at & 0xFF, at >> 8
            # mvo r6/r5/r0/r1, then the first five words of the stack are copied aside (mvii r4, mvii r5, mvi@ r4,r0 / mvo@ r0,r5) and R5 is put back
            code = [0x246, SP_LOG + entry, 0x245, R5_LOG + entry, 0x240, R0_LOG + entry, 0x241, R1_LOG + entry, 0x2BC, cp1610.STACK, 0x2BD, SNAP] + [0x2A0, 0x268] * 5 + [0x285, R5_LOG + entry] + leave
            self.mem.update({at + i: w for i, w in enumerate(code)})

    def scan(self, left=None, right=None):
        """One pass; returns {entry: (words on the stack above the program's, R5, R0, R1)} of the handlers it called."""
        for pad, value in ((LEFT, left), (RIGHT, right)):
            if value is not None:
                self.mem[pad] = value
        for entry in range(5):
            self.mem.pop(SP_LOG + entry, None)
        res = cp1610.call(self.image, SCAN, [0] * 6, self.mem, limit=20000)
        self.mem = {a: v for a, v in res.mem.items() if a != cp1610.STUB}
        self.res = res
        self.assertEqual(res.r[6], cp1610.STACK)
        return {e: (res.mem[SP_LOG + e] - cp1610.STACK, res.mem[R5_LOG + e], res.mem[R0_LOG + e], res.mem[R1_LOG + e]) for e in range(5) if SP_LOG + e in res.mem}

    def stack(self, depth):
        return [self.mem.get(SNAP + i, 0) for i in range(depth)]

    def test_disc_and_keypad_calls_find_one_word_on_the_left_and_none_on_the_right(self):
        for entry, byte, arg in ((0, 0xFB, None), (1, 0x7E, None)):
            for pad, index, depth, ret in (("left", 0, 1, DISC_RET), ("right", 1, 0, AFTER)):
                with self.subTest(entry=entry, pad=pad):
                    self.setUp()
                    self.assertEqual(self.scan(**{pad: byte}), {})
                    got = self.scan()
                    self.assertEqual(list(got), [entry])
                    self.assertEqual((got[entry][0], got[entry][1], got[entry][3]), (depth, ret, index))
                    self.assertEqual(self.stack(depth), [AFTER][:depth])

    def test_side_button_frames(self):
        for pad, index, down, up in (("left", 0, 4, 5), ("right", 1, 3, 4)):
            with self.subTest(pad=pad):
                self.setUp()
                head = [AFTER, DISC_RET] if index == 0 else [AFTER]
                self.scan(**{pad: 0x5F})
                for want in (PRESS, REPEAT):
                    got = self.scan()
                    self.assertEqual(got, {2: (down, BUTTON_RET, want, index)})
                    self.assertEqual(self.stack(down)[:len(head)], head)
                    self.assertEqual(self.stack(down)[-1], LAST + index)
                got = self.scan(**{pad: 0xFF})
                self.assertEqual(got, {2: (up, BUTTON_UP_RET, RELEASE, index)})
                self.assertEqual(self.stack(up)[:len(head)], head)

    def test_a_left_handler_that_pops_leaves_the_scan_and_the_right_pad_waits(self):
        self.handlers([0x2B7])          # pulr r7
        self.scan(left=0xFB, right=0xFB)
        got = self.scan()
        self.assertEqual(got, {0: (1, DISC_RET, got[0][2], 0)})
        self.assertEqual(self.mem[LAST + 1], 0x40)

    def test_a_side_handler_may_drop_its_frame_by_count(self):
        for pad, depth in (("left", 4), ("right", 3)):
            with self.subTest(pad=pad):
                self.setUp()
                # subi depth-1,r6; pulr r7: what is left on top is the scan's caller
                self.handlers([0x33E, depth - 1, 0x2B7])
                self.scan(**{pad: 0x5F})
                self.assertEqual(list(self.scan()), [2])

    def test_the_cells_hold_what_was_last_dispatched(self):
        for byte, cell, held, released in ((0xFB, LAST, None, None), (0x7E, LAST, None, None), (0x5F, SIDE, 1, 0), (0x9F, SIDE, 2, 0), (0x3F, SIDE, 3, 0)):
            with self.subTest(byte=hex(byte)):
                self.setUp()
                self.scan(left=byte)
                self.assertEqual((self.mem[SAMPLE], self.mem.get(cell, 0)), (byte ^ 0xFF, 0x40 if cell == LAST else 0))
                got = self.scan()
                value = self.mem.get(cell, 0)
                if cell == SIDE:
                    self.assertEqual(value, held)
                else:
                    self.assertEqual(value, got[0][2] if 0 in got else 0x80 + got[1][2])
                self.scan(left=0xFF)
                self.assertEqual(self.mem.get(cell, 0), released if cell == SIDE else value | 0x40)

    def test_the_disc_release_is_called_and_the_keypad_release_is_not(self):
        for byte, want in ((0xFB, [0]), (0x7E, [])):
            with self.subTest(byte=hex(byte)):
                self.setUp()
                self.scan(left=byte)
                self.scan()
                got = self.scan(left=0xFF)
                self.assertEqual(list(got), want)
                if want:
                    self.assertEqual((got[0][0], got[0][1], got[0][2]), (1, DISC_RET, RELEASE))

    def test_a_released_value_written_back_is_called_again(self):
        for byte in (0xFB, 0x7E):
            with self.subTest(byte=hex(byte)):
                self.setUp()
                self.scan(left=byte)
                first = self.scan()
                self.assertEqual(self.scan(), {})
                self.mem[LAST] |= 0x40
                self.assertEqual(self.scan(), first)

    def test_a_held_value_written_with_nothing_pressed_is_released(self):
        self.scan()
        self.mem[LAST] = 4
        got = self.scan()
        self.assertEqual((list(got), got[0][2], self.mem[LAST]), ([0], RELEASE, 0x44))

    def test_the_sample_written_ahead_brings_the_press_a_pass_earlier(self):
        self.mem[SAMPLE] = 0x04
        self.assertEqual(list(self.scan(left=0xFB)), [0])

    def test_a_sample_kept_different_calls_nothing(self):
        for _ in range(5):
            self.mem[SAMPLE] = 0x55
            self.assertEqual(self.scan(left=0xFB), {})

    def test_a_side_button_with_a_disc_direction_calls_both(self):
        self.scan(left=0x5B)            # top button and the disc
        got = self.scan()
        self.assertEqual(sorted(got), [0, 2])
        self.assertEqual((got[0][0], got[0][1], got[2][0]), (1, DISC_RET, 4))
        got = self.scan(left=0xFF)
        self.assertEqual(sorted(got), [0, 2])

    def test_with_nothing_called_the_loop_gets_r1_and_r4(self):
        self.scan()
        self.assertEqual((self.res.r[1], self.res.r[4]), (LAST + 1, 0))


if __name__ == "__main__":
    unittest.main()
