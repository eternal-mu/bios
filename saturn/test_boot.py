# SPDX-License-Identifier: MPL-2.0
"""The built image on the emulated drive, with discs the runner does not try: refusals, a later copy of the initial program, the SCU routine,
the slave start, SYS_EXECDMP, the backup library, the semaphores, the mask calls and the clock change. The tests need the SH toolchain and an
already built Beetle Saturn core (they never build one), and are skipped without."""
import os
import struct
import unittest

import emutest
from emutest import L, cores
from screentext import read_line


class BootTest(emutest.Emulated):
    def run_disc(self, disc, frames=400, peek=(L.RES + L.O_STAGE, 4)):
        """Boot with `disc` in the drive, run, and return the bytes at `peek`."""
        def drive(m):
            m.run(frames)
            return m.read(*peek)

        return self.session(drive, self.write_disc(disc))

    def stage(self, disc):
        return struct.unpack(">I", self.run_disc(disc))[0]

    def test_the_mark_is_on_screen_by_the_third_frame(self):
        """The mark, not only the back colour: its pixels are the brand's primary."""
        def drive(m):
            m.capture = True
            m.run(3)
            return m.shot

        width, height, pixels = self.session(drive)
        greens = sum(1 for i in range(0, len(pixels), 4) if pixels[i + 1] > 100 and min(pixels[i], pixels[i + 2]) < 80)   # Yaba swaps red and blue
        self.assertGreater(greens, 20)

    def test_both_work_rams_are_cleared_before_the_program(self):
        """RAM filled before the first instruction is zero at hand-off outside the system area and what the disc loaded."""
        cue = self.write_disc(self.disc)

        def drive(m):
            for bank in (0x00200000, 0x06000000):
                m.write(bank, b"\xA5" * 0x100000)
            m.run(400)
            return m.u32(L.RES + L.O_STAGE), m.read(0x00200000, 0x100000), m.read(0x060C0000, 0x30000)

        stage, low, high = self.session(drive, cue)
        self.assertEqual(stage, L.STAGE_READY)
        self.assertEqual((low.count(0), high.count(0)), (len(low), len(high)))

    def test_the_test_disc_starts(self):
        self.assertEqual(self.stage(self.disc), L.STAGE_READY)

    def test_refused_discs_do_not_start(self):
        cases = {
            "wrong hardware identifier": self.variant(0, b"SEGA SEGAXATURN "),
            "another area only": self.variant(0x40, b"J         "),
            "retired letters only": self.variant(0x40, b"KBAL      "),
            "no area named at all": self.variant(0x40, b"X#        "),
            "no area code group": self.variant(0xE00, bytes(0x100)),
        }
        for name, disc in cases.items():       # the runner's console is North American (area letter U)
            with self.subTest(name):
                if name == "another area only" and cores.CORES[self.core].area_follows_disc:
                    self.not_judged(cores.NO_OTHER_AREA)
                self.assertEqual(self.stage(disc), 0)

    def header(self, **words):
        """The test disc with header words replaced: stack_m, stack_s, ip_size, first."""
        img = bytearray(self.disc)
        for name, value in words.items():
            struct.pack_into(">I", img, {"ip_size": 0xE0, "stack_m": 0xE8, "stack_s": 0xEC, "first": 0xF0}[name], value)
        return bytes(img)

    def test_a_master_stack_outside_the_documented_range_is_given_to_the_program(self):
        at = L.RES + L.O_ENTRY + 4 * L.ENTRY_NAMES.index("r15")
        for sp in (0x06001E00, 0x0600AFFC, 0x00300000, 0x26002000):
            with self.subTest(hex(sp)):
                def drive(m):
                    m.run(400)
                    return m.u32(L.RES + L.O_STAGE), m.u32(at)

                self.assertEqual(self.session(drive, self.write_disc(self.header(stack_m=sp))), (L.STAGE_READY, sp))

    def test_a_slave_stack_below_the_documented_range_is_given_to_the_slave(self):
        disc = bytearray(self.program(["probe_calls.S"]))
        struct.pack_into(">I", disc, 0xEC, 0x06001E00)
        words = self.run_disc(bytes(disc), peek=(0x060A0000, 16))
        _, mark, _, sp = struct.unpack(">4I", words)
        self.assertEqual((mark, sp), (0x5A5A5A5A, 0x06001E00))

    def test_a_stack_that_cannot_work_is_refused(self):
        for name in ("stack_m", "stack_s"):
            for sp in (0x06001E02, 0x05F00000, 0x06000000, 0x06100004, 0x00200000, 0x00400000):
                with self.subTest("%s %#x" % (name, sp)):
                    self.assertEqual(self.stage(self.header(**{name: sp})), 0)

    def test_an_area_byte_of_no_area_is_ignored(self):
        self.assertEqual(self.stage(self.variant(0x40, b"U X#      ")), L.STAGE_READY)

    def test_an_ip_size_outside_the_documented_range_starts(self):
        for size in (0, 0x800, 0x1102):
            with self.subTest(hex(size)):
                self.assertEqual(self.stage(self.header(ip_size=size)), L.STAGE_READY)
        for size in (0x9000, 0xFFFFFFFF):      # no first file: nothing has to fit above the initial program
            with self.subTest(hex(size)):
                self.assertEqual(self.stage(self.header(ip_size=size, first=0)), L.STAGE_ENTRY)

    def test_a_first_file_that_would_overwrite_what_is_running_is_refused(self):
        cases = {"system area": dict(first=0x06001000), "initial program": dict(first=0x06003000),
                 "entry of a short initial program": dict(ip_size=0x800, first=0x06002800),
                 "initial program past the system area": dict(ip_size=0xFFFFFFFF, first=0x06009000),
                 "above work RAM": dict(first=0x06100000), "between the work RAMs": dict(first=0x00300000),
                 "too long for the low work RAM": dict(first=0x002F0000)}
        for name, words in cases.items():
            with self.subTest(name):
                self.assertEqual(self.stage(self.header(**words)), 0)

    def test_a_first_file_address_in_low_work_ram_is_loaded_there(self):
        def drive(m):
            m.run(400)
            return m.u32(L.RES + L.O_STAGE), m.read(0x00200000, 64)

        first_file = self.disc[21 * 2048:21 * 2048 + 64]
        self.assertEqual(self.session(drive, self.write_disc(self.header(first=0x00200000))), (L.STAGE_ENTRY, first_file))

    def test_reserved_header_bytes_are_ignored(self):
        for offset, data in ((0xD0, b"\1" * 16), (0xE4, b"\x06\x00\x20\x00"), (0xF8, b"\1" * 8)):
            with self.subTest(hex(offset)):
                self.assertEqual(self.stage(self.variant(offset, data)), L.STAGE_READY)

    def test_the_header_is_copied_for_the_program(self):
        self.assertEqual(self.run_disc(self.disc, peek=(0x06000C00, 256)), self.disc[:256])

    def test_a_later_copy_of_the_initial_program_is_used(self):
        img = bytearray(self.disc)
        img[4 * 2048:7 * 2048] = img[:3 * 2048]      # a second copy, three sectors long
        img[:16] = b"\0" * 16
        self.assertEqual(self.stage(bytes(img)), L.STAGE_READY)

    def test_a_disc_without_a_first_file_address_starts(self):
        disc = self.variant(0xF0, b"\0\0\0\0")
        entry = self.run_disc(disc)
        self.assertEqual(struct.unpack(">I", entry)[0], L.STAGE_ENTRY)      # the initial program ran; no first file was loaded for it
        words = self.run_disc(disc, peek=(L.RES + L.O_ENTRY, 4 * len(L.ENTRY_NAMES)))
        self.assertEqual(struct.unpack(">%dI" % len(L.ENTRY_NAMES), words)[L.ENTRY_NAMES.index("vbr")], L.VECTOR_BASE)

    def test_scu_routine_slave_start_and_player_entry(self):
        words = self.run_disc(self.program(["probe_calls.S"]), peek=(0x060A0000, 32))
        calls, mark, vbr, sp, sr, registers, returned, step = struct.unpack(">8I", words)
        self.assertEqual(step, 2)
        self.assertGreaterEqual(calls, 60)
        self.assertEqual(registers, 1)
        self.assertEqual(sr & 0xF0, 0xF0)                 # V-Blank-In runs at level 15
        self.assertEqual((mark, vbr, sp), (0x5A5A5A5A, 0x06000400, L.SLAVE_STACK))
        self.assertEqual(returned, 0)

    def calls_as_a_game(self):
        words = self.run_disc(self.program(["probe_start.S", "probe_bios.c"]), frames=600, peek=(0x060A0000, 256))
        w = struct.unpack(">64I", words)
        self.assertEqual(w[63], 0x600D, "the program did not finish: %s" % (w[:40],))
        return w

    def test_backup_library(self):
        self.needs_saves()
        w = self.calls_as_a_game()
        self.assertEqual(w[0:5], (0x00010001, 0, 0, 1, 0))                      # devices, select, format of device 1 and 0
        self.assertEqual(w[5:12], (0, 0x8000, 512, 64, 58 * 510 - 30, 510, 510 // 4))
        self.assertEqual(w[12:19], (0, 6, 0, 0, 200, 7, 0))                     # write, exists, replace, read, verify
        self.assertEqual(w[19:22], (1, 200 << 16 | 4, 12345678))                # the directory
        self.assertEqual(w[22:24], (16, 0x80 << 24 | ord("S") << 16 | ord("A") << 8 | 1))        # the format on the medium
        self.assertEqual(w[24], 12345678)
        self.assertEqual(w[26:29], (4, 0, 5))                                   # no room, delete, not found

    def test_semaphores_masks_and_clock(self):
        w = self.calls_as_a_game()
        self.assertEqual(w[29:32], (1, 0, 1))                                   # semaphores
        self.assertEqual(w[32:34], (0xFFFF7FFE, 0xFFFFFFFF))                    # masks
        self.assertEqual(w[34:37], (1, 0, 0xFFFFFFFF))                          # clock
        self.assertEqual(w[37] & 0x003E, 0, hex(w[37]))                         # DRDY, CSCT, BFUL, PEND and DCHG clear at the entry

    def test_a_language_saved_on_the_settings_page_is_read_back(self):
        """No disc: A opens the settings, right picks the next language, A saves, A opens them again."""
        def drive(m):
            m.run(250)
            m.press(0)
            before = read_line(m.picture(), 48)
            m.press(7)
            chosen = read_line(m.picture(), 48)
            m.press(0)
            m.press(0)
            return before, chosen, read_line(m.picture(), 48)

        before, chosen, reopened = self.session(drive)
        self.assertEqual((before.split(), chosen.split()), (["Language", "English"], ["Language", "German"]))
        self.assertEqual(chosen, reopened)


class BootTestOnYaba(BootTest):
    core = "yaba"


if __name__ == "__main__":
    unittest.main()
