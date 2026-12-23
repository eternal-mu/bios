# SPDX-License-Identifier: MPL-2.0
"""Direct entries and stray returns: a cart that calls a routine's own fixed address gets the routine with the slot's
register contract, and a return into the two stray addresses leaves the cart running. Skipped without cvrun."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import cvmeasure  # noqa: E402
from test_handoff import IMAGE, SEED, probe_cart  # noqa: E402

# routine, entry, slot, setup (registers in) of the call
ROWS = [
    ("CONTROLLER_SCAN", 0x114A, 0x1F76, []),
    ("DECODER", 0x118B, 0x1F79, [("a", 0), ("b", 0)]),
    ("FILL_VRAM", 0x18D4, 0x1F82, [("a", 0x5A), ("bc", 0x0010), ("de", 0x0100)]),
    ("MODE_1", 0x18E9, 0x1F85, []),
    ("PUT_VRAM", 0x1C27, 0x1FBE, [("a", 2), ("de", 0x0040), ("hl", 0x0000), ("iy", 3)]),
    ("TURN_OFF_SOUND", 0x023B, 0x1FD6, []),
    ("WRITE_REGISTER", 0x1CCA, 0x1FD9, [("bc", 0x0703)]),
    ("WRITE_VRAM", 0x1D01, 0x1FDF, [("hl", 0x0000), ("de", 0x0200), ("bc", 0x0008)]),
    ("READ_VRAM", 0x1D3E, 0x1FE2, [("de", 0x0000), ("hl", 0x7100), ("bc", 0x0008)]),
    ("SOUND_INIT", 0x0213, 0x1FEE, [("b", 0), ("hl", 0x7100)]),
    ("RAND_GEN", 0x003B, 0x1FFD, []),
    # helpers with no slot: the full routine's result on the path the entry joins (the controller reset has its own test below)
    ("PUT_VRAM, VRAM path", 0x1C4F, 0x1FBE, [("a", 2), ("de", 0x0040), ("hl", 0x0000), ("iy", 3)]),
    ("MODE_1 tail", 0x18F7, 0x1F85, []),
]
OUT = 0x7200
DBNCE_BUFF, S0_C0, S1_C1 = 0x73D7, 0x73EE, 0x73F1  # defs.inc; the debounce buffer is 22 bytes


def lo_hi(n):
    return [n & 255, n >> 8]


def load(reg, v):
    return {"a": [0x3E, v], "b": [0x06, v], "bc": [0x01] + lo_hi(v), "de": [0x11] + lo_hi(v), "hl": [0x21] + lo_hi(v),
            "iy": [0xFD, 0x21] + lo_hi(v)}[reg]


def program(setup, call_to):
    """Registers in, CALL, then the registers out to OUT, then the marker."""
    code = [0x31] + lo_hi(0x7300)                      # ld sp,$7300
    for r, v in setup:
        code += load(r, v)
    code += [0xCD] + lo_hi(call_to)
    code += [0x22] + lo_hi(OUT), [0xED, 0x53] + lo_hi(OUT + 2), [0xED, 0x43] + lo_hi(OUT + 4)
    code += [0xF5, 0xE1, 0x22] + lo_hi(OUT + 6)       # push af, pop hl, ld (OUT+6),hl
    code += [0x3E, 0x10, 0xD3, 0x20, 0x18, 0xFE]
    return bytes(flat(code))


def flat(x):
    for i in x:
        if isinstance(i, (list, tuple)):
            yield from flat(i)
        else:
            yield i


def cart(code):
    c = bytearray(probe_cart())
    c[0x100:0x100 + len(code)] = bytes(code)
    return bytes(c)


def run(code, frames=1000):
    """(ram, vram) at the marker, or None when the cart never gets there."""
    with tempfile.TemporaryDirectory() as d:
        rom, js = os.path.join(d, "p.rom"), os.path.join(d, "p.json")
        with open(rom, "wb") as f:
            f.write(cart(code))
        r = subprocess.run([cvmeasure.CVRUN, "--bios", IMAGE, "--cart", rom, "--out", js, "--until", "0x10",
                            "--max-frames", str(frames), "--seed", str(SEED)], capture_output=True)
        if r.returncode or not os.path.exists(js):
            return None
        with open(js) as f:
            ev = [e for e in json.load(f)["events"] if e["m"] == 0x10]
    return (bytes.fromhex(ev[0]["ram"]), bytes.fromhex(ev[0]["vram"])) if ev else None


def regs(ram):
    return ram[OUT - 0x7000:OUT - 0x7000 + 8]


@unittest.skipUnless(cvmeasure.available(), "cvrun is not installed")
class Entries(unittest.TestCase):
    def test_every_entry_runs_its_routine(self):
        for name, entry, slot, setup in ROWS:
            with self.subTest(name):
                via_entry = run(program(setup, entry))
                self.assertIsNotNone(via_entry, f"{name}: the cart never came back from {entry:04X}")
                if slot is None:
                    continue
                via_slot = run(program(setup, slot))
                self.assertEqual(regs(via_entry[0]), regs(via_slot[0]), f"{name}: registers differ")
                self.assertEqual(via_entry[1], via_slot[1], f"{name}: VRAM differs")


@unittest.skipUnless(cvmeasure.available(), "cvrun is not installed")
class HelperEntries(unittest.TestCase):
    def test_controller_reset_clears_the_debounce_and_spinner_state(self):
        dirty = [0x3E, 0xAA] + [x for a in (DBNCE_BUFF, DBNCE_BUFF + 21, S0_C0, S1_C1) for x in (0x32, a & 255, a >> 8)]
        got = run(bytes(flat([0x31, lo_hi(0x7300), dirty, 0xCD, lo_hi(0x1105), 0x3E, 0x10, 0xD3, 0x20, 0x18, 0xFE])))
        self.assertIsNotNone(got, "the cart never came back from 1105")
        for a in (DBNCE_BUFF, DBNCE_BUFF + 21, S0_C0, S1_C1):
            self.assertEqual(got[0][a - 0x7000], 0, hex(a))


@unittest.skipUnless(cvmeasure.available(), "cvrun is not installed")
class DelayEntries(unittest.TestCase):
    """196B waits HL x 7,686 T-states plus 24 from the CALL to the return (HL = 0 is 65,536 units); 1968 loads HL = $1700 and falls in."""
    UNIT, FIXED = 7686, 24

    def cost(self, entry, hl=None):
        regs = {} if hl is None else {"hl": hl}
        return cvmeasure.measure(IMAGE, entry, regs, frames=2500)

    def test_196b_costs_seven_thousand_six_hundred_eighty_six_a_unit(self):
        for hl in (1, 2, 4000):
            with self.subTest(hl=hl):
                self.assertEqual(self.cost(0x196B, hl), self.UNIT * hl + self.FIXED)

    def test_1968_is_the_title_delay(self):
        # the total, plus the 11 T-states of the three-byte load of HL that the call itself runs first
        self.assertEqual(self.cost(0x1968), self.UNIT * 0x1700 + self.FIXED + 11)

    def test_registers_and_flags_out(self):
        # BC, IX, IY set before the call come back unchanged; HL = DE = A = 0, F = $44
        got = run(program([("bc", 0x1234), ("iy", 0x5678), ("hl", 3), ("de", 0x9ABC), ("a", 0xEE)], 0x196B))
        self.assertIsNotNone(got, "the cart never came back from 196B")
        hl, de, bc, af = (int.from_bytes(regs(got[0])[i:i + 2], "little") for i in (0, 2, 4, 6))
        self.assertEqual((hl, de, bc, af), (0, 0, 0x1234, 0x0044))

    def test_1968_leaves_the_other_registers_alone(self):
        got = run(program([("bc", 0x1234), ("iy", 0x5678)], 0x1968), frames=2500)
        self.assertIsNotNone(got, "the cart never came back from 1968")
        hl, de, bc, af = (int.from_bytes(regs(got[0])[i:i + 2], "little") for i in (0, 2, 4, 6))
        self.assertEqual((hl, de, bc, af), (0, 0, 0x1234, 0x0044))


@unittest.skipUnless(cvmeasure.available(), "cvrun is not installed")
class StrayReturns(unittest.TestCase):
    def stray(self, addr, pre=()):
        """The cart pushes the return address and addr, then RETs into addr."""
        # ld sp; pre; ld hl,done; push hl; ld hl,addr; push hl; ret; done: marker
        body = list(pre)
        done = 0x8100 + 3 + len(body) + 3 + 1 + 3 + 1 + 1
        code = [0x31] + lo_hi(0x7300) + body + [0x21] + lo_hi(done) + [0xE5, 0x21] + lo_hi(addr) + [0xE5, 0xC9]
        code += [0x3E, 0x10, 0xD3, 0x20, 0x18, 0xFE]
        return run(code)

    def test_return_to_0100_is_a_bare_ret(self):
        # IX = $7200 with (IX+5) = 7: nothing may touch it, and the cart goes on
        pre = [0xDD, 0x21] + lo_hi(0x7200) + [0x3E, 7, 0x32] + lo_hi(0x7205)
        got = self.stray(0x0100, pre)
        self.assertIsNotNone(got, "the cart never came back from 0100")
        self.assertEqual(got[0][0x205], 7)

    def test_return_to_1ae1_writes_the_digit(self):
        got = self.stray(0x1AE1, [0x11] + lo_hi(0x0123))   # DE = a name-table index
        self.assertIsNotNone(got, "the cart never came back from 1AE1")
        self.assertEqual(got[1][0x1800 + 0x0123], 0x34)


if __name__ == "__main__":
    unittest.main()
