# SPDX-License-Identifier: MPL-2.0
import os
import struct
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile
import zlib

from emuboot import neogeo

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))


def fake_neo(flag=2):
    """A .neo file laid out like testcarts/neogeo/make_neo.py writes it, with a recognisable P ROM."""
    p = bytearray(0x10000)
    for i in range(0, len(p), 2):
        p[i], p[i + 1] = i & 0xFF, (i >> 8) & 0xFF
    p[neogeo.FLAG_OFFSET] = flag
    sw = bytearray(p)
    sw[0::2], sw[1::2] = p[1::2], p[0::2]
    hdr = bytearray(4096)
    hdr[0:4] = b"NEO\x01"
    struct.pack_into("<6I", hdr, 4, 0x10000, 0x20000, 0x20000, 0x20000, 0, 0x40000)
    return bytes(hdr) + bytes(sw) + b"\x11" * 0x20000 + b"\x22" * 0x20000 + b"\x33" * 0x20000 + b"\x44" * 0x40000, bytes(p)


class HandOffState(unittest.TestCase):
    """The save states of a boot with the jingle and one without it, compared at hand-off."""

    SIZE = 230966

    def differs(self, *at, size=SIZE):
        a, b = bytearray(size), bytearray(size)
        for i in at:
            b[i] ^= 1
        return neogeo.state_differences(bytes(a), bytes(b))

    def test_work_ram_sound_ram_and_chip_registers_are_compared(self):
        z80, ram, chip = self.SIZE - 2103, 0x278B1, 0x37907
        for at in (ram, ram + 0xFFFF, z80 + 38, z80 + 38 + 2047, z80, z80 + 26, chip + 5 + 0x40, chip + 5 + 0xA1, self.SIZE - 2103 - 16 - 1, 0x12828):
            self.assertEqual(self.differs(at), ["%06X" % at], hex(at))
        self.assertEqual(self.differs(), [])

    def test_what_no_program_can_read_is_not(self):
        z80, chip = self.SIZE - 2103, 0x37907
        for at in (10, 17, 0x378C4 + 50, chip + 45, chip + 517, chip + 546, chip + 583 + 13 * 23, z80 - 72, z80 - 33, z80 + 18, z80 + 27):
            self.assertEqual(self.differs(at), [], hex(at))

    def test_states_that_cannot_be_compared_say_so(self):
        for a, b in ((b"", b""), (bytes(self.SIZE), bytes(self.SIZE - 1)), (bytes(100), bytes(100))):
            self.assertEqual(neogeo.state_differences(a, b), ["no comparable save state"])

    def test_the_parked_sound_program_replaces_the_m_rom_alone(self):
        neo, _ = fake_neo()
        out = neogeo.with_parked_m1(neo)
        self.assertEqual(len(out), len(neo))
        before, after = neogeo.neo_parts(neo), neogeo.neo_parts(out)
        self.assertEqual([k for k in before if before[k] != after[k]], ["m"])
        self.assertEqual(after["m"][:4], b"\xf3\x31\xfc\xff")                  # di; ld sp
        self.assertEqual(after["m"][0x66], 0xF5)                               # its NMI handler


class CartTest(unittest.TestCase):
    def test_eyecatch_flag_patches_exactly_one_p_rom_byte(self):
        neo, p = fake_neo(2)
        self.assertEqual(neogeo.eyecatch_flag(neo), 2)
        out = neogeo.with_eyecatch_flag(neo, 0)
        self.assertEqual(neogeo.eyecatch_flag(out), 0)
        self.assertEqual(sum(a != b for a, b in zip(neo, out)), 1)
        unswapped = bytearray(neogeo.neo_parts(out)["p"])
        unswapped[0::2], unswapped[1::2] = unswapped[1::2], unswapped[0::2]
        self.assertEqual(unswapped[neogeo.FLAG_OFFSET], 0)
        self.assertEqual(bytes(unswapped[:neogeo.FLAG_OFFSET]), p[:neogeo.FLAG_OFFSET])

    def test_not_a_neo_file_is_refused(self):
        with self.assertRaises(ValueError):
            neogeo.with_eyecatch_flag(b"nope" * 2000, 0)

    def test_the_committed_cart_ships_with_flag_2_and_the_marker(self):
        with open(os.path.join(ROOT, neogeo.CART), "rb") as f:
            neo = f.read()
        self.assertEqual(neogeo.eyecatch_flag(neo), 2)
        p = bytearray(neogeo.neo_parts(neo)["p"])
        p[0::2], p[1::2] = p[1::2], p[0::2]
        self.assertIn(b"RBOK", bytes(p))          # the pass marker the boot check waits for is in the cart's code

    def test_parts_sizes(self):
        neo, _ = fake_neo()
        parts = neogeo.neo_parts(neo)
        self.assertEqual({k: len(v) for k, v in parts.items()}, {"p": 0x10000, "s": 0x20000, "m": 0x20000, "v1": 0x20000, "v2": 0, "c": 0x40000})

    def test_mame_softlist_is_wellformed_and_hashes_match_the_files(self):
        neo, _ = fake_neo()
        xml, files = neogeo.mame_softlist(neo)
        root = ET.fromstring(xml.split("\n", 2)[2])      # past the DOCTYPE line
        self.assertEqual(root.get("name"), "neogeo")
        roms = {r.get("name"): r for r in root.iter("rom")}
        self.assertEqual(sorted(roms), ["c1", "c2", "m1", "p1", "s1", "v1"])
        for name, data in files.items():
            self.assertEqual(roms[name].get("crc"), "%08x" % (zlib.crc32(data) & 0xFFFFFFFF))
        self.assertEqual(files["c1"] + files["c2"], b"\x44" * 0x40000)


class SysdirTest(unittest.TestCase):
    comps = {"sm1": b"S" * 8, "sfix": b"F" * 8, "zoom": b"Z" * 8}
    image = bytes(range(8))

    def build(self, system, region, swap=True):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        path = neogeo.sysdir_for_image(os.path.join(d.name, "sys"), system, region, self.image, self.comps, swap)
        with zipfile.ZipFile(path) as z:
            return os.path.basename(path), {n: z.read(n) for n in z.namelist()}

    def test_mvs_container_has_the_region_member_and_all_companions(self):
        for region, name in (("eu", "sp-s2.sp1"), ("us", "sp-u2.sp1"), ("jp", "japan-j3.bin"), ("as", "sp-45.sp1")):
            cname, m = self.build("mvs", region)
            self.assertEqual(cname, "neogeo.zip")
            self.assertEqual(sorted(m), sorted([name, "000-lo.lo", "sfix.sfix", "sm1.sm1"]))
            self.assertEqual(m[name], bytes([1, 0, 3, 2, 5, 4, 7, 6]))     # 16-bit swapped
            self.assertEqual(m["sm1.sm1"], b"S" * 8)

    def test_aes_container_has_no_sm1_or_sfix(self):
        cname, m = self.build("aes", "eu")
        self.assertEqual((cname, sorted(m)), ("aes.zip", ["000-lo.lo", "neo-epo.bin"]))
        self.assertEqual(sorted(self.build("aes", "jp")[1]), ["000-lo.lo", "neo-po.bin"])
        self.assertEqual(sorted(self.build("aes", "us")[1]), ["000-lo.lo", "neo-epo.bin"])

    def test_swap_switch_off_writes_plain_order(self):
        self.assertEqual(self.build("mvs", "eu", swap=False)[1]["sp-s2.sp1"], self.image)

    def test_probe_reads_the_result_block(self):
        pr = neogeo.probe()
        blk = bytearray(0x40)
        self.assertFalse(pr.handed_off(bytes(blk)))
        blk[0:4] = b"NGRB"
        blk[0x14:0x18] = struct.pack(">I", 77)
        self.assertTrue(pr.handed_off(bytes(blk)))
        self.assertFalse(pr.passed(bytes(blk)))
        self.assertEqual(pr.ticks(bytes(blk)), 77)
        blk[0x24:0x28] = b"RBOK"
        self.assertTrue(pr.passed(bytes(blk)))

class AliveWindowTest(unittest.TestCase):
    def test_only_the_mvs_eyecatch_case_gets_the_long_window(self):
        self.assertEqual(neogeo.alive_window("mvs", "eyecatch"), neogeo.EYECATCH_WINDOW)
        self.assertEqual(neogeo.alive_window("mvs", "plain"), neogeo.ALIVE_WINDOW)
        self.assertEqual(neogeo.alive_window("aes", "eyecatch"), neogeo.ALIVE_WINDOW)
        self.assertGreater(neogeo.EYECATCH_WINDOW, 90)   # longer than the BIOS-run eye-catcher (90 vertical blanks)


if __name__ == "__main__":
    unittest.main()
