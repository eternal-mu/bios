# SPDX-License-Identifier: MPL-2.0
"""The a5200 savestate parser (tools/emuboot/a5200state.py) on a synthetic state of known content."""
import struct
import unittest

from emuboot import a5200state as state


def _int(v):
    return struct.pack("<I", abs(v) | (0x80000000 if v < 0 else 0))


def make_state(mem=None, pc=0x8000, a=1, cart_type=6, names=("", "", "", "", "", "", "", "")):
    b = bytearray(b"ATARI5200" + bytes([4, 1]) + bytes([1, 4]))
    b += b"".join(_int(v) for v in (0, 0, 2, 6))
    b += _int(cart_type)
    for n in names:
        b += _int(0) + struct.pack("<H", len(n)) + n.encode()
    b += bytes(range(14)) + struct.pack("<HH", 0x2000, 0x3000) + _int(5) + _int(6) + _int(-7)
    b += bytes([a, 0x37, 0xFF, 2, 3, 0])
    b += bytes(mem or bytearray(65536)) + bytes(65536) + struct.pack("<H", pc)
    b += bytes(range(100, 143)) + _int(1) + _int(7)
    b += bytes([0, 0, 0, 0]) + b"".join(_int(0) for _ in range(4)) + bytes([0, 0])
    b += bytes([0xFF, 0xF7, 0x41, 2]) + b"".join(_int(0) for _ in range(5)) + bytes([9, 8, 7, 6, 5, 4, 3, 2, 1])
    return bytes(b)


class StateTests(unittest.TestCase):
    def test_walks_the_modules(self):
        mem = bytearray(65536)
        mem[0x400], mem[0x21C] = 1, 0x5A
        s = state.parse_state(make_state(mem, pc=0xFC00, a=0x77, names=("", "N/A", "", "", "", "", "", "")))
        self.assertEqual(s.mem[0x400], 1)
        self.assertEqual(s.mem[0x21C], 0x5A)
        self.assertEqual(s["cpu.A"], 0x77)
        self.assertEqual(s["cpu.PC"], 0xFC00)
        self.assertEqual(s["antic.DMACTL"], 0)
        self.assertEqual(s["antic.dlist"], 0x2000)
        self.assertEqual(s["antic.ypos"], -7)
        self.assertEqual(s["gtia.HPOSP0"], 100)
        self.assertEqual(s["gtia.consol_mask"], 100 + 42)
        self.assertEqual(s["pokey.IRQEN"], 0x41)
        self.assertEqual(s["pokey.AUDF1"], 9)
        self.assertEqual(s["pokey.AUDCTL"], 1)

    def test_rejects_other_data(self):
        with self.assertRaises(state.StateError):
            state.parse_state(b"not a state")
        with self.assertRaises(state.StateError):
            state.parse_state(make_state()[:200])

    def test_consol_written_is_the_complement_of_the_mask(self):
        s = state.parse_state(make_state())
        s.fields["gtia.consol_mask"] = 0x0B
        self.assertEqual(state.consol_written(s), 4)


if __name__ == "__main__":
    unittest.main()
