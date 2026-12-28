# SPDX-License-Identifier: MPL-2.0
"""The object update ($1F20): which of an object block's handlers one pass calls, in what order and with what in R0. Checked on the committed image (or the one INTV_EXEC names)."""
import os
import unittest

import cp1610

HERE = os.path.dirname(os.path.abspath(__file__))
with open(os.environ.get("INTV_EXEC") or os.path.join(HERE, "prebuilt", "exec.bin"), "rb") as _f:
    IMAGE = _f.read()

UPDATE = 0x1F20
COUNT, RECORDS, BORDER, BACKGROUND, LOG_PTR, LOG = 0x0104, 0x031D, 0x0110, 0x010F, 0x80FF, 0x8100
BLOCK = 0x8000
FIRST, SECOND = 0x8200, 0x8240


def handler(at, tag):
    """pshr r4; mvi LOG_PTR,r4; mvii tag,r1; mvo@ r1,r4; mvo@ r0,r4; mvo r4,LOG_PTR; pulr r4; jr r5"""
    words = [0x274, 0x284, LOG_PTR, 0x2B9, tag, 0x261, 0x260, 0x244, LOG_PTR, 0x2B4, 0x00AF]
    return {at + i: w for i, w in enumerate(words)}


def block(first=FIRST, flags=0, second=SECOND, edge=0):
    mem = {BLOCK + i: 0 for i in range(9)}
    mem.update({BLOCK: first & 0xFF | edge << 8, BLOCK + 1: first >> 8, BLOCK + 6: flags, BLOCK + 7: second & 0xFF, BLOCK + 8: second >> 8})
    return mem


class Handlers(unittest.TestCase):
    def update(self, index=2, border=True, background=True, **blk):
        mem = {COUNT: 8, BORDER: int(border) << index, BACKGROUND: int(background) << index, LOG_PTR: LOG, RECORDS + 8 * index + 1: BLOCK}
        mem.update(block(**blk))
        mem.update(handler(FIRST, 1))
        mem.update(handler(SECOND, 2))
        r = cp1610.call(IMAGE, UPDATE, [], mem)
        return [(r.mem[a], r.mem[a + 1]) for a in range(LOG, r.mem[LOG_PTR], 2)]

    def test_the_first_handler_on_the_border_mask(self):
        self.assertEqual(self.update(), [(1, 2)])
        self.assertEqual(self.update(border=False), [])

    def test_the_second_handler_on_the_background_mask_after_the_first(self):
        self.assertEqual(self.update(flags=1), [(1, 2), (2, 2)])
        self.assertEqual(self.update(flags=1, border=False), [(2, 2)])
        self.assertEqual(self.update(flags=1, background=False), [(1, 2)])

    def test_the_second_handler_needs_bit_0_of_the_flag_word(self):
        self.assertEqual(self.update(flags=0), [(1, 2)])
        self.assertEqual(self.update(flags=2, border=False), [])
        self.assertEqual(self.update(flags=3, border=False), [(2, 2)])

    def test_the_border_and_second_handlers_get_the_record_address_in_r1(self):
        record = RECORDS + 8 * 2
        for first, flags in ((True, 0), (False, 1)):
            with self.subTest(first=first):
                mem = {COUNT: 8, BORDER: int(first) << 2, BACKGROUND: flags << 2, LOG_PTR: LOG, record + 1: BLOCK}
                mem.update(block(flags=flags))
                mem.update(logger(FIRST))
                mem.update(logger(SECOND))
                r = cp1610.call(IMAGE, UPDATE, [], mem)
                self.assertEqual(r.mem[LOG_PTR], LOG + 5)
                self.assertEqual((r.mem[LOG], r.mem[LOG + 1]), (2, record))
                if not first:
                    self.assertEqual(r.mem[LOG + 2], SECOND)        # R2: the second handler's address

    def test_an_edge_mode_holds_back_only_the_first_handler(self):
        self.assertEqual(self.update(flags=1, edge=1), [(2, 2)])


def logger(at):
    """A handler that logs R0 to R4: pshr r4; mvi LOG_PTR,r4; mvo@ r0..r3,r4; pulr r1; mvo@ r1,r4; mvo r4,LOG_PTR; jr r5"""
    words = [0x274, 0x284, LOG_PTR, 0x260, 0x261, 0x262, 0x263, 0x2B1, 0x261, 0x244, LOG_PTR, 0x00AF]
    return {at + i: w for i, w in enumerate(words)}


INDEX = 2
RECORD = RECORDS + 8 * INDEX
RIGHT, LEFT, BOTTOM, TOP = range(4)
BOUNDS = {0x0116: 0xA0, 0x0117: 0x08, 0x0118: 0x60, 0x0119: 0x08}     # X max, X min, Y max, Y min (pixels)


def velocity(dx, dy):
    return (dx & 0xFF) << 8 | dy & 0xFF


class Edges(unittest.TestCase):
    """The edge modes (bits 8-9 of the decle at P). At the default selector a velocity unit is 8/256 pixel a pass."""

    def move(self, edge, x, y, dx=0, dy=0, first=FIRST, relative=None):
        """One pass over one object: (X, Y after, [(edge code, new coordinate)])."""
        mem = {COUNT: 8, 0x0115: 0x0C, BORDER: 0, BACKGROUND: 0, LOG_PTR: LOG, RECORD + 1: BLOCK,
               RECORD + 2: x, RECORD + 3: y, RECORD + 4: velocity(dx, dy), **BOUNDS}
        if relative is not None:                    # relative to the previous record: word 4 is the offset in pixels
            mem.update({0x011A: 1 << INDEX, RECORD - 8 + 2: relative[0], RECORD - 8 + 3: relative[1]})
        mem.update(block(first=first, edge=edge))
        mem.update(logger(FIRST))
        r = cp1610.call(IMAGE, UPDATE, [], mem)
        calls = []
        for at in range(LOG, r.mem[LOG_PTR], 5):
            index, record, code, new, address = (r.mem[at + i] for i in range(5))
            self.assertEqual((index, record, address), (INDEX, RECORD, FIRST))
            calls.append((code, new))
        self.assertEqual(r.mem[RECORD + 4], velocity(dx, dy))
        self.assertEqual(r.mem.get(RECORD, 0), 0)
        return r.mem[RECORD + 2], r.mem[RECORD + 3], calls

    def check(self, edge, start, v, after, calls, **kw):
        with self.subTest(edge=edge, start=[hex(c) for c in start], v=v):
            self.assertEqual(self.move(edge, *start, *v, **kw), (*after, calls))

    def test_mode_0_wraps_and_calls_nothing(self):
        self.check(0, (0xFFF0, 0x0010), (16, -16), (0x0070, 0xFF90), [])

    def test_mode_3_puts_the_old_coordinate_back(self):
        self.check(3, (0xA0C0, 0x3000), (64, 0), (0xA0C0, 0x3000), [(RIGHT, 0xA2C0)])
        self.check(3, (0x0840, 0x3000), (-64, 0), (0x0840, 0x3000), [(LEFT, 0x0640)])
        self.check(3, (0x3000, 0x60C0), (0, 64), (0x3000, 0x60C0), [(BOTTOM, 0x62C0)])
        self.check(3, (0x3000, 0x0840), (0, -64), (0x3000, 0x0840), [(TOP, 0x0640)])

    def test_mode_3_bounds_are_inclusive(self):
        self.check(3, (0x9F00, 0x5F00), (32, 32), (0xA000, 0x6000), [])
        self.check(3, (0x0900, 0x0900), (-32, -32), (0x0800, 0x0800), [])

    def test_mode_3_tests_x_then_y_and_keeps_the_coordinate_that_did_not_trip(self):
        self.check(3, (0xA0C0, 0x60C0), (64, 64), (0xA0C0, 0x60C0), [(RIGHT, 0xA2C0), (BOTTOM, 0x62C0)])
        self.check(3, (0xA0C0, 0x3000), (64, 64), (0xA0C0, 0x3200), [(RIGHT, 0xA2C0)])

    def test_mode_3_tests_nothing_when_the_old_position_is_outside_any_bound(self):
        for start in ((0xA100, 0x3000), (0x0700, 0x3000), (0x3000, 0x6100), (0x3000, 0x0700)):
            x, y = start
            self.check(3, start, (64, 64), (x + 0x200, y + 0x200), [])

    def test_a_zero_handler_address_still_restores(self):
        self.check(3, (0xA0C0, 0x3000), (64, 0), (0xA0C0, 0x3000), [], first=0)

    def test_an_unchanged_position_is_not_tested(self):
        self.check(2, (0xC000, 0x8000), (0, 0), (0xC000, 0x8000), [])
        self.check(1, (0x3000, 0x8000), (0, 0), (0x3000, 0x8000), [])

    def test_mode_1_x_trips_only_on_a_step_past_zero(self):
        self.check(1, (0xFFF0, 0x3000), (16, 0), (0xFFF0, 0x3000), [(RIGHT, 0x0070)])
        self.check(1, (0x0010, 0x3000), (-16, 0), (0x0010, 0x3000), [(LEFT, 0xFF90)])
        self.check(1, (0x7FF0, 0x3000), (16, 0), (0x8070, 0x3000), [])
        self.check(1, (0x8010, 0x3000), (-16, 0), (0x7F90, 0x3000), [])
        self.check(1, (0x0000, 0x3000), (16, 0), (0x0080, 0x3000), [])

    def test_mode_1_y_trips_at_pixel_128_and_on(self):
        self.check(1, (0x3000, 0x7FF0), (0, 16), (0x3000, 0x7FF0), [(BOTTOM, 0x8070)])
        self.check(1, (0x3000, 0xBF00), (0, 16), (0x3000, 0xBF00), [(BOTTOM, 0xBF80)])
        self.check(1, (0x3000, 0xC000), (0, 16), (0x3000, 0xC000), [(TOP, 0xC080)])
        self.check(1, (0x3000, 0x0010), (0, -16), (0x3000, 0x0010), [(TOP, 0xFF90)])
        self.check(1, (0x3000, 0xFFF0), (0, 16), (0x3000, 0x0070), [])
        self.check(1, (0x3000, 0x9000), (16, 0), (0x3080, 0x9000), [(BOTTOM, 0x9000)])

    def test_mode_2_has_fixed_limits_on_the_new_pixel(self):
        for new, code in ((167, None), (168, RIGHT), (178, RIGHT), (179, LEFT), (255, LEFT)):
            start = ((new << 8) - 0x80) & 0xFFFF
            self.check(2, (start, 0x3000), (16, 0), (start if code is not None else new << 8, 0x3000),
                       [] if code is None else [(code, new << 8)])
        for new, code in ((103, None), (104, BOTTOM), (114, BOTTOM), (115, TOP), (255, TOP)):
            start = ((new << 8) - 0x80) & 0xFFFF
            self.check(2, (0x3000, start), (0, 16), (0x3000, start if code is not None else new << 8),
                       [] if code is None else [(code, new << 8)])

    def test_a_relative_object_is_edge_tested_too(self):
        offset = (10, 0)                            # pixels, in word 4 (dx high, dy low)
        self.check(3, (0x9800, 0x3000), offset, (0x9800, 0x3000), [(RIGHT, 0xAA00)], relative=(0xA000, 0x3000))
        self.check(3, (0x9800, 0x3000), offset, (0x9800, 0x3000), [], relative=(0x8E00, 0x3000))

    def test_the_old_position_is_in_the_scratch_cells_during_the_handler(self):
        mem = {COUNT: 8, 0x0115: 0x0C, LOG_PTR: LOG, RECORD + 1: BLOCK, RECORD + 2: 0xA0C0, RECORD + 3: 0x3000, RECORD + 4: velocity(64, 0), **BOUNDS}
        mem.update(block(edge=3))
        mem.update(logger(FIRST))
        r = cp1610.call(IMAGE, UPDATE, [], mem)
        self.assertEqual((r.mem[0x0319], r.mem[0x031A], r.mem[0x031C]), (0xA0C0, 0x3000, FIRST))

    def test_a_handler_that_removes_its_object_is_not_followed_by_a_second_call(self):
        cnt = 0x8300
        remove = [0x280, cnt, 0x008, 0x240, cnt, 0x1C0, 0x240, RECORD + 1, 0x00AF]     # count the call, then zero word 1
        mem = {COUNT: 8, 0x0115: 0x0C, RECORD + 1: BLOCK, RECORD + 2: 0xA0C0, RECORD + 3: 0x60C0, RECORD + 4: velocity(64, 64), **BOUNDS,
               0: FIRST & 0xFF, 1: FIRST >> 8}      # what stands at P = 0 (STIC registers on the machine) must not be called
        mem.update(block(edge=3))
        mem.update({FIRST + i: w for i, w in enumerate(remove)})
        r = cp1610.call(IMAGE, UPDATE, [], mem)
        self.assertEqual((r.mem[cnt], r.mem[RECORD + 1]), (1, 0))


HIT = 0x0107            # the collision cells, one an object
THIRD = 0x8280


def entry(target, address, flip=False):
    """An entry's two decles: the target in bit 8 of the second, bit 9 and bit 8 of the first (1, 2, 4), the handler address in the two low bytes."""
    return [address & 0xFF | (target >> 1 & 1) << 9 | (target >> 2 & 1) << 8, address >> 8 | (target & 1) << 8 | int(flip) << 9]


class Entries(unittest.TestCase):
    """The collision entries after the flag word at P+6, for object 2."""

    def update(self, entries, bits, second=False, active=range(8), count=8, edge=0, extra=None):
        mem = {COUNT: count, BORDER: 0, BACKGROUND: 0, LOG_PTR: LOG, HIT + INDEX: bits}
        for k in active:
            mem[RECORDS + 8 * k + 1] = 0x8400          # an idle block for the others
        mem.update({0x8400 + i: 0 for i in range(9)})
        mem.update(block(first=0, flags=int(second) | len(entries) << 1, second=0))
        mem[RECORD + 1] = BLOCK
        at = BLOCK + (9 if second else 7)
        for i, word in enumerate(w for e in entries for w in e):
            mem[at + i] = word
        mem.update(logger(FIRST))
        mem.update(logger(SECOND))
        mem.update(extra or {})
        r = cp1610.call(IMAGE, UPDATE, [], mem)
        return [tuple(r.mem[a + i] for i in range(5)) for a in range(LOG, r.mem[LOG_PTR], 5)]

    def fired(self, *args, **kw):
        """(target, handler address) for each call, with R0, R1 and R2 checked."""
        calls = self.update(*args, **kw)
        for c in calls:
            self.assertEqual(c[:3], (INDEX, RECORD, BLOCK))
        return [(c[3], c[4]) for c in calls]

    def test_a_set_bit_fires_the_entry_for_that_object(self):
        for k in range(8):
            with self.subTest(k=k):
                self.assertEqual(self.fired([entry(k, FIRST)], 1 << k), [(k, FIRST)])
                self.assertEqual(self.fired([entry(k, FIRST)], 0xFF ^ 1 << k), [])

    def test_bits_go_from_0_up_and_only_the_first_entry_for_a_bit_fires(self):
        entries = [entry(5, SECOND), entry(1, FIRST), entry(5, FIRST), entry(3, FIRST)]
        self.assertEqual(self.fired(entries, 0x2A), [(1, FIRST), (3, FIRST), (5, SECOND)])

    def test_the_scan_stops_at_the_object_count(self):
        entries = [entry(3, FIRST), entry(4, FIRST)]
        self.assertEqual(self.fired(entries, 0x18, count=4), [(3, FIRST)])

    def test_the_other_object_must_be_active_and_an_own_bit_counts(self):
        self.assertEqual(self.fired([entry(1, FIRST)], 0x02, active=(0,)), [])
        self.assertEqual(self.fired([entry(2, FIRST)], 0x04, active=()), [(2, FIRST)])

    def test_the_entries_follow_the_second_handler_address(self):
        self.assertEqual(self.fired([entry(1, FIRST)], 0x02, second=True), [(1, FIRST)])

    def test_bit_9_of_the_second_decle_flips_bit_1_of_the_address(self):
        self.assertEqual(self.fired([entry(1, FIRST ^ 2, flip=True)], 0x02), [(1, FIRST)])

    def test_a_zero_address_is_skipped(self):
        self.assertEqual(self.fired([entry(1, 0), entry(3, FIRST)], 0x0A), [(3, FIRST)])

    def test_entries_run_in_an_edge_mode(self):
        self.assertEqual(self.fired([entry(1, FIRST)], 0x02, edge=2), [(1, FIRST)])

    def test_an_object_without_entries_makes_no_call(self):
        self.assertEqual(self.fired([], 0xFF), [])

    def test_a_handler_that_removes_or_changes_its_block_stops_the_entries(self):
        for value in (0, 0x8400):
            with self.subTest(value=value):
                swap = [0x001, 0x2B9, value & 0xFF, value >> 8, 0x241, RECORD + 1, 0x00AF]      # sdbd mvii value,r1 ; mvo r1,word1 ; jr r5
                cnt = [0x280, 0x8300, 0x008, 0x240, 0x8300]                                     # count the call
                extra = {THIRD + i: w for i, w in enumerate(cnt + swap)}
                self.update([entry(1, THIRD), entry(3, THIRD)], 0x0A, extra=extra)
                mem = {COUNT: 8, LOG_PTR: LOG, HIT + INDEX: 0x0A, RECORDS + 8 + 1: 0x8400, RECORDS + 24 + 1: 0x8400, RECORD + 1: BLOCK}
                mem.update(block(first=0, flags=4, second=0))
                for i, w in enumerate(entry(1, THIRD) + entry(3, THIRD)):
                    mem[BLOCK + 7 + i] = w
                mem.update(extra)
                self.assertEqual(cp1610.call(IMAGE, UPDATE, [], mem).mem[0x8300], 1)


STOCK_POINT, STOCK_OBJECT, STOCK_BOX_OBJECT, STOCK_BOX_POINT = 0x12E2, 0x12CA, 0x12BC, 0x12AE
OTHER = 5
OTHER_RECORD = RECORDS + 8 * OTHER


class StockResponses(unittest.TestCase):
    """The four Executive handlers a program names in an entry are not built yet: each returns at once, changing no record, and the entries after it still run."""

    def test_a_named_stock_response_changes_nothing_and_the_next_entry_runs(self):
        for point in (STOCK_POINT, STOCK_OBJECT, STOCK_BOX_OBJECT, STOCK_BOX_POINT):
            with self.subTest(point=hex(point)):
                mem = {COUNT: 8, LOG_PTR: LOG, HIT + INDEX: 1 << OTHER | 1 << 6, RECORDS + 49: 0x8400, RECORD + 1: BLOCK, RECORD + 2: 50 << 8, RECORD + 3: 50 << 8, RECORD + 4: velocity(5, 5),
                       OTHER_RECORD + 1: 0x8400, OTHER_RECORD + 2: 60 << 8, OTHER_RECORD + 3: 60 << 8, 0x0115: 0x0C}
                mem.update({0x8400 + i: 0 for i in range(9)})
                mem.update(block(first=0, flags=4, second=0))
                mem.update(logger(FIRST))
                for i, w in enumerate(entry(OTHER, point) + entry(6, FIRST)):
                    mem[BLOCK + 7 + i] = w
                r = cp1610.call(IMAGE, UPDATE, [], mem)
                self.assertEqual([r.mem[RECORD + i] for i in (1, 4)], [BLOCK, velocity(5, 5)])
                self.assertEqual(r.mem[LOG_PTR], LOG + 5)


class HandlerRegisters(unittest.TestCase):
    def test_the_first_handler_gets_its_mask_in_r2(self):
        mem = {COUNT: 8, BORDER: 1 << INDEX, LOG_PTR: LOG, RECORD + 1: BLOCK}
        mem.update(block())
        mem.update(logger(FIRST))
        r = cp1610.call(IMAGE, UPDATE, [], mem)
        self.assertEqual((r.mem[LOG], r.mem[LOG + 1], r.mem[LOG + 2]), (INDEX, RECORD, 1 << INDEX))

    def test_a_first_handler_that_removes_its_object_is_not_followed_by_the_second(self):
        remove = [0x1C9, 0x241, RECORD + 1, 0x00AF]                                             # clrr r1 ; mvo r1,word1 ; jr r5
        mem = {COUNT: 8, BORDER: 1 << INDEX, BACKGROUND: 1 << INDEX, LOG_PTR: LOG, RECORD + 1: BLOCK,
               0: SECOND & 0xFF, 6: 1, 7: SECOND & 0xFF, 8: SECOND >> 8}                      # what stands at P = 0 must not be read as a block
        mem.update(block(flags=1))
        mem.update({FIRST + i: w for i, w in enumerate(remove)})
        mem.update(logger(SECOND))
        self.assertEqual(cp1610.call(IMAGE, UPDATE, [], mem).mem[LOG_PTR], LOG)

if __name__ == "__main__":
    unittest.main()
