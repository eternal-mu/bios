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


class SaveDiskTest(unittest.TestCase):
    """The save disk of `tools/emuboot/fdssave.py`: the program writes one file and appends one, then reads both back on the next boot."""
    PARTS = {"probe": b"\xea" * 40, "vecs": bytes(range(10)), "nmien": b"\x80"}

    def setUp(self):
        side = d.sides_of(mkdisks.save_disk(self.PARTS))[0]
        self.boot_code = side[0x19]
        self.files = d.parse_side(side)

    def test_it_is_not_a_comparison_disk(self):
        self.assertNotIn("save", mkdisks.records.registry())

    def test_the_contents_are_a_boot_file_the_program_writes_from(self):
        data = [f for f in self.files if f["name"] == "SOURCE"]
        self.assertEqual((data[0]["addr"], data[0]["data"]), (mkdisks.cases.DATA, mkdisks.save_source()))
        self.assertLessEqual(data[0]["id"], self.boot_code)

    def test_the_two_new_files_are_not_on_the_disk_yet_and_no_boot_would_load_them(self):
        ids = [f["id"] for f in self.files]
        for new in mkdisks.SAVE_FILES:
            self.assertNotIn(new.id, ids)
            self.assertGreater(new.id, self.boot_code)
        self.assertEqual(len(self.files), mkdisks.SAVE_FILE_COUNT)

    def test_the_new_files_load_into_internal_ram_apart_from_the_result_block(self):
        a, b = mkdisks.SAVE_FILES
        block = mkdisks.records.BLOCK
        self.assertGreaterEqual(a.addr, block + 0x100)
        self.assertLessEqual(a.addr + len(a.data), b.addr)
        self.assertLessEqual(b.addr + len(b.data), 0x0800)

    def test_the_contents_cross_a_page_and_hold_the_values_a_drive_could_confuse(self):
        a, b = mkdisks.SAVE_FILES
        self.assertGreater(len(a.data), 256)
        for f in (a, b):
            self.assertLessEqual({0x00, 0x80, 0xFF}, set(f.data))
        self.assertNotEqual(a.data[:len(b.data)], b.data)
        self.assertEqual(mkdisks.save_source(), a.data + b.data)


class StackDiskTest(unittest.TestCase):
    """The stack-page disk of `tools/emuboot/fdsstack.py`."""
    PARTS = {"probe": b"\xea" * 40, "vecs": bytes(range(10)), "nmien": b"\x80"}

    def test_two_sides_hold_the_boot_files_and_two_files_the_boot_does_not_load(self):
        sides = d.sides_of(mkdisks.stack_disk(self.PARTS))
        self.assertEqual([s[0x15] for s in sides], [0, 1])
        for side in sides:
            files = d.parse_side(side)
            self.assertEqual(len(files), mkdisks.STACK_COUNT)
            self.assertEqual([(f["id"], f["addr"], f["data"]) for f in files[-2:]], [(f.id, f.addr, f.data) for f in mkdisks.STACK_FILES])
            for f in mkdisks.STACK_FILES:
                self.assertGreater(f.id, side[0x19])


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
        self.assertEqual(set(lines), set(mkdisks.records.registry()) | {"save", "stack"})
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
