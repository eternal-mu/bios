# SPDX-License-Identifier: MPL-2.0
"""The entries programs call besides the documented routines, on the committed image (or the one INTV_EXEC names) with cp1610.py: each must answer at its own address."""
import math
import os
import unittest

import cp1610

HERE = os.path.dirname(os.path.abspath(__file__))
with open(os.environ.get("INTV_EXEC") or os.path.join(HERE, "prebuilt", "exec.bin"), "rb") as _f:
    IMAGE = _f.read()

AFTER_STUB = cp1610.STUB + 3
PROGRAM = 0x7100
PSG = 0x01F0
TICK = 0x1ABD
DEST = 0x0230
RECORDS = 0x031D
PSHR_R5 = 0x275


def word(v):
    return v & 0xFFFF


def keep(mem):
    return {a: v for a, v in mem.items() if a < 0x1000 or a >= 0x7000 or 0x2000 <= a < 0x5000}


def pushed(target, regs=(), mem=None, inline=()):
    """A call of an "already pushed" form: the program saves its own return, then `jsr r5,target`; the routine returns by popping it."""
    code = [PSHR_R5] + cp1610.jsr_r5(target) + list(inline)
    return cp1610.call(IMAGE, PROGRAM, regs, {**(mem or {}), **{PROGRAM + i: w for i, w in enumerate(code)}})


def ticks(mem, n):
    for _ in range(n):
        mem = keep(cp1610.call(IMAGE, TICK, [], mem).mem)
    return mem


class DivideTruncated(unittest.TestCase):
    """$1DFB: as divide, without the half of the divisor added first."""

    def check(self, n, d, q, rem, mag):
        res = cp1610.call(IMAGE, 0x1DFB, [0x5555, word(n), word(d), 0x3333, 0x4444])
        self.assertEqual(list(res.r[:5]), [word(q), rem, mag, 0x3333, 0x4444])
        self.assertEqual(res.r[5], AFTER_STUB)

    def test_results(self):
        for n, d, q, rem, mag in ((100, 7, 14, 2, 7), (-104, 7, -14, 6, 7), (104, -7, -14, 6, 7), (-100, -7, 14, 2, 7), (6, 7, 0, 6, 7), (32767, 1, 32767, 0, 1)):
            with self.subTest(n=n, d=d):
                self.check(n, d, q, rem, mag)

    def test_by_zero_keeps_n(self):
        self.check(100, 0, 0, 100, 0)


def component(speed, direction):
    """floor((speed x s + 32) / 64), s the cosine of direction x 22.5 degrees scaled by 128, its magnitude truncated."""
    c = math.cos(math.radians(22.5 * (direction % 16)))
    s = int(math.copysign(int(abs(c) * 128 + 1e-9), c))
    return (speed * s + 32) // 64


class Vector(unittest.TestCase):
    """$1629 (speed R0, direction R1): R0 = x low byte and y low byte, R1 = y low byte; y points down."""

    def test_the_worked_cases(self):
        for speed, direction, want in ((16, 1, 0x1EF4), (127, 2, 0xB34D), (-64, 1, 0x8A30)):
            with self.subTest(speed=speed, direction=direction):
                res = cp1610.call(IMAGE, 0x1629, [word(speed), direction, 0x2222, 0x3333, 0x4444])
                self.assertEqual(list(res.r[:5]), [want, want & 0xFF, 0x2222, 0x3333, 0x4444])

    def test_every_direction(self):
        for speed in (1, 16, 63, 127, -1, -64):
            for direction in list(range(16)) + [17, 35]:
                x, y = component(speed, direction) & 0xFF, component(speed, direction + 4) & 0xFF
                with self.subTest(speed=speed, direction=direction):
                    res = cp1610.call(IMAGE, 0x1629, [word(speed), direction, 0x2222, 0x3333, 0x4444])
                    self.assertEqual(list(res.r[:5]), [x << 8 | y, y, 0x2222, 0x3333, 0x4444])

    def test_the_speed_may_follow_the_call(self):
        res = cp1610.call(IMAGE, 0x1628, [0x5555, 1, 0x2222, 0x3333, 0x4444], inline=[16])
        self.assertEqual(list(res.r[:5]), [0x1EF4, 0xF4, 0x2222, 0x3333, 0x4444])

    def test_one_component_in_r2(self):
        for entry, turn in ((0x1637, 0), (0x163D, 4)):
            for speed, direction in ((16, 1), (127, 2), (-64, 1), (32, 8), (32, 4)):
                c = component(speed, direction + turn) & 0xFF
                with self.subTest(entry=hex(entry), speed=speed, direction=direction):
                    res = cp1610.call(IMAGE, entry, [word(speed), direction, 0x2222, 0x3333, 0x4444])
                    self.assertEqual(list(res.r[:5]), [word(speed), direction, word(c - 256 if c & 0x80 else c), 0x3333, 0x4444])


class Bytes(unittest.TestCase):
    """$1668: R0's low byte sign-extended; $1669: its high byte."""

    def check(self, entry, cases):
        for value, want, flags in cases:
            with self.subTest(entry=hex(entry), value=hex(value)):
                res = cp1610.call(IMAGE, entry, [value, 0x1111, 0x2222, 0x3333, 0x4444])
                self.assertEqual(list(res.r[:5]), [want, 0x1111, 0x2222, 0x3333, 0x4444])
                self.assertEqual(res.r[5], AFTER_STUB)
                self.assertEqual("".join(f for f in res.flags if f in "SZ"), flags)

    def test_the_low_byte(self):
        self.check(0x1668, ((0x1280, 0xFF80, "S"), (0xFF34, 0x0034, ""), (0x5500, 0, "Z")))

    def test_the_high_byte(self):
        self.check(0x1669, ((0x8012, 0xFF80, "S"), (0x34FF, 0x0034, ""), (0x00FF, 0, "Z")))


class HeaderField(unittest.TestCase):
    """$10AB, then the field's number: R5 = the header's field, the program goes on after the number."""

    HEADER = {0x5000 + i: 0x10 + i for i in range(20)}

    def test_fields(self):
        for n, want in ((0, 0x1110), (4, 0x1514), (10, 0x1B1A), (12, 0x001C), (19, 0x0023)):
            with self.subTest(n=n):
                res = cp1610.call(IMAGE, 0x10AB, [0x5555, 0x1111, 0x2222, 0x3333, 0x4444], self.HEADER, inline=[n])
                self.assertEqual(list(res.r[:4]), [0x5555, 0x1111, 0x2222, 0x3333])
                self.assertEqual(res.r[5], want)


class Counters(unittest.TestCase):
    """$17FE: every process counter again from the periods in the program's table."""

    def test_the_periods_reach_the_counters(self):
        table = 0x5100
        mem = {0x5002: table & 0xFF, 0x5003: table >> 8}
        for i, w in enumerate((0x00, 0x60, 0x34, 0x12, 0x10, 0x60, 0x03, 0x80, 0, 0)):
            mem[table + i] = w
        mem.update({0x0125 + i: 0xEE for i in range(6)})
        res = cp1610.call(IMAGE, 0x17FE, [0, 0, 0, 0x3333, 0], mem)
        self.assertEqual(res.cells(0x0125, 6), [0x34, 0x12, 0x03, 0x80, 0xEE, 0xEE])
        self.assertEqual(res.r[3], 0x3333)


class ScanWithoutCountdown(unittest.TestCase):
    """$1523: the controller scan, entered with the return pushed; the attract countdown stands still."""

    def test_both_pads_are_read_and_the_countdown_stands(self):
        mem = {0x01FE: 0x5F, 0x01FF: 0x9F, 0x011D: 5, 0x011E: 6, 0x011F: 0x40, 0x0120: 0x40, 0x035D: 0x1906}
        for _ in range(2):                      # a sample, then the same sample again
            mem = keep(pushed(0x1523, mem=mem).mem)
        control = keep(cp1610.call(IMAGE, 0x14F1, [], {0x01FE: 0x5F, 0x01FF: 0x9F, 0x011D: 5, 0x011E: 6, 0x011F: 0x40, 0x0120: 0x40, 0x035D: 0x1906}).mem)
        control = keep(cp1610.call(IMAGE, 0x14F1, [], {**control, 0x011D: 5, 0x011E: 6}).mem)
        self.assertEqual([mem[0x011D], mem[0x011E]], [5, 6])
        cells = range(0x011F, 0x0125)
        self.assertEqual([mem.get(a) for a in cells], [control.get(a) for a in cells])
        self.assertTrue(mem.get(0x0121) and mem.get(0x0122))        # both side buttons latched


class PushedForms(unittest.TestCase):
    """One word past an entry that saves R5 first: the caller's link is on the stack already."""

    def test_vblank_blank(self):
        self.assertEqual(pushed(0x1127, mem={0x0102: 9}).mem[0x0102], 8)

    def test_the_high_byte(self):
        self.assertEqual(pushed(0x166A, [0x8012]).r[0], 0xFF80)

    def test_print_num_left(self):
        regs, mem = [42, 4, 0x2222, 0x2007, DEST], {0x0105: 0}
        self.assertEqual(pushed(0x189F, regs, mem).cells(DEST, 5), cp1610.call(IMAGE, 0x189E, regs, mem).cells(DEST, 5))
        self.assertEqual(pushed(0x189F, regs, mem).cells(DEST, 2), [0xA0A7, 0x8097])

    def test_print_num_space(self):
        regs, mem = [42, 4, 0x2222, 7, DEST], {0x0105: 0}
        self.assertEqual(pushed(0x18C6, regs, mem).cells(DEST, 4), [7, 7, 0x00A7, 0x0097])

    def test_move_to_a_point_returns(self):
        # the motion itself is not built: the call returns, the registers and the stack as they were
        for res in (pushed(0x19A9, [1, 2, 3, 4, 5]), cp1610.call(IMAGE, 0x19A8, [1, 2, 3, 4, 5])):
            self.assertEqual(list(res.r[:5]), [1, 2, 3, 4, 5])
            self.assertEqual(res.r[6], cp1610.STACK)

    def test_noise_stream_with_the_priority_in_r3(self):
        res = pushed(0x1BBF, [7, 0x1111, 0x2222, 0x90], inline=[0x0CF])
        self.assertEqual([res.mem.get(a, 0) for a in (0x0146, 0x0149, 0x035F, 0x0159)], [0x90, 12, PROGRAM + 4, 7])

    def test_cheer(self):
        res = pushed(0x1ED6, [3])
        self.assertEqual([res.mem.get(a, 0) for a in (0x0146, 0x0149, 0x0159)], [0x80, 12, 3])


class StreamPointerInline(unittest.TestCase):
    """$1A61: as $1A62, with the counter value in the word after the call."""

    def test_the_value_follows_the_call(self):
        table = {0x5002: 0x00, 0x5003: 0x60, 0x6000: 0x34, 0x6001: 0x12, 0x6002: 9, 0x6003: 0}
        # the stream words are zeros (HLT): a return into the stream instead of to the program's saved link faults
        a = pushed(0x1A62, [0x0123], table, inline=[0, 0])
        b = pushed(0x1A61, [0x5555], table, inline=[0x0123, 0, 0])
        for res, stream in ((a, PROGRAM + 4), (b, PROGRAM + 5)):
            self.assertEqual([res.mem.get(x, 0) for x in (0x0143, 0x0144)], [stream & 0xFF, stream >> 8])
        self.assertEqual([b.mem.get(x, 0) for x in (0x0125, 0x0126)], [a.mem.get(x, 0) for x in (0x0125, 0x0126)])
        self.assertEqual([b.mem.get(x, 0) for x in (0x0125, 0x0126)], [0x23, 0x01])
        self.assertEqual((a.ie, b.ie), (True, True))    # both turn interrupts on


class StockSounds(unittest.TestCase):
    PLAYING = {0x0146: 0x40, 0x0149: 2, 0x035F: 0x5123, 0x0147: 1}
    IDLE = {0x0147: 1}

    def state(self, res):
        return [res.mem.get(a, 0) for a in (0x0146, 0x0149, 0x0159)]

    def test_razz_of_five(self):
        for mem in (self.IDLE, self.PLAYING):
            with self.subTest(playing=mem is self.PLAYING):
                self.assertEqual(self.state(cp1610.call(IMAGE, 0x1EBD, [99], mem)), [0x80, 12, 5])

    def test_razz_of_five_only_when_idle(self):
        self.assertEqual(self.state(cp1610.call(IMAGE, 0x1EBA, [99], self.IDLE)), [0x80, 12, 5])
        self.assertEqual(self.state(cp1610.call(IMAGE, 0x1EBA, [99], self.PLAYING)), [0x40, 2, 0])

    def test_razz_only_when_idle(self):
        self.assertEqual(self.state(cp1610.call(IMAGE, 0x1EC1, [3], self.IDLE)), [0x80, 12, 3])
        self.assertEqual(self.state(cp1610.call(IMAGE, 0x1EC1, [3], self.PLAYING)), [0x40, 2, 0])

    def test_silence_replaces_anything_and_only_ends(self):
        mem = keep(cp1610.call(IMAGE, 0x1EB4, [0], {**self.PLAYING, 0x0146: 0x90, PSG + 11: 15}).mem)
        self.assertEqual([mem.get(a, 0) for a in (0x0146, 0x0149)], [0xFF, 12])
        mem = ticks(mem, 2)
        self.assertEqual([mem.get(PSG + i, 0) for i in (8, 11)], [0x38, 0])
        self.assertEqual(mem.get(0x0149), 12)
        mem = ticks(mem, 1)
        self.assertEqual([mem.get(a, 0) for a in (0x0145, 0x0146, 0x0149)], [0, 0, 0])

    def test_whistle_of_fourteen(self):
        self.assertEqual(self.state(cp1610.call(IMAGE, 0x1F1B, [2], self.IDLE)), [0x80, 12, 14])


class StopTimedMove(unittest.TestCase):
    """$198D (R0 = the object's number) and $1992 (R1 = its record): the timer and the object's cell at $013B go to 0; the velocity stays."""

    def test_both_forms(self):
        for entry, regs in ((0x198D, [3, 0x1111]), (0x1992, [0x5555, RECORDS + 24])):
            with self.subTest(entry=hex(entry)):
                mem = {RECORDS + 24 + 4: 0x1234, RECORDS + 24 + 6: 40, RECORDS + 24 + 7: 0x4050, 0x013B + 3: 16, 0x013B + 2: 9}
                res = cp1610.call(IMAGE, entry, regs + [0x2222, 0x3333, 0x4444], mem)
                self.assertEqual(list(res.r[:5]), [3, RECORDS + 24, 0x2222, 0x3333, 0x4444])
                self.assertEqual([res.mem.get(RECORDS + 24 + i, 0) for i in (4, 6, 7)], [0x1234, 0, 0x4050])
                self.assertEqual([res.mem.get(0x013B + i, 0) for i in (2, 3)], [9, 0])


class RazzOverAClick(unittest.TestCase):
    """$1936 ($1937 with the return pushed) starts razz in place of the key click. The click is never played, so both only return."""

    def test_both_return_with_nothing_changed(self):
        mem = {0x0146: 0x80, 0x0149: 12, 0x0159: 9}
        for res in (cp1610.call(IMAGE, 0x1936, [1, 2, 3, 4], mem, limit=2000), pushed(0x1937, [1, 2, 3, 4], mem)):
            self.assertEqual(list(res.r[:4]), [1, 2, 3, 4])
            self.assertEqual((res.r[6], {a: res.mem.get(a) for a in mem}), (cp1610.STACK, mem))


class StreamPointerFromR1(unittest.TestCase):
    """$1A5E: as $1A62, the stream's address in R1, returning to the caller."""

    def test_the_stream_and_the_counter(self):
        table = {0x5002: 0x00, 0x5003: 0x60, 0x6000: 0x34, 0x6001: 0x12, 0x6002: 9, 0x6003: 0}
        res = cp1610.call(IMAGE, 0x1A5E, [0x0123, 0x5432], table, limit=2000)
        self.assertEqual([res.mem.get(a, 0) for a in (0x0143, 0x0144, 0x0125, 0x0126)], [0x32, 0x54, 0x23, 0x01])
        self.assertEqual((res.r[0], res.r[1], res.r[5], res.r[6]), (0x2301, 0x6000, 0x0125, cp1610.STACK))


if __name__ == "__main__":
    unittest.main()
