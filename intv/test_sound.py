# SPDX-License-Identifier: MPL-2.0
"""The Executive's own sounds on the committed image (or the one INTV_EXEC names), tick by tick: the PSG registers and the sound cells after the call and after every sound tick ($1ABD)."""
import os
import unittest

import cp1610

HERE = os.path.dirname(os.path.abspath(__file__))
with open(os.environ.get("INTV_EXEC") or os.path.join(HERE, "prebuilt", "exec.bin"), "rb") as _f:
    IMAGE = _f.read()

PSG = 0x01F0
RAZZ, CHEER, WHISTLE = 0x1EC4, 0x1ED5, 0x1F1D
TICK, STEP = 0x1ABD, 0x1AAD
CELLS = [PSG + i for i in range(14)] + list(range(0x100, PSG))      # the PSG registers and every 8-bit cell

# Per call: "tick:cell=value,..." for every cell that changed, hex ($F0 to $FD are the PSG registers $1F0 to $1FD, the three-digit ones are RAM).
# $014A counting down by one is not listed.
TRACES = {
    ("razz", 1): """
0:146=80,147=1,148=2,149=C,14A=1,159=1 1:148=1 2:F0=18,F1=30,F2=60,F3=33,F8=38,F9=1,FA=8,FB=30,FC=30,FD=30,148=6,14A=6 3:148=5 4:148=4 5:148=3 6:148=2
7:148=1 8:F0=0,F1=0,F2=0,F3=0,F9=0,FA=0,FB=0,FC=0,FD=0,145=FF,14A=0,159=0 9:145=0,146=0,149=0
""",
    ("razz", 3): """
0:146=80,147=1,148=2,149=C,14A=1,159=3 1:148=1 2:F0=18,F1=30,F2=60,F3=33,F8=38,F9=1,FA=8,FB=30,FC=30,FD=30,148=6,14A=6 3:148=5 4:148=4 5:148=3 6:148=2
7:148=1 8:148=6,14A=6,159=2 9:148=5 10:148=4 11:148=3 12:148=2 13:148=1 14:148=6,14A=6,159=1 15:148=5 16:148=4 17:148=3 18:148=2 19:148=1
20:F0=0,F1=0,F2=0,F3=0,F9=0,FA=0,FB=0,FC=0,FD=0,145=FF,14A=0,159=0 21:145=0,146=0,149=0
""",
    ("whistle", 1): """
0:146=80,147=1,148=2,149=C,14A=1,159=1 1:148=1 2:F0=28,F1=29,F2=2A,F8=38,F9=1,FB=D,FC=D,FD=D,14A=2 4:F0=30,FB=B,FC=B,FD=B,159=0
5:F0=0,F1=0,F2=0,F9=0,FB=0,FC=0,FD=0,145=FF,14A=0 6:145=0,146=0,149=0
""",
    ("whistle", 3): """
0:146=80,147=1,148=2,149=C,14A=1,159=3 1:148=1 2:F0=28,F1=29,F2=2A,F8=38,F9=1,FB=D,FC=D,FD=D,14A=2 4:F0=30,FB=B,FC=B,FD=B,159=2
5:F0=28,FB=D,FC=D,FD=D,14A=2 7:F0=30,FB=B,FC=B,FD=B,159=1 8:F0=28,FB=D,FC=D,FD=D,14A=2 10:F0=30,FB=B,FC=B,FD=B,159=0
11:F0=0,F1=0,F2=0,F9=0,FB=0,FC=0,FD=0,145=FF,14A=0 12:145=0,146=0,149=0
""",
    ("cheer", 1): """
0:146=80,147=1,148=2,149=C,14A=1,159=1 1:148=1 2:F8=27,F9=1F,FB=4,FC=6,14A=8,14B=1 3:14B=2 4:FB=5,FC=7,14B=3 5:FB=6,FC=8,14B=4 6:FB=7,FC=9,14B=5
7:14B=6 8:FB=8,FC=A,14B=7 9:FB=9,FC=B,14B=8 10:FB=A,FC=C,14A=14,14B=1 11:F9=1E,14B=2 12:14B=3 13:14B=4 14:14B=5 15:F9=1D,14B=6 16:14B=7 17:14B=8
18:14B=9 19:F9=1C,14B=A 20:14B=B 21:14B=C 22:14B=D 23:F9=1B,14B=E 24:14B=F 25:14B=10 26:14B=11 27:F9=1A,14B=12 28:14B=13 29:14B=14
30:F1=40,F4=2,F5=2,F8=2C,14A=10,14B=1 31:14B=2 32:14B=3 33:14B=4 34:14B=5 35:14B=6 36:14B=7 37:14B=8 38:14B=9 39:14B=A 40:14B=B 41:14B=C 42:14B=D
43:14B=E 44:14B=F 45:14B=10 46:F8=2F,FB=0,14A=13,14B=1 47:14B=2 48:14B=3 49:14B=4 50:14B=5 51:14B=6 52:14B=7 53:14B=8 54:14B=9 55:14B=A 56:14B=B
57:14B=C 58:14B=D 59:14B=E 60:14B=F 61:14B=10 62:14B=11 63:14B=12 64:14B=13 65:14A=28,14B=1,159=0 66:FB=9,FC=B,14B=2 67:F9=1B,14B=3 68:14B=4
69:F9=1C,14B=5 70:14B=6 71:F9=1D,14B=7 72:14B=8 73:F9=1E,14B=9 74:FB=8,FC=A,14B=A 75:F9=1F,14B=B 76:14B=C 77:14B=D 78:14B=E 79:14B=F 80:14B=10
81:14B=11 82:FB=7,FC=9,14B=12 83:14B=13 84:14B=14 85:14B=15 86:14B=16 87:14B=17 88:14B=18 89:14B=19 90:FB=6,FC=8,14B=1A 91:14B=1B 92:14B=1C 93:14B=1D
94:14B=1E 95:14B=1F 96:14B=20 97:14B=21 98:FB=5,FC=7,14B=22 99:14B=23 100:14B=24 101:14B=25 102:14B=26 103:14B=27 104:14B=28
105:F8=3F,FB=0,FC=0,146=0,149=0,14A=0,14B=0
""",
    ("cheer", 2): """
0:146=80,147=1,148=2,149=C,14A=1,159=2 1:148=1 2:F8=27,F9=1F,FB=4,FC=6,14A=8,14B=1 3:14B=2 4:FB=5,FC=7,14B=3 5:FB=6,FC=8,14B=4 6:FB=7,FC=9,14B=5
7:14B=6 8:FB=8,FC=A,14B=7 9:FB=9,FC=B,14B=8 10:FB=A,FC=C,14A=14,14B=1 11:F9=1E,14B=2 12:14B=3 13:14B=4 14:14B=5 15:F9=1D,14B=6 16:14B=7 17:14B=8
18:14B=9 19:F9=1C,14B=A 20:14B=B 21:14B=C 22:14B=D 23:F9=1B,14B=E 24:14B=F 25:14B=10 26:14B=11 27:F9=1A,14B=12 28:14B=13 29:14B=14
30:F1=40,F4=2,F5=2,F8=2C,14A=10,14B=1 31:14B=2 32:14B=3 33:14B=4 34:14B=5 35:14B=6 36:14B=7 37:14B=8 38:14B=9 39:14B=A 40:14B=B 41:14B=C 42:14B=D
43:14B=E 44:14B=F 45:14B=10 46:F8=2F,FB=0,14A=13,14B=1 47:14B=2 48:14B=3 49:14B=4 50:14B=5 51:14B=6 52:14B=7 53:14B=8 54:14B=9 55:14B=A 56:14B=B
57:14B=C 58:14B=D 59:14B=E 60:14B=F 61:14B=10 62:14B=11 63:14B=12 64:14B=13 65:F8=2C,FB=A,14A=10,14B=1,159=1 66:14B=2 67:14B=3 68:14B=4 69:14B=5
70:14B=6 71:14B=7 72:14B=8 73:14B=9 74:14B=A 75:14B=B 76:14B=C 77:14B=D 78:14B=E 79:14B=F 80:14B=10 81:F8=2F,FB=0,14A=13,14B=1 82:14B=2 83:14B=3
84:14B=4 85:14B=5 86:14B=6 87:14B=7 88:14B=8 89:14B=9 90:14B=A 91:14B=B 92:14B=C 93:14B=D 94:14B=E 95:14B=F 96:14B=10 97:14B=11 98:14B=12 99:14B=13
100:14A=28,14B=1,159=0 101:FB=9,FC=B,14B=2 102:F9=1B,14B=3 103:14B=4 104:F9=1C,14B=5 105:14B=6 106:F9=1D,14B=7 107:14B=8 108:F9=1E,14B=9
109:FB=8,FC=A,14B=A 110:F9=1F,14B=B 111:14B=C 112:14B=D 113:14B=E 114:14B=F 115:14B=10 116:14B=11 117:FB=7,FC=9,14B=12 118:14B=13 119:14B=14
120:14B=15 121:14B=16 122:14B=17 123:14B=18 124:14B=19 125:FB=6,FC=8,14B=1A 126:14B=1B 127:14B=1C 128:14B=1D 129:14B=1E 130:14B=1F 131:14B=20
132:14B=21 133:FB=5,FC=7,14B=22 134:14B=23 135:14B=24 136:14B=25 137:14B=26 138:14B=27 139:14B=28 140:F8=3F,FB=0,FC=0,146=0,149=0,14A=0,14B=0
""",
}


def keep(mem):
    """The RAM and I/O of a call's result, without the image and the call stub, for the next call."""
    return {a: v for a, v in mem.items() if a < 0x1000 or a >= 0x7000 or 0x2000 <= a < 0x5000}


def start(entry, r0, mem=None):
    return cp1610.call(IMAGE, entry, [r0, 0x1111, 0x2222], dict(mem or {0x147: 1}))


def ticks(mem, n):
    """The memory before each of n sound ticks."""
    for _ in range(n):
        yield mem
        mem = keep(cp1610.call(IMAGE, TICK, [], mem).mem)


def parse(text):
    out = {}
    for item in text.split():
        t, changes = item.split(":")
        out[int(t)] = {(0x100 + int(k, 16) if len(k) < 3 else int(k, 16)): int(v, 16) for k, v in (c.split("=") for c in changes.split(","))}
    return out


class BuiltInTraces(unittest.TestCase):
    def test_every_tick_of_razz_whistle_and_cheer(self):
        entries = {"razz": RAZZ, "whistle": WHISTLE, "cheer": CHEER}
        for (name, r0), text in TRACES.items():
            want = parse(text)
            state = dict.fromkeys(CELLS, 0)
            for t, mem in enumerate(ticks(keep(start(entries[name], r0).mem), max(want) + 4)):
                if state[0x14A] > 1:
                    state[0x14A] -= 1
                state.update(want.get(t, {}))
                with self.subTest(sound=name, r0=r0, tick=t):
                    self.assertEqual({a: mem.get(a, 0) for a in CELLS}, state)

    def test_the_step_counter_goes_down_between_waits_only_for_the_noise_engine(self):
        for kind, want in ((12, 3), (6, 4)):
            with self.subTest(type=kind):
                mem = keep(cp1610.call(IMAGE, TICK, [], {0x147: 3, 0x148: 9, 0x149: kind, 0x14A: 4}).mem)
                self.assertEqual((mem.get(0x148), mem.get(0x14A)), (8, want))
        for held in (0, 1):
            with self.subTest(counter=held):
                self.assertEqual(cp1610.call(IMAGE, TICK, [], {0x147: 3, 0x148: 9, 0x149: 12, 0x14A: held}).mem.get(0x14A, 0), held)

    def test_programs_call_the_step_counter_at_1a97(self):
        for kind, held, want in ((12, 4, 3), (12, 1, 1), (12, 0, 0), (6, 4, 4)):
            with self.subTest(type=kind, counter=held):
                res = cp1610.call(IMAGE, 0x1A97, [], {0x149: kind, 0x14A: held})
                self.assertEqual(res.mem.get(0x14A, 0), want)

    def test_the_registers_on_return(self):
        for entry in (RAZZ, CHEER, WHISTLE):
            with self.subTest(entry=hex(entry)):
                res = start(entry, 4)
                self.assertEqual(list(res.r[:6]), [0, 0x1111, 0x2222, 0x80, 0x155, 0])

    def test_a_higher_priority_sound_is_not_replaced(self):
        for entry in (RAZZ, CHEER, WHISTLE):
            with self.subTest(entry=hex(entry)):
                mem = start(entry, 4, {0x146: 0x81, 0x149: 2, 0x35F: 0x5123, 0x147: 1}).mem
                self.assertEqual([mem.get(a, 0) for a in (0x146, 0x149, 0x35F, 0x159)], [0x81, 2, 0x5123, 0])
                mem = start(entry, 4, {0x146: 0x80, 0x147: 1}).mem
                self.assertEqual([mem.get(a, 0) for a in (0x146, 0x149, 0x159)], [0x80, 12, 4])

    def test_the_main_loop_step_after_a_built_in_end_returns_to_its_caller(self):
        """razz and whistle end as a stream does, but leave nothing to go on with: the step clears the cells and returns."""
        for entry in (RAZZ, WHISTLE):
            mem = keep(start(entry, 1).mem)
            for _ in range(400):
                mem = keep(cp1610.call(IMAGE, TICK, [], mem).mem)
                if mem.get(0x145) == 0xFF:
                    break
            with self.subTest(entry=hex(entry)):
                after = cp1610.call(IMAGE, STEP, [], mem, limit=2000)
                self.assertEqual([after.mem.get(a, 0) for a in (0x145, 0x146, 0x149)], [0, 0, 0])
                self.assertEqual((after.r[5], after.r[6]), (cp1610.STUB + 3, cp1610.STACK))


class KeyClickEntries(unittest.TestCase):
    """$1607 and $160A, the key click programs call: not played, but the call returns with nothing changed."""

    def test_both_return_to_the_caller(self):
        before = {0x145: 0, 0x146: 0x80, 0x149: 2, 0x159: 9, 0x35F: 0x5123}
        for entry in (0x1607, 0x160A):
            with self.subTest(entry=hex(entry)):
                res = cp1610.call(IMAGE, entry, [1, 2, 3, 4], dict(before), limit=2000)
                self.assertEqual(list(res.r[:4]), [1, 2, 3, 4])
                self.assertEqual((res.r[6], {a: res.mem.get(a) for a in before}), (cp1610.STACK, before))


class CodeAfterAStream(unittest.TestCase):
    """$1AAD with a stream ended: the code at $035F is entered as if the step's caller had called it, the return in R5 and also pushed, R0 = 0."""

    CODE = 0x7200
    AFTER = cp1610.STUB + 3                 # the word after the program's own `jsr r5,$1AAD`
    ENDED = {0x145: 0xFF, 0x146: 0x80, 0x149: 2, 0x35F: CODE}

    def step(self, code):
        return cp1610.call(IMAGE, STEP, [0x5555], {**self.ENDED, **{self.CODE + i: w for i, w in enumerate(code)}}, limit=2000)

    def test_code_that_returns_through_r5(self):
        # mvo r0,$230; mvo r5,$231; pulr r2; mvo r2,$232; jr r5
        res = self.step([0x240, 0x230, 0x245, 0x231, 0x2B2, 0x242, 0x232, 0x0AF])
        self.assertEqual([res.mem.get(a) for a in (0x230, 0x231, 0x232)], [0, self.AFTER, self.AFTER])
        self.assertEqual([res.mem.get(a, 0) for a in (0x145, 0x146, 0x149)], [0, 0, 0])
        self.assertEqual(res.r[6], cp1610.STACK)

    def test_code_that_returns_by_popping(self):
        # mvo r0,$230; pulr r7
        res = self.step([0x240, 0x230, 0x2B7])
        self.assertEqual((res.mem.get(0x230), res.r[6]), (0, cp1610.STACK))


if __name__ == "__main__":
    unittest.main()
