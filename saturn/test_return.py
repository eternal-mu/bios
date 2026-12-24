# SPDX-License-Identifier: MPL-2.0
"""Every way into the BIOS's screens has a way back to a running disc: from a program's call (SYS_EXECDMP) and from power-on, through the
settings and saved-data pages, an opened lid, a disc that fails the check and a music disc. The program counts its starts and calls the screen
each time. The disc changes need a core with disc control."""
import struct
import unittest

import emutest
from emutest import build_disc
from screentext import read_line

A, START, B, DOWN = 0, 3, 8, 5
MESSAGE, TITLE = 176, 16
STARTS = 0x06000210            # the probe's count, in the memory only power-on clears
SWAP = 60                      # frames the lid stays open, and after it closes for the screen to look


class ReturnTest(emutest.Emulated):
    def setUp(self):
        super().setUp()
        self.game = self.write_disc(self.program(["probe_start.S", "probe_again.c"]), "game")
        self.other = self.write_disc(self.variant(0, b"SEGA SEGAXATURN "), "other")      # a data disc that fails the check
        self.music = build_disc.audio_disc(self.tmp, "music", (220,), 4)

    @staticmethod
    def starts(m):
        return struct.unpack(">I", m.read(STARTS, 4))[0]

    def message(self, m):
        return read_line(m.picture(), MESSAGE)

    def swap(self, m, index):
        m.eject_disc(True)
        m.run(SWAP)
        m.set_disc(index)
        m.eject_disc(False)
        m.run(SWAP * 2)

    def start(self, m):
        """A fresh press of Start, then time for the disc to be checked, loaded and to call the screen again."""
        m.press(START, after=420)

    def pad_c(self):
        return emutest.cores.CORES[self.core].pad_c

    def called_screen(self, m):
        m.run(500)
        self.assertEqual((self.starts(m), self.message(m)), (1, "Disc in the drive"))

    def test_start_starts_the_disc_again_each_time(self):
        def drive(m):
            self.called_screen(m)
            seen = []
            for _ in range(2):
                self.start(m)
                seen.append((self.starts(m), self.message(m)))
            return seen

        self.assertEqual(self.session(drive, self.game), [(2, "Disc in the drive"), (3, "Disc in the drive")])

    def test_start_on_the_settings_page_waits_for_the_way_back(self):
        def drive(m):
            self.called_screen(m)
            m.press(A)
            self.start(m)
            on_page = (self.starts(m), read_line(m.picture(), TITLE))
            m.press(B)
            self.start(m)
            return on_page, self.starts(m)

        self.assertEqual(self.session(drive, self.game), ((1, "Settings"), 2))

    def test_start_after_the_saved_data_page(self):
        def drive(m):
            self.called_screen(m)
            m.press(self.pad_c())
            title = read_line(m.picture(), TITLE)
            m.press(B)
            self.start(m)
            return title, self.starts(m)

        self.assertEqual(self.session(drive, self.game), ("Saved data", 2))

    def test_a_button_down_when_the_pad_starts_answering_does_nothing(self):
        def drive(m):
            m.lib.retro_set_controller_port_device(0, 0)   # no pad on the screen the program calls
            self.called_screen(m)
            m.held = {START}
            m.lib.retro_set_controller_port_device(0, 1)
            m.run(420)
            held = self.starts(m)
            m.held = set()
            m.run(30)
            self.start(m)
            return held, self.starts(m)

        self.assertEqual(self.session(drive, self.game), (1, 2))

    def test_the_lid_opened_and_closed_starts_nothing_and_start_does(self):
        self.needs_tray()

        def drive(m):
            self.called_screen(m)
            m.eject_disc(True)
            m.run(SWAP)
            opened = self.message(m)
            m.eject_disc(False)
            m.run(420)
            closed = (self.starts(m), self.message(m))
            self.start(m)
            return opened, closed, self.starts(m)

        self.assertEqual(self.session(drive, self.playlist(self.game)), ("The lid is open", (1, "Disc in the drive"), 2))

    def test_a_disc_that_fails_the_check_keeps_the_screen_until_a_good_one(self):
        self.needs_tray()

        def drive(m):
            self.called_screen(m)
            self.swap(m, 1)
            self.start(m)
            refused = (self.starts(m), self.message(m))
            self.swap(m, 0)
            back = (self.starts(m), self.message(m))
            self.start(m)
            return refused, back, self.starts(m)

        self.assertEqual(self.session(drive, self.playlist(self.game, self.other)),
                         ((1, "This disc cannot be played"), (1, "Disc in the drive"), 2))

    def test_a_disc_that_fails_the_check_at_power_on_gives_way_to_a_good_one(self):
        self.needs_tray()

        def drive(m):
            m.run(300)
            self.start(m)
            refused = (self.starts(m), self.message(m))
            self.swap(m, 1)
            m.run(300)
            return refused, self.starts(m)

        self.assertEqual(self.session(drive, self.playlist(self.other, self.game)), ((0, "This disc cannot be played"), 1))

    def test_a_music_disc_and_back(self):
        self.needs_tray()

        def drive(m):
            self.called_screen(m)
            self.swap(m, 1)
            shown = self.message(m)
            m.press(START)
            title = read_line(m.picture(), TITLE)
            m.press(B)
            self.swap(m, 0)
            back = self.starts(m)
            self.start(m)
            return shown, title, back, self.starts(m)

        self.assertEqual(self.session(drive, self.playlist(self.game, self.music)), ("Music disc", "Music disc", 1, 2))

    def test_the_lid_opened_on_a_page_and_closed_again(self):
        self.needs_tray()

        def drive(m):
            self.called_screen(m)
            m.press(self.pad_c())
            self.swap(m, 0)
            m.press(B)
            m.run(60)
            self.start(m)
            return self.starts(m)

        self.assertEqual(self.session(drive, self.playlist(self.game)), 2)


class ReturnTestOnYaba(ReturnTest):
    core = "yaba"


if __name__ == "__main__":
    unittest.main()
