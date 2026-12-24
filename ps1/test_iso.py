# SPDX-License-Identifier: MPL-2.0
"""The ISO 9660 lookup, against the disc the test disc builder makes."""
import ctypes as c
import os
import struct
import sys
import unittest

import hostc

sys.path.insert(0, os.path.join(hostc.HERE, "..", "testcarts", "ps1"))
import ps1mkdisc  # noqa: E402


class Entry(c.Structure):
    _fields_ = [("lba", c.c_uint32), ("size", c.c_uint32), ("directory", c.c_uint32), ("name", c.c_char * 32)]


FETCH = c.CFUNCTYPE(c.c_void_p, c.c_uint32)


@unittest.skipUnless(hostc.CC, "no host C compiler")
class Lookup(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = hostc.load("src/cd/iso.c")
        image = ps1mkdisc.image(ps1mkdisc.ps_exe(bytes(16)), "na")
        buffer = c.create_string_buffer(2048)

        def read(lba):
            at = lba * ps1mkdisc.SECTOR + 24
            if at + 2048 > len(image):
                return None
            c.memmove(buffer, image[at:at + 2048], 2048)
            return c.addressof(buffer)

        cls.read = FETCH(read)
        cls.image = image

    def root(self):
        root = Entry()
        self.assertEqual(self.lib.iso_root(self.read, c.byref(root)), 1)
        return root

    def find(self, path, start=None):
        out = Entry()
        got = self.lib.iso_find(self.read, c.byref(start or self.root()), path, c.byref(out))
        return out if got else None

    def test_the_root_is_a_directory(self):
        root = self.root()
        self.assertEqual((root.directory, root.size), (1, 2048))

    def test_a_file_with_and_without_its_version_in_either_case(self):
        for path in (b"\\TINY.TXT;1", b"TINY.TXT;1", b"\\TINY.TXT", b"tiny.txt;1"):
            found = self.find(path)
            self.assertIsNotNone(found, path)
            at = found.lba * ps1mkdisc.SECTOR + 24
            self.assertEqual((found.size, self.image[at:at + 4]), (4, ps1mkdisc.TINY))

    def test_a_file_one_directory_down_and_from_there(self):
        nested = self.find(b"\\DIR1\\NESTED.TXT;1")
        self.assertEqual(nested.size, len(ps1mkdisc.NESTED))
        directory = self.find(b"\\DIR1")
        self.assertEqual((directory.directory, self.find(b"NESTED.TXT", directory).lba), (1, nested.lba))

    def test_what_is_not_there(self):
        for path in (b"\\NOTHERE.BIN;1", b"\\TINY.TXT;2", b"\\NODIR\\TINY.TXT;1", b"\\TINY.TXT\\X"):
            self.assertIsNone(self.find(path), path)

    def test_a_question_mark_in_a_name_is_any_one_character_or_the_names_end(self):
        for path in (b"\\TIN?.TXT;1", b"\\T?NY.TXT", b"\\TINY.TXT??", b"\\DIR?\\NESTED.TXT;1"):
            self.assertIsNotNone(self.find(path), path)
        for path in (b"\\TINY?.TXT;1", b"\\TIN??.TXT;1", b"\\?.TXT"):
            self.assertIsNone(self.find(path), path)

    def test_the_listing_leaves_out_the_directory_itself_only(self):
        root, cursor, entry, names = self.root(), c.c_uint32(0), Entry(), []
        while self.lib.iso_next(self.read, c.byref(root), c.byref(cursor), c.byref(entry)):
            names.append(entry.name)
        self.assertEqual(len(names), len(set(names)))
        self.assertIn(b"DIR1", names)
        self.assertIn(b"DATA.BIN;1", names)
        self.assertEqual((names[0], b"" in names), (b"\1", False))     # the parent's record, a name of the single byte 01h

    def test_wildcards(self):
        match = lambda p, n: self.lib.iso_match(p, n)
        self.assertEqual([match(p, b"DATA.BIN;1") for p in (b"*", b"DATA*", b"D?TA.BIN;1", b"DATA.BIN", b"data.bin;1", b"DATA", b"DATA.BIN;2", b"X*")],
                         [1, 1, 1, 0, 1, 0, 0, 0])
        self.assertEqual((match(b"??", b"\1"), match(b"?", b"AB")), (1, 0))      # '?' also matches the end of a name


if __name__ == "__main__":
    unittest.main()
