# SPDX-License-Identifier: MPL-2.0
"""SYSTEM.CNF: the keys, their hexadecimal numbers, the text after the boot file and the defaults."""
import ctypes as c
import unittest

import hostc


class Config(c.Structure):
    _fields_ = [("boot", c.c_char * 128), ("args", c.c_char * 129), ("tcb", c.c_uint32), ("event", c.c_uint32), ("stack", c.c_uint32)]


@unittest.skipUnless(hostc.CC, "no host C compiler")
class Parse(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = hostc.load("src/boot/cnf.c")

    def parse(self, text):
        out = Config()
        c.memset(c.byref(out), 0x5a, c.sizeof(out))
        self.lib.cnf_parse(text, len(text), c.byref(out))
        return out.boot, out.args, out.tcb, out.event, out.stack

    def test_defaults_without_a_file(self):
        self.assertEqual(self.parse(b""), (b"cdrom:PSX.EXE;1", b"", 4, 0x10, 0x801fff00))

    def test_every_key_with_hexadecimal_numbers(self):
        text = b"BOOT = cdrom:\\GAME\\MAIN.EXE;1\r\nTCB = A\r\nEVENT = 10\r\nSTACK = 801FFF00\r\n"
        self.assertEqual(self.parse(text), (b"cdrom:\\GAME\\MAIN.EXE;1", b"", 10, 0x10, 0x801fff00))

    def test_text_after_the_file_name_is_the_argument_line(self):
        self.assertEqual(self.parse(b"BOOT=cdrom:\\A.EXE;1 one two\nTCB=2\n")[:3], (b"cdrom:\\A.EXE;1", b"one two", 2))

    def test_missing_keys_keep_their_defaults_and_unknown_ones_are_skipped(self):
        self.assertEqual(self.parse(b"VIDEO = 1\nSTACK\t=\t801FFFF0\n"), (b"cdrom:PSX.EXE;1", b"", 4, 0x10, 0x801ffff0))

    def test_the_end_of_the_buffer_and_of_the_text_both_stop_it(self):
        self.assertEqual(self.parse(b"TCB = 3\0BOOT = cdrom:\\X;1")[:3], (b"cdrom:PSX.EXE;1", b"", 3))

    def test_long_values_are_cut_not_overrun(self):
        boot = self.parse(b"BOOT = " + b"x" * 300 + b" " + b"y" * 300)
        self.assertEqual((len(boot[0]), len(boot[1]), boot[2]), (127, 128, 4))

    def test_the_first_of_a_number_given_twice_counts(self):
        text = b"TCB = 3\r\nTCB = 7\r\nEVENT = C\r\nEVENT = 20\r\nSTACK = 801FFE00\r\nSTACK = 801FF000\r\n"
        self.assertEqual(self.parse(text)[2:], (3, 0xc, 0x801ffe00))

    def test_one_byte_after_the_file_name_is_dropped_and_the_rest_kept_to_the_line_feed(self):
        for line, args in ((b"name abc\r\n", b"abc\r"), (b"name\tabc\n", b"abc"), (b"name   x\r\n", b"  x\r"),
                           (b"name\r\n", b""), (b"name\n", b""), (b"name", b""), (b"name a b\r\nTCB = 2\r\n", b"a b\r")):
            self.assertEqual(self.parse(b"BOOT = " + line)[:2], (b"name", args), line)

    def test_a_zero_x_number_is_zero(self):
        self.assertEqual(self.parse(b"TCB = 0x5\r\nSTACK = 0x801FFF00\r\n")[2:], (0, 0x10, 0))

    def test_lines_ending_cr_alone_start_nothing(self):
        for text in (b"BOOT = cdrom:\\A;1\rTCB = 4\r", b"BOOT = cdrom:\\A;1 abc\rTCB = 4\r", b"BOOT = cdrom:\\A;1\r"):
            self.assertEqual(self.parse(text)[0], b"", text)

    def test_lines_ending_lf_alone_are_read(self):
        self.assertEqual(self.parse(b"BOOT = a\nTCB = 2\nEVENT = 3\nSTACK = 80100000\n"), (b"a", b"", 2, 3, 0x80100000))

    def test_a_key_with_a_space_or_a_tab_in_front_is_not_seen(self):
        text = b" BOOT = a\n\tTCB = 2\n  EVENT = 3\n\t STACK = 80100000\n"
        self.assertEqual(self.parse(text), (b"cdrom:PSX.EXE;1", b"", 4, 0x10, 0x801fff00))
        self.assertEqual(self.parse(b" TCB = 9\nTCB = 3\n")[2], 3)

    def test_keys_are_capitals(self):
        self.assertEqual(self.parse(b"boot = a\ntcb = 2\nevent = 3\nstack = 80100000\n"), (b"cdrom:PSX.EXE;1", b"", 4, 0x10, 0x801fff00))


if __name__ == "__main__":
    unittest.main()
