# SPDX-License-Identifier: MPL-2.0
"""The test disc builder: a free disc with blank licence sectors, well formed Mode 2 Form 1 sectors, one image per region."""
import os
import struct
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.join(ROOT, "testcarts", "ps1"))
import ps1layout as layout  # noqa: E402
import ps1mips as mips  # noqa: E402
import ps1mkdisc as mkdisc  # noqa: E402

EXE = mkdisc.ps_exe(bytes(range(256)) * 8)


def user(image, lba):
    return image[lba * 2352 + 24:lba * 2352 + 24 + 2048]


def directory(image, lba):
    out, data, at = {}, user(image, lba), 0
    while at < 2048 and data[at]:
        n = data[at]
        rec = data[at:at + n]
        name = rec[33:33 + rec[32]]
        if name not in (b"\0", b"\1"):
            out[name.decode()] = (struct.unpack("<I", rec[2:6])[0], struct.unpack("<I", rec[10:14])[0], rec[25])
        at += n
    return out


class Exe(unittest.TestCase):
    def test_header(self):
        self.assertEqual(EXE[:8], b"PS-X EXE")
        pc, _, at, size = struct.unpack("<4I", EXE[0x10:0x20])
        self.assertEqual((pc, at, size), (layout.LOAD, layout.LOAD, 2048))
        self.assertEqual(len(EXE), 2048 + 2048)

    def test_no_maker_text(self):
        self.assertEqual(EXE[0x4c:0x800], bytes(0x800 - 0x4c))


class Disc(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.images = {r: mkdisc.image(EXE, r) for r in mkdisc.REGIONS}

    def test_licence_sectors_are_blank(self):
        for image in self.images.values():
            for lba in range(16):
                self.assertEqual(user(image, lba), bytes(2048))

    def test_volume_and_files(self):
        for region, image in self.images.items():
            pvd = user(image, 16)
            self.assertEqual(pvd[:6], b"\x01CD001")
            root = directory(image, struct.unpack("<I", pvd[158:162])[0])
            boot = mkdisc.BOOT_NAMES[region]
            self.assertEqual(sorted(root), sorted(["DATA.BIN;1", "DIR1", "SUB.EXE;1", "SYSTEM.CNF;1", boot + ";1", "TINY.TXT;1"]))
            lba, size, _ = root["DATA.BIN;1"]
            got = b"".join(user(image, lba + i) for i in range((size + 2047) // 2048))[:size]
            self.assertEqual(got, mkdisc.data_file())
            nested = directory(image, root["DIR1"][0])
            self.assertEqual(sorted(nested), ["NESTED.TXT;1"])
            cnf = user(image, root["SYSTEM.CNF;1"][0])[:root["SYSTEM.CNF;1"][1]].decode()
            self.assertIn("BOOT = cdrom:\\%s;1\r\n" % boot, cnf)
            self.assertIn("STACK = %08X\r\n" % layout.STACK, cnf)

    def test_regions_differ_only_by_name(self):
        self.assertEqual(len({mkdisc.BOOT_NAMES[r] for r in ("na", "eu", "jp")}), 3)
        self.assertEqual([mkdisc.BOOT_NAMES[r][:4] for r in ("na", "eu", "jp")], ["SLUS", "SLES", "SLPS"])

    def test_sector_header_and_error_codes(self):
        image = self.images["na"]
        for lba in (0, 16, 30):
            s = image[lba * 2352:(lba + 1) * 2352]
            self.assertEqual(s[:12], b"\0" + b"\xff" * 10 + b"\0")
            total = lba + 150
            self.assertEqual(s[12:16], bytes([mkdisc.bcd(total // 4500), mkdisc.bcd(total // 75 % 60), mkdisc.bcd(total % 75), 2]))
            self.assertEqual(s[16:24], bytes([0, 0, 8, 0]) * 2)
            self.assertEqual(struct.unpack("<I", s[2072:2076])[0], mkdisc.edc(s[16:2072]))
            self.assertTrue(mkdisc_syndromes_clear(s))


def gf_mul(a, b):
    out = 0
    while b:
        if b & 1:
            out ^= a
        a = (a << 1) ^ (0x11d if a & 0x80 else 0)
        b >>= 1
    return out & 0xff


def mkdisc_syndromes_clear(sector):
    """Every P and Q Reed-Solomon codeword (ECMA-130 annex A), with the header taken as zero, has both syndromes zero."""
    s = bytearray(sector)
    s[12:16] = bytes(4)
    for count, length, mult, inc, parity in ((86, 24, 2, 86, 0x81c), (52, 43, 86, 88, 0x8c8)):
        for major in range(count):
            at = (major >> 1) * mult + (major & 1)
            word = []
            for _ in range(length):
                word.append(s[12 + at])
                at = (at + inc) % (count * length)
            word += [s[parity + major], s[parity + count + major]]
            a = b = 0
            for c in word:
                a ^= c
                b = gf_mul(b, 2) ^ c
            if a or b:
                return False
    return True


class BadDisc(unittest.TestCase):
    def test_the_good_disc_comes_first_and_an_unreadable_one_with_no_filesystem_follows_it(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            playlist = mkdisc.write_good_then_bad(d, EXE, "na")
            with open(playlist) as f:
                self.assertEqual(f.read().split(), ["na.cue", "bad.cue"])
            with open(os.path.join(d, "bad.bin"), "rb") as f:
                bad = f.read()
        self.assertEqual(len(bad) % 2352, 0)
        self.assertEqual(user(bad, 16), bytes(2048))


class Sub(unittest.TestCase):
    def test_header_names_the_load_address_the_memfill_and_the_stack(self):
        exe = mkdisc.sub_exe()
        pc, gp, at, size = struct.unpack("<4I", exe[0x10:0x20])
        self.assertEqual((pc, gp, at, size), (layout.SUB_AT, layout.SUB_GP, layout.SUB_AT, 2048))
        self.assertEqual(struct.unpack("<4I", exe[0x28:0x38]), (layout.SUB_FILL, layout.SUB_FILL_SIZE, layout.SUB_STACK, layout.SUB_STACK_SIZE))


class Mips(unittest.TestCase):
    def test_encodings(self):
        self.assertEqual(mips.lui("t0", 0x8008), 0x3c088008)
        self.assertEqual(mips.sw("sp", 4, "k0"), 0xaf5d0004)
        self.assertEqual(mips.lw("ra", 32, "sp"), 0x8fbf0020)
        self.assertEqual(mips.jr("ra"), 0x03e00008)
        self.assertEqual(mips.jalr("t2"), 0x0140f809)
        self.assertEqual(mips.mfc0("t0", 12), 0x40086000)
        self.assertEqual(mips.addiu("sp", "sp", -40), 0x27bdffd8)
        self.assertEqual(mips.li("t0", 0x1f801070), [0x3c081f80, 0x35081070])
        # the words the assembler gives for the same instructions
        self.assertEqual([mips.sll("t0", "t1", 3), mips.srl("t0", "t1", 25)], [0x000940c0, 0x00094642])
        self.assertEqual([mips.and_("t0", "t1", "t2"), mips.or_("t0", "t1", "t2")], [0x012a4024, 0x012a4025])
        self.assertEqual([mips.mfhi("t0"), mips.mthi("t0"), mips.mflo("t0"), mips.mtlo("t0")], [0x00004010, 0x01000011, 0x00004012, 0x01000013])
        self.assertEqual(mips.lhu("t0", 0x1120, "t1"), 0x95281120)
        self.assertEqual([mips.beq("t0", "t1", 2), mips.bne("t0", "t1", 2), mips.bgtz("t0", 2)], [0x11090002, 0x15090002, 0x1d000002])
        self.assertEqual([mips.mtc2("t0", 9), mips.mfc2("t0", 20), mips.GPF], [0x48884800, 0x4808a000, 0x4a08003d])


class Cue(unittest.TestCase):
    def test_write(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            cue = mkdisc.write(d, EXE, "eu")
            with open(cue) as f:
                self.assertIn("MODE2/2352", f.read())
            self.assertEqual(os.path.getsize(os.path.join(d, "eu.bin")) % 2352, 0)


if __name__ == "__main__":
    unittest.main()
