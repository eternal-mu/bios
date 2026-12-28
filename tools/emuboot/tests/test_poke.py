# SPDX-License-Identifier: MPL-2.0
import ctypes as C
import unittest

from emuboot import libretro


class _Lib:
    def __init__(self, size):
        self.buf = C.create_string_buffer(size)

    def retro_get_memory_data(self, kind):
        return C.addressof(self.buf)

    def retro_get_memory_size(self, kind):
        return len(self.buf)


class Poke(unittest.TestCase):
    def setUp(self):
        self.core = libretro.Core.__new__(libretro.Core)
        self.core.lib = _Lib(8)

    def test_writes_inside_the_area(self):
        self.core.poke(2, 6, b"ab")
        self.assertEqual(self.core.lib.buf.raw, b"\0" * 6 + b"ab")

    def test_refuses_a_write_outside_it_and_changes_nothing(self):
        for offset, data in ((7, b"ab"), (-1, b"a"), (8, b"a")):
            with self.assertRaises(libretro.EmuError):
                self.core.poke(2, offset, data)
        self.assertEqual(self.core.lib.buf.raw, b"\0" * 8)


if __name__ == "__main__":
    unittest.main()
