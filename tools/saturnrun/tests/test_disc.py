# SPDX-License-Identifier: MPL-2.0
"""The test disc's writer and the committed image: the ISO round trips, the first-read checksum matches, the header says what layout.py says."""
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

from saturnrun.layout import CARTS, L

sys.path.insert(0, CARTS)
import build_disc  # noqa: E402
import iso9660  # noqa: E402

PREBUILT = os.path.join(CARTS, "prebuilt", "saturn-test.iso")


class IsoTests(unittest.TestCase):
    def test_round_trip(self):
        files = [("A.BIN", b"hello"), ("1ST_READ.BIN", bytes(range(256)) * 20)]
        img = iso9660.build(b"\1" * (16 * 2048), files)
        self.assertEqual(len(img) % 2048, 0)
        self.assertEqual(iso9660.read(img), dict(files))
        self.assertEqual(img[:2048], b"\1" * 2048)

    def test_the_system_area_must_be_sixteen_sectors(self):
        with self.assertRaises(ValueError):
            iso9660.build(b"\0" * 100, [])

    def test_a_missing_volume_descriptor_is_refused(self):
        with self.assertRaises(ValueError):
            iso9660.read(b"\0" * (20 * 2048))

    def test_build_is_deterministic(self):
        a = iso9660.build(b"\0" * 32768, [("X.BIN", b"1")])
        self.assertEqual(a, iso9660.build(b"\0" * 32768, [("X.BIN", b"1")]))

    def test_volume_descriptor_fields(self):
        img = iso9660.build(b"\0" * 32768, [("X.BIN", b"1" * 5000)])
        pvd = img[16 * 2048:17 * 2048]
        self.assertEqual(pvd[:8], b"\1CD001\1\0")
        total = struct.unpack("<I", pvd[80:84])[0]
        self.assertEqual(total * 2048, len(img))
        self.assertEqual(struct.unpack(">I", pvd[84:88])[0], total)
        self.assertEqual(img[17 * 2048:17 * 2048 + 6], b"\xffCD001")


class AudioDiscTests(unittest.TestCase):
    def test_each_track_is_its_own_file_and_data_comes_last(self):
        with tempfile.TemporaryDirectory() as d:
            data = os.path.join(d, "in.iso")
            with open(data, "wb") as f:
                f.write(bytes(4096))
            cue = build_disc.audio_disc(d, "m", (220, 441), 1, data=data)
            with open(cue) as f:
                lines = f.read().splitlines()
            self.assertEqual(lines, ['FILE "m-01.bin" BINARY', "  TRACK 01 AUDIO", "    INDEX 01 00:00:00",
                                     'FILE "m-02.bin" BINARY', "  TRACK 02 AUDIO", "    INDEX 01 00:00:00",
                                     'FILE "m-data.iso" BINARY', "  TRACK 03 MODE1/2048", "    PREGAP 00:02:00", "    INDEX 01 00:00:00"])
            self.assertEqual([os.path.getsize(os.path.join(d, "m-%02d.bin" % n)) for n in (1, 2)], [75 * 2352] * 2)


class PatchTests(unittest.TestCase):
    def test_length_and_sum_fields(self):
        body = bytearray(40)
        body[0:4] = b"\x01\x02\x03\x04"
        body[12:16] = struct.pack(">I", 7)
        out = build_disc.patch_first_read(bytes(body))
        self.assertEqual(struct.unpack(">I", out[4:8])[0], 40)
        words = struct.unpack(">10I", out)
        self.assertEqual(words[2], (sum(words) - words[2]) & 0xFFFFFFFF)

    def test_a_length_that_is_not_a_word_is_padded(self):
        self.assertEqual(len(build_disc.patch_first_read(b"\0" * 13)), 16)

    def test_oversized_initial_program_and_bad_licence_blob_are_refused(self):
        with self.assertRaises(ValueError):
            build_disc.system_area(b"\0" * (L.IP_SIZE + 1))
        with self.assertRaises(ValueError):
            build_disc.system_area(b"\0" * 100, b"\1" * 10)

    def test_licence_blob_lands_at_its_offset_and_nowhere_else(self):
        ip = bytes(range(256)) * 16
        blob = b"\xAA" * L.SECURITY_SIZE
        area = build_disc.system_area(ip, blob)
        self.assertEqual(area[L.SECURITY_OFFSET:L.SECURITY_OFFSET + L.SECURITY_SIZE], blob)
        self.assertEqual(area[:L.SECURITY_OFFSET], ip[:L.SECURITY_OFFSET])
        self.assertEqual(area[L.SECURITY_OFFSET + L.SECURITY_SIZE:len(ip)], ip[L.SECURITY_OFFSET + L.SECURITY_SIZE:])


@unittest.skipUnless(os.path.isfile(PREBUILT), "the committed test disc is missing")
class PrebuiltTests(unittest.TestCase):
    def setUp(self):
        with open(PREBUILT, "rb") as f:
            self.img = f.read()
        self.files = iso9660.read(self.img)

    def test_header_matches_layout(self):
        h = self.img[:0x100]
        self.assertEqual(h[:16], b"SEGA SEGASATURN ")
        ip_size, reserved, stack_m, stack_s, first, size = struct.unpack(">6I", h[0xE0:0xF8])
        self.assertEqual(reserved, 0)
        self.assertEqual(h[0x40:0x4A], b"JTUE      ")
        self.assertEqual((ip_size, stack_m, stack_s, first, size), (L.IP_SIZE, L.MASTER_STACK, L.SLAVE_STACK, L.FIRST_READ_ADDR, L.FIRST_READ_SIZE))

    def test_licence_area_is_empty_and_entries_are_branches(self):
        self.assertEqual(self.img[L.SECURITY_OFFSET:L.SECURITY_OFFSET + L.SECURITY_SIZE], b"\0" * L.SECURITY_SIZE)
        for off in L.AREA_ENTRY:
            self.assertEqual(self.img[off] >> 4, 0xA)          # bra

    def test_first_read_is_complete_and_its_sum_checks(self):
        fr = self.files["1ST_READ.BIN"]
        self.assertEqual(len(fr), L.FIRST_READ_SIZE)
        length = struct.unpack(">I", fr[4:8])[0]
        self.assertTrue(0 < length < 0x4000 and length % 4 == 0)
        words = struct.unpack(">%dI" % (length // 4), fr[:length])
        self.assertEqual(words[2], (sum(words) - words[2]) & 0xFFFFFFFF)
        self.assertEqual(fr[length:], b"\0" * (len(fr) - length))

    def test_no_console_maker_asset_in_the_image(self):
        self.assertNotIn(b"SEGA ENTERPRISES", self.img)

    def test_cue_names_the_iso(self):
        with open(os.path.join(os.path.dirname(PREBUILT), "saturn-test.cue")) as f:
            cue = f.read()
        self.assertIn('FILE "saturn-test.iso" BINARY', cue)
        self.assertIn("MODE1/2048", cue)

    def test_rebuilds_byte_for_byte_when_the_toolchain_is_there(self):
        tc = subprocess.run([os.path.join(CARTS, "..", "..", "build", "toolchains.sh"), "sh"], capture_output=True, text=True)
        if tc.returncode != 0 or not shutil.which(tc.stdout.strip() + "gcc-13") and not shutil.which(tc.stdout.strip() + "gcc"):
            self.skipTest("no SH cross toolchain")
        with tempfile.TemporaryDirectory() as out:
            r = subprocess.run([os.path.join(CARTS, "build.sh"), out], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr[-400:])
            for name in ("saturn-test.iso", "saturn-play.iso", "saturn-back.iso"):
                with self.subTest(name), open(os.path.join(out, name), "rb") as f, open(os.path.join(CARTS, "prebuilt", name), "rb") as g:
                    self.assertEqual(f.read(), g.read(), "testcarts/saturn/prebuilt is stale: run testcarts/saturn/build.sh")


class LayoutTests(unittest.TestCase):
    def test_header_and_constants_files_agree_with_the_module(self):
        with tempfile.TemporaryDirectory() as d:
            subprocess.run([sys.executable, os.path.join(CARTS, "layout.py"), d], check=True)
            with open(os.path.join(d, "layout.h")) as f:
                h = f.read()
            self.assertIn("#define RES 0x%08XU" % L.RES, h)
            self.assertIn("#define SNAP_COUNT %d" % len(L.SNAPSHOT), h)
            for fn in L.FUNCS:
                self.assertIn("FN_%s" % fn.upper(), h)
            with open(os.path.join(d, "layout.ld")) as f:
                ld = f.read()
            self.assertIn("FIRST_READ = 0x%X;" % L.FIRST_READ_ADDR, ld)
            with open(os.path.join(d, "layout.inc")) as f:
                inc = f.read()
            self.assertIn(".set MASTER_STACK, 0x%X" % L.MASTER_STACK, inc)

    def test_regions_do_not_overlap(self):
        self.assertGreater(L.O_ENT, L.O_Q)
        self.assertGreater(L.O_SNAP, L.O_VEC + 4 * L.VEC_WORDS - 1)
        self.assertGreater(L.O_Q, L.O_SNAP + 4 * len(L.SNAPSHOT) - 1)
        self.assertLessEqual(L.O_ENT + L.Q_MAX * L.ENT_SIZE, L.O_TABLE)
        self.assertLess(L.FIRST_READ_ADDR + L.FIRST_READ_SIZE, L.RES)
        self.assertLess(L.RES + L.O_TABLE + L.Q_MAX * L.TABLE_BYTES, L.SLAVE_STACK - 0x1000)     # the tables end below the stacks

    def test_the_return_disc_block_is_clear_of_the_rest(self):
        self.assertGreaterEqual(L.BACK, L.RES + L.O_TABLE + L.Q_MAX * L.TABLE_BYTES)
        self.assertLessEqual(L.BACK + L.BACK_STATE_AT + 4 * len(L.BACK_STATE), L.BACK + 0x1000)
        self.assertLessEqual(4 * len(L.BACK_WORDS), L.BACK_STATE_AT)
        self.assertEqual(len({x.name for x in L.BACK_STATE} | set(L.BACK_WORDS)), len(L.BACK_STATE) + len(L.BACK_WORDS))
        self.assertTrue(all(x.width in (1, 2, 4) and x.addr % x.width == 0 and x.group in ("machine", "video") for x in L.BACK_STATE))

    def test_snapshot_widths_and_names(self):
        self.assertEqual(len({s.name for s in L.SNAPSHOT}), len(L.SNAPSHOT))
        self.assertTrue(all(s.width in (1, 2, 4) and s.addr % s.width == 0 for s in L.SNAPSHOT))
        self.assertNotIn("scu_ims", L.SNAP_INDEX)       # write-only: it would always read zero

    def test_slots_are_word_aligned_work_ram(self):
        for a in L.SLOTS.values():
            self.assertTrue(0x06000000 <= a < 0x06001000 and a % 4 == 0)


if __name__ == "__main__":
    unittest.main()
