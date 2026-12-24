# SPDX-License-Identifier: MPL-2.0
"""The backup library (bup.h) built on the host over an array, with the power cut after every single byte it writes: what the directory lists
afterwards reads back whole, and files that were not being written are untouched."""
import ctypes as C
import os
import shutil
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SIZE = 0x8000
OK, NON, UNFORMAT, NOT_FOUND = 0, 1, 2, 5
OLD = {b"ALPHA": bytes(range(40)), b"BRAVO": bytes(range(200))}
NEW = bytes(reversed(range(180)))


class Library:
    def __init__(self, so):
        self.lib = C.CDLL(so)
        self.memory = (C.c_uint8 * SIZE).in_dll(self.lib, "mem")

    def load(self, image):
        C.memmove(self.memory, image, SIZE)
        self.cut_after(-1)

    def image(self):
        return bytes(self.memory)

    def cut_after(self, writes):
        """The power goes after this many more bytes are written; -1: never."""
        C.c_long.in_dll(self.lib, "budget").value = writes
        C.c_long.in_dll(self.lib, "writes").value = 0

    def writes(self):
        return C.c_long.in_dll(self.lib, "writes").value

    def format(self, device=0):
        return self.lib.host_format(device)

    def write(self, name, data):
        return self.lib.host_write(name, data, len(data))

    def delete(self, name):
        return self.lib.host_delete(name)

    def files(self):
        """{name: data or the code reading it gave}, or None for a memory that is not formatted."""
        names = C.create_string_buffer(12 * 32)
        n = self.lib.host_names(names, 32)
        if n < 0:
            return None
        out = {}
        for i in range(n):
            name = names.raw[12 * i:12 * i + 12].rstrip(b"\0")
            data = C.create_string_buffer(SIZE)
            size = C.c_uint32()
            code = self.lib.host_read(name, data, C.byref(size))
            out[name] = code if code else data.raw[:size.value]
        return out


@unittest.skipUnless(shutil.which("cc"), "needs a host C compiler")
class PowerCutTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        so = os.path.join(cls.tmp.name, "bup.so")
        subprocess.run(["cc", "-w", "-O1", "-shared", "-fPIC", "-I", HERE, os.path.join(HERE, "tests", "bup_host.c"), "-o", so], check=True)
        cls.bup = Library(so)
        cls.bup.load(bytes(SIZE))
        assert cls.bup.format() == OK
        for name, data in OLD.items():
            assert cls.bup.write(name, data) == OK
        cls.filled = cls.bup.image()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def every_cut(self, start, operation):
        """The files left after the power went at each byte of `operation`, run from the memory `start`."""
        self.bup.load(start)
        operation()
        total = self.bup.writes()
        self.assertGreater(total, 0)
        for cut in range(total + 1):
            self.bup.load(start)
            self.bup.cut_after(cut)
            operation()
            self.bup.cut_after(-1)
            yield cut, self.bup.files()

    def assertOnly(self, files, allowed, cut):
        """Every listed file is one of the whole contents allowed for its name."""
        for name, data in files.items():
            self.assertIn(data, allowed.get(name, ()), "cut after %d writes: %r is not whole" % (cut, name))

    def test_the_library_keeps_what_it_wrote(self):
        self.bup.load(self.filled)
        self.assertEqual(self.bup.files(), OLD)

    def test_a_cut_while_a_new_file_is_written(self):
        allowed = {name: (data,) for name, data in OLD.items()}
        allowed[b"CHARLIE"] = (NEW,)
        for cut, files in self.every_cut(self.filled, lambda: self.bup.write(b"CHARLIE", NEW)):
            self.assertTrue(set(OLD) <= set(files), cut)
            self.assertOnly(files, allowed, cut)
        self.assertEqual(files[b"CHARLIE"], NEW)

    def test_a_cut_while_a_file_is_replaced(self):
        allowed = {b"ALPHA": (OLD[b"ALPHA"],), b"BRAVO": (OLD[b"BRAVO"], NEW)}
        for cut, files in self.every_cut(self.filled, lambda: self.bup.write(b"BRAVO", NEW)):
            self.assertIn(b"ALPHA", files, cut)
            self.assertOnly(files, allowed, cut)
        self.assertEqual(files[b"BRAVO"], NEW)

    def test_a_cut_while_a_file_is_deleted(self):
        allowed = {name: (data,) for name, data in OLD.items()}
        for cut, files in self.every_cut(self.filled, lambda: self.bup.delete(b"BRAVO")):
            self.assertIn(b"ALPHA", files, cut)
            self.assertOnly(files, allowed, cut)
        self.assertNotIn(b"BRAVO", files)

    def test_a_cut_while_a_used_memory_is_formatted(self):
        allowed = {name: (data,) for name, data in OLD.items()}
        for cut, files in self.every_cut(self.filled, self.bup.format):
            self.assertOnly(files or {}, allowed, cut)
        self.assertEqual(files, {})

    def test_a_cut_while_a_memory_of_noise_is_formatted(self):
        noise = bytes([0x80, 0, 0, 0] + [0x41] * 60) * 512           # every block looks like the first of a file
        for cut, files in self.every_cut(noise, self.bup.format):
            self.assertIn(files, (None, {}), "cut after %d writes" % cut)

    def test_nothing_is_written_for_a_device_that_is_not_there(self):
        for operation in (lambda: self.bup.format(1), lambda: self.bup.format(2), lambda: self.bup.delete(b"NOTHING")):
            self.bup.load(self.filled)
            self.assertIn(operation(), (NON, NOT_FOUND))
            self.assertEqual((self.bup.writes(), self.bup.image()), (0, self.filled))


if __name__ == "__main__":
    unittest.main()
