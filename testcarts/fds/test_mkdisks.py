# SPDX-License-Identifier: MPL-2.0
import os
import unittest

import fdsdisk as d
import mkdisks


class HandoffDiskTest(unittest.TestCase):
    PARTS = {"probe": b"\xea" * 40, "vecs": bytes(range(10)), "nmien": b"\x80"}

    def setUp(self):
        self.img = mkdisks.handoff(self.PARTS)
        self.files = d.parse_side(self.img[16:])

    def test_boot_files_are_the_three_below_the_stall_file(self):
        boot = self.img[16 + 0x19]
        self.assertEqual(boot, mkdisks.BOOT_CODE)
        self.assertEqual([f["id"] for f in self.files if f["id"] <= boot], [0, 1, 2])
        self.assertEqual([f["id"] for f in self.files if f["id"] > boot], [0x30])

    def test_the_enabling_file_lands_on_ppuctrl_after_the_vectors(self):
        by = {f["name"]: f for f in self.files}
        self.assertEqual((by["NMIEN"]["addr"], by["NMIEN"]["data"]), (0x2000, b"\x80"))
        self.assertLess(by["VECTORS"]["number"], by["NMIEN"]["number"])
        self.assertEqual(by["VECTORS"]["addr"], 0xDFF6)

    def test_the_disk_boots_any_bios(self):
        self.assertEqual((self.img[16 + 0x15], self.img[16 + 0x16]), (0, 0))   # side 0, disk 0
        self.assertEqual(self.img[:5], b"FDS\x1a\x01")


PARTS = {"probe": b"\xea" * 64, "vecs": bytes(range(10)), "nmien": b"\x80"}


class EveryDiskTest(unittest.TestCase):
    def test_every_registry_disk_builds_to_whole_sides(self):
        for name, spec in mkdisks.records.registry().items():
            img = mkdisks.build_disk(spec, PARTS)
            sides = d.sides_of(img)
            self.assertEqual(img[:4], b"FDS\x1a", name)
            self.assertEqual(img[4], len(sides), name)
            self.assertEqual(len(sides), 2 if name in ("boot-wrong-side", "boot-damaged-info") else 1, name)

    def test_boot_files_precede_the_stall_file_and_data_files_follow(self):
        for name in ("calls-load", "calls-info", "calls-write", "errors-ok", "helpers"):
            side = d.sides_of(mkdisks.build_disk(mkdisks.records.registry()[name], PARTS))[0]
            boot = side[0x19]
            files = d.parse_side(side)
            self.assertEqual([f["name"] for f in files if f["id"] <= boot][-2:], ["VECTORS", "NMIEN"], name)
            self.assertEqual([f["name"] for f in files if f["id"] == 0x30], ["STALL"], name)
            self.assertGreater(files.index([f for f in files if f["name"] == "STALL"][0]), boot, name)

    def test_the_tables_are_the_boot_files_of_their_disks(self):
        side = d.sides_of(mkdisks.build_disk(mkdisks.records.registry()["calls-load"], PARTS))[0]
        by = {f["name"]: f for f in d.parse_side(side)}
        self.assertEqual((by["CASES"]["addr"], by["CASES"]["data"]), (mkdisks.cases.DATA, mkdisks.cases.load_table().encode()))
        h = d.sides_of(mkdisks.build_disk(mkdisks.records.registry()["helpers"], PARTS))[0]
        by = {f["name"]: f for f in d.parse_side(h)}
        self.assertEqual(by["PARAMS"]["addr"], 0x7800)
        self.assertEqual(by["PARAMS"]["data"], mkdisks.cases.params())
        self.assertEqual(h[0x19], 4)                                                    # five boot files: IDs 0 to 4

    def test_error_disks_carry_their_fault(self):
        reg = mkdisks.records.registry()
        swapped = d.sides_of(mkdisks.build_disk(reg["errors-order-swapped"], PARTS))[0]
        with self.assertRaises(d.DiskError):
            d.parse_side(swapped)
        ok = d.parse_side(d.sides_of(mkdisks.build_disk(reg["errors-ok"], PARTS))[0])
        self.assertIn("FAULTY", [f["name"] for f in ok])
        high = d.sides_of(mkdisks.build_disk(reg["errors-count-too-high"], PARTS))[0]
        low = d.sides_of(mkdisks.build_disk(reg["errors-count-low"], PARTS))[0]
        self.assertGreater(high[0x39], len(ok))
        self.assertLess(low[0x39], len(ok))
        trunc = d.sides_of(mkdisks.build_disk(reg["errors-truncated"], PARTS))[0]
        self.assertEqual(trunc[-1], 0)
        self.assertNotEqual(trunc, d.sides_of(mkdisks.build_disk(reg["errors-ok"], PARTS))[0])

    def test_boot_error_disks_put_the_good_disk_on_the_second_side(self):
        reg = mkdisks.records.registry()
        good = d.sides_of(mkdisks.handoff(PARTS))[0]
        for name in ("boot-wrong-side", "boot-damaged-info"):
            sides = d.sides_of(mkdisks.build_disk(reg[name], PARTS))
            self.assertEqual(sides[1], good)
            self.assertNotEqual(sides[0], good)
        self.assertEqual(sides[0][1:15] == d.DISK_STRING, False)                            # damaged-info
        self.assertEqual(d.sides_of(mkdisks.build_disk(reg["boot-wrong-side"], PARTS))[0][0x15], 1)
        self.assertEqual(mkdisks.build_disk(reg["boot-no-disk"], PARTS), mkdisks.handoff(PARTS))

    def test_no_disk_carries_a_licence_message_or_a_vendor_string(self):
        for spec in mkdisks.records.registry().values():
            img = mkdisks.build_disk(spec, PARTS)
            self.assertNotIn(b"NINTENDO", img.replace(d.DISK_STRING, b""), spec.name)

    def test_gen_lists_every_disk_with_decimal_defines(self):
        import io
        import tempfile
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with tempfile.TemporaryDirectory() as t, redirect_stdout(buf):
            self.assertEqual(mkdisks.gen(t), 0)
            self.assertTrue(os.path.exists(os.path.join(t, "tags.inc")))
        lines = {l.split()[0]: l.split()[1:] for l in buf.getvalue().splitlines()}
        self.assertEqual(set(lines), set(mkdisks.records.registry()))
        self.assertEqual(lines["fill-a5"], ["probe", "FILL=165"])
        self.assertEqual(lines["reset-ac"], ["probe", "SOFT=1", "SOFT_FLAG=53", "SOFT_TYPE=172"])

    def test_read_parts_checks_sizes(self):
        import tempfile
        with tempfile.TemporaryDirectory() as t:
            for fn, data in (("code.bin", b"\xea" * 8), ("vecs.bin", bytes(10)), ("nmien.bin", b"\x80")):
                open(os.path.join(t, fn), "wb").write(data)
            self.assertEqual(mkdisks.read_parts(t)["probe"], b"\xea" * 8)
            open(os.path.join(t, "nmien.bin"), "wb").write(b"\x00")
            with self.assertRaises(ValueError):
                mkdisks.read_parts(t)


if __name__ == "__main__":
    unittest.main()
