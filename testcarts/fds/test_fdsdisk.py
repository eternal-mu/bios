# SPDX-License-Identifier: MPL-2.0
import unittest

import fdsdisk as d


class InfoBlockTest(unittest.TestCase):
    def test_fields_sit_at_the_documented_offsets(self):
        b = d.info_block(2, game=b"ABC", side=1, disk_number=3, version=5)
        self.assertEqual(len(b), 0x38)
        self.assertEqual((b[0], b[1:15], b[0x10:0x13], b[0x14], b[0x15], b[0x16], b[0x19]), (1, d.DISK_STRING, b"ABC", 5, 1, 3, 2))
        self.assertEqual(b[0x1A:0x1F], b"\xff" * 5)

    def test_bad_inputs_are_rejected(self):
        for kw in ({"game": b"AB"}, {"string": b"short"}, {"side": 256}):
            with self.assertRaises(d.DiskError):
                d.info_block(0, **kw)


class SideTest(unittest.TestCase):
    FILES = [d.File(0, "PROBE", 0x6000, b"\xea" * 5), d.File(1, "VECTORS", 0xDFF6, bytes(range(10))), d.File(2, "NMIEN", 0x2000, b"\x80", d.PRG),
             d.File(3, "STALL", 0x6400, b"\x00" * 100)]

    def test_a_side_is_exactly_65500_bytes_and_round_trips(self):
        s = d.side(self.FILES, 2)
        self.assertEqual(len(s), d.SIDE_BYTES)
        got = d.parse_side(s)
        self.assertEqual([(f["id"], f["name"], f["addr"], f["size"], f["number"]) for f in got],
                         [(0, "PROBE", 0x6000, 5, 0), (1, "VECTORS", 0xDFF6, 10, 1), (2, "NMIEN", 0x2000, 1, 2), (3, "STALL", 0x6400, 100, 3)])
        self.assertEqual(got[1]["data"], bytes(range(10)))

    def test_the_block_order_is_1_2_then_3_4_per_file(self):
        s = d.side(self.FILES[:1], 0)
        self.assertEqual(s[0x38], 0x02)
        self.assertEqual(s[0x3A], 0x03)
        self.assertEqual(s[0x3A + 0x10], 0x04)   # the data block follows the 16-byte header block

    def test_the_file_amount_can_claim_more_files_than_exist(self):
        s = d.side(self.FILES, 2, count=9)
        self.assertEqual(s[0x39], 9)
        self.assertEqual(len(d.parse_side(s[:0x39] + bytes([4]) + s[0x3A:])), 4)

    def test_a_side_over_the_limit_is_rejected(self):
        with self.assertRaises(d.DiskError):
            d.side([d.File(0, "BIG", 0x6000, bytes(65500))], 0)

    def test_ids_names_and_types_are_checked(self):
        for f in (d.File(0xFF, "A", 0, b""), d.File(0, "NINECHARS", 0, b""), d.File(0, "A", 0x10000, b""), d.File(0, "A", 0, b"", 7)):
            with self.assertRaises(d.DiskError):
                d.side([f], 0)

    def test_an_explicit_file_number_is_kept(self):
        s = d.side([d.File(0, "A", 0x6000, b"x", number=7)], 0)
        self.assertEqual(d.parse_side(s)[0]["number"], 7)


class ImageTest(unittest.TestCase):
    def test_header_and_side_count(self):
        s = d.side([], 0)
        img = d.image([s, s])
        self.assertEqual(img[:5], b"FDS\x1a\x02")
        self.assertEqual(len(img), 16 + 2 * d.SIDE_BYTES)
        self.assertEqual(len(d.image([s], header=False)), d.SIDE_BYTES)

    def test_an_image_needs_whole_sides(self):
        for bad in ([], [b"short"]):
            with self.assertRaises(d.DiskError):
                d.image(bad)


class FaultsAndPatchTest(unittest.TestCase):
    FILES = [d.File(0, "A", 0x6000, b"abcd"), d.File(1, "B", 0x6100, b"efgh")]

    def test_a_missing_data_block_drops_the_data(self):
        f = [d.File(0, "A", 0x6000, b"abcd", fault="nodata")]
        self.assertEqual(len(d.file_blocks(f[0], 0)), 0x11 - 1)
        with self.assertRaises(d.DiskError):
            d.parse_side(d.side(f, 0))

    def test_swapped_blocks_put_the_data_first(self):
        b = d.file_blocks(d.File(0, "A", 0x6000, b"abcd", fault="swap"), 0)
        self.assertEqual((b[0], b[5]), (0x04, 0x03))

    def test_unknown_fault_is_rejected(self):
        with self.assertRaises(d.DiskError):
            d.file_blocks(d.File(0, "A", 0x6000, b"abcd", fault="x"), 0)

    def test_truncation_zeroes_from_the_offset(self):
        s = d.side(self.FILES, 0, trunc_at=d.file_offset(d.side(self.FILES, 0), "B"))
        self.assertEqual(len(s), d.SIDE_BYTES)
        self.assertEqual(d.parse_side(d.side(self.FILES, 0))[1]["data"], b"efgh")
        self.assertNotEqual(s, d.side(self.FILES, 0))
        self.assertEqual(s[d.file_offset(d.side(self.FILES, 0), "B"):][:4], bytes(4))

    def test_file_type_three_is_allowed(self):
        self.assertEqual(d.parse_side(d.side([d.File(0, "N", 0x2080, b"x", 3)], 0))[0]["type"], 3)

    def test_sides_of_with_and_without_header(self):
        s = d.side(self.FILES, 0)
        self.assertEqual(d.sides_of(d.image([s, s])), [s, s])
        self.assertEqual(d.sides_of(s), [s])
        with self.assertRaises(d.DiskError):
            d.sides_of(s[:100])

    def test_patch_file_replaces_the_data_in_place(self):
        img = d.image([d.side(self.FILES, 0)])
        out = d.patch_file(img, "B", b"WXYZ")
        self.assertEqual(d.parse_side(d.sides_of(out)[0])[1]["data"], b"WXYZ")
        self.assertEqual(d.parse_side(d.sides_of(out)[0])[0]["data"], b"abcd")
        self.assertEqual(len(out), len(img))
        with self.assertRaises(d.DiskError):
            d.patch_file(img, "B", b"short")
        with self.assertRaises(d.DiskError):
            d.patch_file(img, "NOPE", b"WXYZ")

    def test_patch_file_on_the_second_side_and_a_headerless_image(self):
        s0, s1 = d.side(self.FILES, 0), d.side(self.FILES, 0)
        out = d.patch_file(d.image([s0, s1], header=False), "A", b"1234", side_index=1)
        self.assertEqual(d.parse_side(d.sides_of(out)[0])[0]["data"], b"abcd")
        self.assertEqual(d.parse_side(d.sides_of(out)[1])[0]["data"], b"1234")


if __name__ == "__main__":
    unittest.main()
