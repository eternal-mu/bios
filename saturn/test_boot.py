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
        greens = sum(1 for i in range(0, len(pixels), 4) if pixels[i + 1] > 100 and pixels[i + 2] < 80)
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
            "IP size too small": self.variant(0xE0, struct.pack(">I", 0x800)),
            "stack out of range": self.variant(0xE8, struct.pack(">I", 0x06000100)),
            "no area code group": self.variant(0xE00, bytes(0x100)),
        }
        for name, disc in cases.items():       # the runner's console is North American (area letter U)
            with self.subTest(name):
                if name == "another area only" and cores.CORES[self.core].area_follows_disc:
                    self.not_judged(cores.NO_OTHER_AREA)
                self.assertEqual(self.stage(disc), 0)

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
