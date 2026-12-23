# SPDX-License-Identifier: MPL-2.0
"""Hand-off state of the open image on the headless core: RAM the boot must leave alone, the VDP status flag, and the VRAM footprint. Skipped without cvrun."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import cvmeasure  # noqa: E402

IMAGE = os.path.join(HERE, "prebuilt", "colecovision.bin")
SEED = 1


def probe_cart(name=b"AB/CDEF/1982\x00"):
    """A cart that stores the VDP status and the data-port read at 0x7040/0x7041, then raises marker 0x10."""
    code = bytes([0xDB, 0xBF, 0x32, 0x40, 0x70, 0xDB, 0xBE, 0x32, 0x41, 0x70, 0x3E, 0x10, 0xD3, 0x20, 0x18, 0xFE])
    c = bytearray([0xFF]) * 0x2000
    c[0], c[1] = 0xAA, 0x55
    for o, v in ((2, 0x7100), (4, 0x7180), (6, 0x7200), (8, 0x7300), (10, 0x8100)):
        c[o], c[o + 1] = v & 255, v >> 8
    for o in range(0x0C, 0x24, 3):
        c[o:o + 3] = bytes([0xC9, 0, 0])
    c[0x24:0x24 + len(name)] = name
    c[0x100:0x100 + len(code)] = code
    return bytes(c)


def run_cart(rom_bytes, seed=SEED):
    """The RAM at the hand-off marker for one cart."""
    with tempfile.TemporaryDirectory() as d:
        rom, js = os.path.join(d, "p.rom"), os.path.join(d, "p.json")
        with open(rom, "wb") as f:
            f.write(rom_bytes)
        subprocess.run([cvmeasure.CVRUN, "--bios", IMAGE, "--cart", rom, "--out", js, "--until", "0x10",
                        "--max-frames", "3000", "--seed", str(seed)], check=True, capture_output=True)
        with open(js) as f:
            data = json.load(f)
    return bytes.fromhex([e for e in data["events"] if e["m"] == 0x10][0]["ram"])


def power_on(seed):
    x = (0x9E3779B9 ^ seed) & 0xFFFFFFFF
    out = []
    for _ in range(0x400 + 0x4000):
        x ^= (x << 13) & 0xFFFFFFFF
        x ^= x >> 17
        x ^= (x << 5) & 0xFFFFFFFF
        out.append((x >> 8) & 0xFF)
    return bytes(out[:0x400]), bytes(out[0x400:])


@unittest.skipUnless(cvmeasure.available(), "cvrun is not installed")
class Handoff(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as d:
            rom, js = os.path.join(d, "p.rom"), os.path.join(d, "p.json")
            with open(rom, "wb") as f:
                f.write(probe_cart())
            subprocess.run([cvmeasure.CVRUN, "--bios", IMAGE, "--cart", rom, "--out", js, "--until", "0x10",
                            "--max-frames", "3000", "--seed", str(SEED)], check=True, capture_output=True)
            with open(js) as f:
                data = json.load(f)
        ev = [e for e in data["events"] if e["m"] == 0x10][0]
        cls.frame = ev["frame"]
        cls.ram, cls.vram = bytes.fromhex(ev["ram"]), bytes.fromhex(ev["vram"])
        cls.pram, cls.pvram = power_on(SEED)

    def test_boot_holds_its_full_length(self):
        """the boot screen lasts the expected 770 frames, so a game's hand-off comes at the same time."""
        self.assertEqual(self.frame, 770)

    def test_boot_variables_untouched(self):
        self.assertEqual(self.ram[0x380:0x38E], self.pram[0x380:0x38E])

    def test_status_frame_flag_set(self):
        self.assertTrue(self.ram[0x40] & 0x80)

    def test_read_ahead_holds_title_byte(self):
        self.assertNotEqual(self.ram[0x41], self.pram[0x41])
        self.assertTrue(0x20 <= self.ram[0x41] < 0x7F)

    def test_vram_footprint(self):
        for a in range(0x4000):
            if self.vram[a]:
                ok = a < 0x480 or 0x1800 <= a < 0x1B00 or 0x2003 <= a < 0x2012
                self.assertTrue(ok, hex(a))
        for a in range(0x1800, 0x1B00):
            if self.vram[a]:
                self.assertIn((a - 0x1800) // 32, (14, 16, 21))

    def test_patterns_above_143_zero(self):
        self.assertFalse(any(self.vram[144 * 8:0x1800]))


@unittest.skipUnless(cvmeasure.available(), "cvrun is not installed")
class TitleWords(unittest.TestCase):
    """$73AD-$73B4 at hand-off: 8, the second segment's length, 4, the third segment's address; $73A9-$73AC stay at power-on."""

    def words(self, name):
        ram = run_cart(probe_cart(name))
        w = lambda a: ram[a - 0x7000] | ram[a - 0x7000 + 1] << 8
        return w(0x73AD), w(0x73AF), w(0x73B1), w(0x73B3), ram

    def check(self, name, length, ptr):
        eight, ln, four, p, ram = self.words(name)
        self.assertEqual((eight, ln, four, p), (8, length, 4, ptr))
        self.assertEqual(ram[0x3A9:0x3AD], power_on(SEED)[0][0x3A9:0x3AD])

    def test_three_segments(self):
        self.check(b"AB/CDEF/1982\x00", 4, 0x8024 + 8)

    def test_two_segments_third_is_the_terminator(self):
        self.check(b"AB/CDEF\x00", 4, 0x8024 + 7)

    def test_one_segment(self):
        self.check(b"AB\x00", 0, 0x8024 + 2)

    def test_empty_second_segment(self):
        self.check(b"AB//1982\x00", 0, 0x8024 + 4)

    def test_nul_after_glyph_byte_inside_first_segment(self):
        """The routine counts through a 00 and stops only at the slash."""
        self.check(b"A\x1d\x00B/CDEF/1982\x00", 4, 0x8024 + 10)

    def test_no_slash_long_name_splits_at_32(self):
        self.check(b"A" * 40 + b"\x00", 8, 0x8024 + 40)


if __name__ == "__main__":
    unittest.main()
