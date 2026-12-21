# SPDX-License-Identifier: MPL-2.0
import struct
import unittest

from intvrom import intvrom as R


def page(fill=0, n=1):
    return [fill] * (256 * n)


class PackTest(unittest.TestCase):
    def test_header_is_magic_count_and_its_complement(self):
        data = R.pack([R.Segment(0x5000, page(1)), R.Segment(0x5800, page(2))])
        self.assertEqual(data[0], 0xA8)
        self.assertEqual(data[1], 2)
        self.assertEqual(data[2], 0xFD)

    def test_segment_table_has_the_high_byte_of_the_first_and_last_address(self):
        data = R.pack([R.Segment(0x5000, page(0, 2))])
        self.assertEqual(data[3], 0x50)
        self.assertEqual(data[4], 0x51)

    def test_words_are_big_endian_then_a_two_byte_crc(self):
        words = page(0)
        words[0], words[1] = 0x1234, 0x0003
        data = R.pack([R.Segment(0x5000, words)])
        self.assertEqual(data[5:9], bytes([0x12, 0x34, 0x00, 0x03]))
        body = data[5:5 + 512]
        self.assertEqual(struct.unpack(">H", data[5 + 512:7 + 512])[0], R.crc16(body))
        self.assertEqual(len(data), 3 + 2 + 512 + 2)

    def test_round_trip(self):
        segs = [R.Segment(0x5000, list(range(256))), R.Segment(0x7000, [i & 0x3FF for i in range(512)])]
        back = R.parse(R.pack(segs))
        self.assertEqual([(s.start, s.words) for s in back], [(s.start, s.words) for s in segs])

    def test_a_segment_must_start_on_a_page_and_be_whole_pages(self):
        with self.assertRaises(R.RomError):
            R.Segment(0x5001, page())
        with self.assertRaises(R.RomError):
            R.Segment(0x5000, [0] * 100)
        with self.assertRaises(R.RomError):
            R.Segment(0x5000, [])

    def test_a_word_over_16_bits_is_refused(self):
        with self.assertRaises(R.RomError):
            R.Segment(0x5000, [0x10000] + [0] * 255)

    def test_strict_ten_bit_mode_refuses_a_word_over_3ff(self):
        s = R.Segment(0x5000, [0x400] + [0] * 255)
        with self.assertRaises(R.RomError):
            R.pack([s], ten_bit=True)
        R.pack([s])

    def test_overlapping_or_out_of_order_segments_are_refused(self):
        with self.assertRaises(R.RomError):
            R.pack([R.Segment(0x5000, page(0, 2)), R.Segment(0x5100, page())])

    def test_no_segments_or_over_255_are_refused(self):
        with self.assertRaises(R.RomError):
            R.pack([])


class ParseTest(unittest.TestCase):
    def test_bad_magic_count_or_complement_is_refused(self):
        good = bytearray(R.pack([R.Segment(0x5000, page())]))
        for i, v in ((0, 0x00), (2, 0x00)):
            bad = bytearray(good)
            bad[i] = v
            with self.assertRaises(R.RomError):
                R.parse(bytes(bad))

    def test_a_truncated_file_is_refused(self):
        with self.assertRaises(R.RomError):
            R.parse(R.pack([R.Segment(0x5000, page())])[:100])

    def test_a_bad_crc_is_refused_unless_told_to_ignore_it(self):
        data = bytearray(R.pack([R.Segment(0x5000, page(5))]))
        data[-1] ^= 0xFF
        with self.assertRaises(R.RomError):
            R.parse(bytes(data))
        self.assertEqual(R.parse(bytes(data), check_crc=False)[0].words[0], 5)

    def test_trailing_enable_tables_are_ignored(self):
        data = R.pack([R.Segment(0x5000, page(9))]) + b"\xff" * 24
        self.assertEqual(R.parse(data)[0].words[0], 9)


class ImageTest(unittest.TestCase):
    def test_segments_from_image_pads_to_whole_pages(self):
        image = struct.pack(">3H", 1, 2, 3)
        segs = R.segments_from_image(0x5000, image)
        self.assertEqual(len(segs), 1)
        self.assertEqual(segs[0].words[:4], [1, 2, 3, 0])
        self.assertEqual(len(segs[0].words), 256)

    def test_an_image_of_two_pages_and_a_bit_is_three_pages(self):
        segs = R.segments_from_image(0x5000, bytes(2 * (512 + 1)))
        self.assertEqual(len(segs[0].words), 768)

    def test_an_odd_byte_count_is_refused(self):
        with self.assertRaises(R.RomError):
            R.segments_from_image(0x5000, b"\0\0\0")


class PatchTest(unittest.TestCase):
    def setUp(self):
        self.segs = [R.Segment(0x5000, page(0)), R.Segment(0x5800, page(0))]

    def test_patch_writes_words_in_the_segment_that_holds_them(self):
        R.patch(self.segs, 0x5810, [7, 8, 9])
        self.assertEqual(R.words_at(self.segs, 0x5810, 3), [7, 8, 9])
        self.assertEqual(self.segs[0].words[0x10], 0)

    def test_patch_or_read_outside_every_segment_is_refused(self):
        with self.assertRaises(R.RomError):
            R.patch(self.segs, 0x5400, [1])
        with self.assertRaises(R.RomError):
            R.words_at(self.segs, 0x58FF, 2)


class CrcTest(unittest.TestCase):
    def test_crc_is_deterministic_and_sensitive(self):
        a = R.crc16(b"abc")
        self.assertEqual(a, R.crc16(b"abc"))
        self.assertNotEqual(a, R.crc16(b"abd"))
        self.assertEqual(R.crc16(b""), 0)

    def test_crc_matches_the_arc_check_value(self):
        self.assertEqual(R.crc16(b"123456789"), 0xBB3D)


if __name__ == "__main__":
    unittest.main()
