# SPDX-License-Identifier: MPL-2.0
"""The host's own logic without an emulator: the work-RAM byte order, the BIOS staging and the forked child."""
import ctypes as C
import os
import tempfile
import unittest
from unittest import mock

from emuboot import forked
from saturnrun import host, yaba


class FakeLib:
    def __init__(self, ram):
        self.ram = ram

    def retro_get_memory_data(self, kind):
        return C.addressof(self.ram)

    def retro_get_memory_size(self, kind):
        return len(self.ram)


def machine():
    m = host.Machine.__new__(host.Machine)
    m.lib = FakeLib(C.create_string_buffer(2 * host.BANK))
    return m


def put_word_native(m, bank_off, hi, lo):
    """What the core stores for the SH-2 bytes (hi, lo) at an even address: the 16-bit word in host (little-endian) order."""
    m.lib.ram[bank_off] = bytes([lo])
    m.lib.ram[bank_off + 1] = bytes([hi])


class RamTests(unittest.TestCase):
    def test_reads_follow_the_cores_16_bit_word_order(self):
        m = machine()
        put_word_native(m, host.BANK + 0x10, 0x12, 0x34)
        put_word_native(m, host.BANK + 0x12, 0x56, 0x78)
        self.assertEqual(m.read(0x06000010, 4), bytes([0x12, 0x34, 0x56, 0x78]))
        self.assertEqual(m.u32(0x06000010), 0x12345678)

    def test_odd_addresses_and_lengths(self):
        m = machine()
        put_word_native(m, host.BANK + 0x20, 0xAA, 0xBB)
        put_word_native(m, host.BANK + 0x22, 0xCC, 0xDD)
        self.assertEqual(m.read(0x06000021, 3), bytes([0xBB, 0xCC, 0xDD]))
        self.assertEqual(m.read(0x06000020, 1), bytes([0xAA]))

    def test_write_then_read_back_leaves_neighbours_alone(self):
        m = machine()
        m.write(0x06000100, bytes(range(1, 9)))
        m.write(0x06000103, b"\xEE")
        self.assertEqual(m.read(0x06000100, 8), bytes([1, 2, 3, 0xEE, 5, 6, 7, 8]))
        m.put32(0x06000200, 0xCAFEBABE)
        self.assertEqual(m.u32(0x06000200), 0xCAFEBABE)
        self.assertEqual(m.read(0x060001FF, 1), b"\0")

    def test_banks_and_mirrors(self):
        m = machine()
        m.put32(0x00200040, 0x01020304)
        m.put32(0x06000040, 0x0A0B0C0D)
        self.assertEqual(m.u32(0x00200040), 0x01020304)
        self.assertEqual(m.u32(0x06000040), 0x0A0B0C0D)
        self.assertEqual(m.u32(0x06100040), 0x0A0B0C0D)     # the 1 MiB bank repeats through its 32 MiB window

    def test_outside_work_ram_and_past_a_bank_are_refused(self):
        m = machine()
        for bad in (0x00000000, 0x25FE0000, 0x08000000):
            with self.assertRaises(host.HostError):
                m.read(bad, 4)
        with self.assertRaises(host.HostError):
            m.read(0x060FFFFE, 4)
        with self.assertRaises(host.HostError):
            m.write(0x060FFFFE, b"1234")

    def test_a_core_without_ram_is_refused(self):
        m = machine()
        m.lib = FakeLib(C.create_string_buffer(16))
        with self.assertRaises(host.HostError):
            m.read(0x06000000, 4)


class GlPictureTests(unittest.TestCase):
    def test_the_picture_is_turned_upright_and_given_as_bgra(self):
        bottom = bytes((1, 2, 3, 0, 4, 5, 6, 0))            # OpenGL gives the bottom row first, red first
        top = bytes((7, 8, 9, 0, 10, 11, 12, 0))
        self.assertEqual(yaba.gl_to_bgra(bottom + top, 2, 2),
                         bytes((9, 8, 7, 255, 12, 11, 10, 255, 3, 2, 1, 255, 6, 5, 4, 255)))


class HomeTests(unittest.TestCase):
    def test_a_kept_home_holds_the_image_and_what_the_core_saved(self):
        seen = []

        def isolated(fn, tmp):
            seen.append(tmp)
            return 1

        with tempfile.TemporaryDirectory() as home, mock.patch.object(host, "isolated", isolated), \
                mock.patch.object(host.cores, "core_path", lambda core=None: "/x/mednafen_saturn_libretro.so"):
            with open(os.path.join(home, "kept.save"), "wb") as f:
                f.write(b"1")
            host.session(bytes(host.BIOS_SIZE), None, None, home=home)
            self.assertEqual(sorted(os.listdir(home)), ["kept.save", "mpr-17933.bin", "sega_101.bin"])
        self.assertNotEqual(seen[0], home)                  # the result file is not left among the saves


class FrontendSaveTests(unittest.TestCase):
    """Beetle hands the internal backup memory to the front end to keep; the second core offers none."""

    class Fake:
        def __init__(self, size, fill=0):
            self.ram = bytearray([fill]) * size

        def memory(self, kind):
            return bytes(self.ram)

        def poke(self, kind, offset, data):
            self.ram[offset:offset + len(data)] = data

    def test_what_one_session_left_is_there_for_the_next(self):
        with tempfile.TemporaryDirectory() as home:
            first, second = self.Fake(8, 0), self.Fake(8, 0xFF)
            host.restore_saves(first, home)                     # nothing kept yet: the core's own memory stays
            self.assertEqual(bytes(first.ram), bytes(8))
            first.ram[3] = 7
            host.keep_saves(first, home)
            host.restore_saves(second, home)
            self.assertEqual(second.ram, first.ram)

    def test_a_core_that_offers_no_memory_keeps_and_restores_nothing(self):
        with tempfile.TemporaryDirectory() as home:
            host.keep_saves(self.Fake(0), home)
            self.assertEqual(os.listdir(home), [])
            host.restore_saves(self.Fake(0), home)

    def test_a_kept_file_of_another_size_is_refused(self):
        with tempfile.TemporaryDirectory() as home:
            host.keep_saves(self.Fake(8), home)
            with self.assertRaises(host.HostError):
                host.restore_saves(self.Fake(16), home)


class StageTests(unittest.TestCase):
    def test_bios_is_staged_under_both_names(self):
        with tempfile.TemporaryDirectory() as d:
            host.stage_bios(d, b"\x5A" * host.BIOS_SIZE)
            self.assertEqual(sorted(os.listdir(d)), sorted(host.BIOS_NAMES))
            for n in host.BIOS_NAMES:
                with open(os.path.join(d, n), "rb") as f:
                    self.assertEqual(f.read(), b"\x5A" * host.BIOS_SIZE)

    def test_wrong_size_is_refused_and_nothing_is_written(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(host.HostError):
                host.stage_bios(d, b"\0" * 100)
            self.assertEqual(os.listdir(d), [])


class IsolatedTests(unittest.TestCase):
    def test_sessions_run_in_the_shared_forked_helper(self):
        self.assertIs(host.HostError, forked.HostError)
        self.assertIs(host.isolated, forked.isolated)

    def test_the_result_comes_back(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(host.isolated(lambda: {"a": [1, 2]}, d), {"a": [1, 2]})

    def test_an_exception_in_the_child_is_reported(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(host.HostError) as cm:
                host.isolated(lambda: 1 / 0, d)
            self.assertIn("ZeroDivisionError", str(cm.exception))

    def test_a_crash_in_the_child_is_reported_not_propagated(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(host.HostError) as cm:
                host.isolated(lambda: os.kill(os.getpid(), 11), d)
            self.assertIn("signal 11", str(cm.exception))

    def test_the_parent_state_is_untouched(self):
        box = []
        with tempfile.TemporaryDirectory() as d:
            host.isolated(lambda: box.append(1), d)
        self.assertEqual(box, [])


class CoreLogTest(unittest.TestCase):
    def test_the_second_core_gets_a_logger_to_call(self):   # with none, its first message is a call through a null pointer
        m = yaba.YabaMachine.__new__(yaba.YabaMachine)
        out = C.c_void_p()
        self.assertTrue(m._env(yaba.ENV_GET_LOG_INTERFACE, C.addressof(out)))
        self.assertTrue(out.value)
        C.CFUNCTYPE(None, C.c_int, C.c_char_p, C.c_int)(out.value)(3, b"%d", 1)

if __name__ == "__main__":
    unittest.main()
