# SPDX-License-Identifier: MPL-2.0
"""The play suite's judging, the second disc derived from the first, and the tray moves the runner makes."""
import unittest

from saturnrun import suites
from saturnrun.layout import CARTS, L

import sys

sys.path.insert(0, CARTS)
import build_disc  # noqa: E402
import iso9660  # noqa: E402

GOOD = {"stage": 5, "want": 2, "irqs_in_60": 60, "cd_reads": 4, "cd_irqs": 12, "saved": 1, "slave_read": 1, "slave_ran": 1, "reset_seen": 1,
        "clean": 1, "irqs_again": 30, "kept": 1, "changes": 2, "refused": 1, "disc2_data": 1, "booted_disc": 2,
        "slave_set": 1, "slave_chg": 1, "mask_after": 1, "rom_calls": 7}


def run(**change):
    words = dict.fromkeys(L.PLAY_WORDS, 0)
    words.update(GOOD)
    words.update(change)
    return suites.PlayRun(words=words)


def failed(r):
    return [c.name for c in suites.play_checks(r) if not c.ok]


class PlayChecks(unittest.TestCase):
    def test_a_whole_run_passes_thirteen_checks(self):
        self.assertEqual(len(suites.play_checks(run())), 13)
        self.assertEqual(failed(run()), [])

    def test_a_program_that_never_ran_fails_every_check(self):
        self.assertEqual(len(failed(suites.PlayRun(words=dict.fromkeys(L.PLAY_WORDS, 0)))), 13)
        self.assertEqual(len(failed(suites.PlayRun(crashed="boom"))), 13)

    def test_each_word_has_a_check_that_depends_on_it(self):
        for name, value in (("irqs_in_60", 20), ("cd_reads", 3), ("cd_irqs", 0), ("saved", 0), ("slave_ran", 0), ("slave_read", 0),
                            ("reset_seen", 0), ("clean", 0), ("irqs_again", 0), ("kept", 0), ("changes", 0), ("refused", 0),
                            ("disc2_data", 0), ("booted_disc", 1), ("slave_set", 0), ("slave_chg", 0), ("mask_after", 0), ("rom_calls", 5)):
            with self.subTest(name):
                self.assertEqual(len(failed(run(**{name: value}))), 1)


def record(**change):
    words = dict.fromkeys(L.BACK_WORDS, 0)
    words.update({"busy_dma": 0x5A5A5A5A, "busy_slave": 9, "busy_clock": 1, "irqs": 30, "slave_ran": 1, "disc_ok": 1, "reset_armed": 1})
    r = suites.BackRecord(words=words, state=dict.fromkeys((x.name for x in L.BACK_STATE), 0), entry=(0,) * len(L.ENTRY_NAMES),
                          picture=(320, 224, 1), silent=True)
    for name, value in change.items():
        if name in words:
            r.words[name] = value
        elif name in r.state:
            r.state[name] = value
        else:
            setattr(r, name, value)
    return r


def back(first=None, second=None, held="", reset=None):
    return suites.BackRun(first=first or record(), second=second or record(), held=held, reset=reset or record())


def back_failed(r):
    return [c.name for c in suites.back_checks(r) if not c.ok]


class BackChecks(unittest.TestCase):
    def test_a_whole_run_passes_seven_checks(self):
        self.assertEqual(len(suites.back_checks(back())), 7)
        self.assertEqual(back_failed(back()), [])

    def test_a_disc_that_was_not_started_again_fails_every_check(self):
        self.assertEqual(len(back_failed(suites.BackRun(first=record()))), 7)
        self.assertEqual(len(back_failed(suites.BackRun(crashed="boom"))), 7)

    def test_the_reset_button_check_names_what_the_program_left(self):
        for name, value, word in (("dotsel", 1, "dot select"), ("vdp2_tvmd", 0x8001, "TVMD"), ("sh_dmaor", 1, "DMAOR"),
                                  ("reset_d0en", 0x100, "SCU DMA enables"), ("reset_dma", 2, "SCU DMA still runs")):
            with self.subTest(name):
                c = [c for c in suites.back_checks(back(reset=record(**{name: value}))) if not c.ok]
                self.assertEqual(len(c), 1)
                self.assertIn("reset button", c[0].name)
                self.assertIn(word, c[0].detail)

    def test_the_reset_button_check_needs_a_program_that_armed_something_and_came_back(self):
        self.assertIn("reset button", back_failed(back(reset=record(reset_armed=0)))[0])
        self.assertIn("reset button", back_failed(suites.BackRun(first=record(), second=record()))[0])

    def test_a_button_that_acted_while_held_fails_the_start_check(self):
        self.assertEqual(back_failed(back(held="the screen changed while the buttons were held")),
                         ["play: return: a held button does nothing and a fresh press of Start starts the disc again"])

    def test_each_part_of_the_record_has_a_check_that_depends_on_it(self):
        for name, value, word in (("entry", (1,) * len(L.ENTRY_NAMES), "registers"), ("sh_ccr", 9, "machine"), ("scu_aref", 1, "machine"),
                                  ("vectors", 1, "machine"), ("semaphores", 1, "machine"), ("dotsel", 1, "machine"),
                                  ("vdp2_tvmd", 1, "video"), ("scsp_mvol", 15, "video"), ("picture", (352, 224, 1), "video"),
                                  ("silent", False, "video"), ("dirt_low", 5, "work RAM"), ("dirt_high", 5, "work RAM"),
                                  ("irqs", 0, "work after"), ("slave_ran", 0, "work after"), ("disc_ok", 0, "work after")):
            with self.subTest(name):
                got = back_failed(back(second=record(**{name: value})))
                self.assertEqual(len(got), 1, got)
                self.assertIn(word, got[0])

    def test_what_differs_is_named(self):
        c = [c for c in suites.back_checks(back(second=record(sh_ccr=9, sh_tcr=2))) if not c.ok][0]
        self.assertEqual(c.detail, "differs: sh_ccr, sh_tcr")

    def test_a_first_run_that_left_nothing_busy_proves_nothing(self):
        for name in ("busy_dma", "busy_slave", "busy_clock"):
            with self.subTest(name):
                self.assertTrue(back_failed(back(first=record(**{name: 0}))))


class SecondDisc(unittest.TestCase):
    def test_the_second_disc_differs_in_its_device_field_and_data(self):
        first = build_disc.play_image(bytes(L.IP_SIZE), b"\0" * 64)
        second = suites.second_disc(first)
        self.assertEqual(first[0x38:0x40], b"CD-1/2  ")
        self.assertEqual(second[0x38:0x40], b"CD-2/2  ")
        self.assertEqual(iso9660.read(second)["1ST_READ.BIN"], iso9660.read(first)["1ST_READ.BIN"])
        self.assertEqual(iso9660.read(second)["DATA.BIN"], build_disc.data_file(2))

    def test_the_data_file_is_where_the_program_reads_it(self):
        img = build_disc.play_image(bytes(L.IP_SIZE), b"\0" * 64)
        at = L.DATA_LSN * 2048
        self.assertEqual(img[at:at + L.DATA_SECTORS * 2048], build_disc.data_file(1))


class Tray(unittest.TestCase):
    def test_the_wrong_disc_goes_in_first_then_the_second(self):
        self.assertEqual([suites.disc_for_request(n) for n in (1, 2, 3)], [0, 1, 1])


if __name__ == "__main__":
    unittest.main()
