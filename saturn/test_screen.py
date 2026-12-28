# SPDX-License-Identifier: MPL-2.0
"""The no-disc screen on both cores: the status messages, the settings page and the saved-data manager. The no-disc picture itself is the
runner's check, the backup library test_bup.py's and test_boot.py's, the player test_player.py's."""
import os
import struct
import unittest

import emutest
from emutest import L, build_disc, cores
from screentext import read_line

START, RIGHT, DOWN, A = 3, 7, 5, 0
MESSAGE, PAGES, MUSIC_HINT = 176, 212, 160
RESULT = 0x060A0000
SETTINGS_ROW, ROW_HEIGHT, LANGUAGE, YEAR = 48, 14, 0, 2


class ScreenTest(emutest.Emulated):
    def lines(self, disc, *rows, frames=300):
        def drive(m):
            m.run(frames)
            return m.picture()

        shot = self.session(drive, disc)
        return [read_line(shot, y) for y in rows]

    def test_n2_no_disc(self):
        self.assertEqual(self.lines(None, MESSAGE, PAGES), ["No disc", "A Settings   C Saved data"])

    def test_n2_a_data_disc_that_is_no_saturn_disc(self):
        cue = self.write_disc(self.variant(0, b"SEGA SEGAXATURN "))
        self.assertEqual(self.lines(cue, MESSAGE), ["This disc cannot be played"])

    def test_n2_a_damaged_header(self):
        for name, offset, data in (("no area named", 0x40, b"X#        "), ("stack not in work RAM", 0xE8, b"\x05\xF0\0\0")):
            with self.subTest(name):
                cue = self.write_disc(self.variant(offset, data))
                self.assertEqual(self.lines(cue, MESSAGE), ["This disc cannot be played"])

    def test_n2_a_disc_of_another_region(self):
        if cores.CORES[self.core].area_follows_disc:
            self.not_judged(cores.NO_OTHER_AREA)
        cue = self.write_disc(self.variant(0x40, b"J         "))
        self.assertEqual(self.lines(cue, MESSAGE), ["This disc is for another region"])

    def test_n2_a_music_disc(self):
        cue = build_disc.audio_disc(self.tmp, "music", (220, 441), 4)
        self.assertEqual(self.lines(cue, MESSAGE, MUSIC_HINT), ["Music disc", "Start Play music"])

    def test_n2_the_open_lid(self):
        self.needs_tray()
        cue = build_disc.audio_disc(self.tmp, "music", (220,), 4)

        def drive(m):
            m.run(300)
            m.eject_disc(True)
            m.run(90)
            return m.picture()

        self.assertEqual(read_line(self.session(drive, self.playlist(cue)), MESSAGE), "The lid is open")

    def test_n3_the_language_and_date_set_on_the_page_are_read_by_a_program(self):
        """The program reads them, then asks for the screen; they are set there, and after the reset button it reads them again."""
        cue = self.write_disc(self.program(["probe_start.S", "probe_smpc.c"]))

        def drive(m):
            m.run(500)
            before = struct.unpack(">4I", m.read(RESULT, 16))
            m.press(A)
            m.press(RIGHT)                      # English to German
            m.press(DOWN)
            m.press(DOWN)
            m.press(RIGHT)                      # the year, one on
            shot = m.picture()
            m.press(A)
            m.write(RESULT, bytes(16))
            m.lib.retro_reset()
            m.run(500)
            after = struct.unpack(">4I", m.read(RESULT, 16))
            return before, after, [read_line(shot, SETTINGS_ROW + row * ROW_HEIGHT) for row in (LANGUAGE, YEAR)]

        (done, _, smem, _), after, (language, year) = self.session(drive, cue)
        self.assertEqual((done, smem & 0x0F), (0x600D, 0))
        self.assertEqual(language.split(), ["Language", "German"])
        if not cores.CORES[self.core].settings_kept:
            self.not_judged(cores.NO_SETTINGS)
        done, got_year, smem, clock_set = after
        self.assertEqual((done, smem & 0x0F, clock_set), (0x600D, 1, 1))
        self.assertEqual("%04x" % got_year, year.split()[1])

    def test_n5_a_save_is_still_there_after_a_reboot(self):
        self.needs_saves()
        cue = self.write_disc(self.program(["probe_start.S", "probe_keep.c"]))
        home = os.path.join(self.tmp, "home")

        def drive(m):
            m.run(500)
            return struct.unpack(">3I", m.read(RESULT, 12))

        self.assertEqual(self.session(drive, cue, home=home), (0x600D, 5, 0))            # not found: a new memory
        self.assertEqual(self.session(drive, cue, home=home), (0x600D, 0, 0x4B656570))   # found, with its data

    def test_n7_a_program_that_calls_the_screen_gets_it_and_never_returns(self):
        cue = self.write_disc(self.program(["probe_calls.S"]))

        def drive(m):
            m.run(500)
            shot = m.picture()
            m.run(300)
            return shot, m.picture(), struct.unpack(">8I", m.read(RESULT, 32))

        first, later, words = self.session(drive, cue)
        for shot in (first, later):
            self.assertEqual([read_line(shot, MESSAGE), read_line(shot, PAGES)], ["Disc in the drive", "A Settings   C Saved data"])
        self.assertEqual((words[6], words[7]), (0, 2))                                  # it did not return; the call was the last step


class ScreenTestOnYaba(ScreenTest):
    core = "yaba"


if __name__ == "__main__":
    unittest.main()
