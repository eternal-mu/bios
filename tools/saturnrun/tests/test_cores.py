# SPDX-License-Identifier: MPL-2.0
"""The two cores without an emulator: which core a spec names, what each stages, where the second core's work RAM is, and `--core both`."""
import contextlib
import ctypes as C
import io
import os
import tempfile
import unittest
from unittest import mock

from emuboot import provision, report
from saturnrun import cores, host, model, saturnrun, suites, yaba
from saturnrun.layout import L

YABA_SO = "/x/yabasanshiro_libretro.so"


class CoreChoice(unittest.TestCase):
    def path(self, spec, env=None, cache="/nowhere"):
        with mock.patch.dict(os.environ, env or {}, clear=True), mock.patch.object(provision, "ensure_core", lambda name: "/cache/" + name), \
                mock.patch.object(provision, "cache_dir", lambda: cache):
            return cores.core_path(spec)

    def test_a_patched_build_of_the_second_core_in_the_cache_is_preferred_to_the_pin(self):
        with tempfile.TemporaryDirectory() as cache:
            so = os.path.join(cache, "yabasanshiro-patched", "yabasanshiro_libretro.so")
            os.makedirs(os.path.dirname(so))
            open(so, "wb").close()
            self.assertEqual(self.path("yaba", cache=cache), so)
            self.assertEqual(self.path("yaba", {"SATURN_YABA_CORE": "/y/yabasanshiro.so"}, cache=cache), "/y/yabasanshiro.so")
            self.assertEqual(self.path("beetle", cache=cache), "/cache/beetle_saturn")

    def test_names_resolve_to_the_pinned_builds_and_beetle_is_the_default(self):
        self.assertEqual(self.path(None), "/cache/beetle_saturn")
        self.assertEqual(self.path("beetle"), "/cache/beetle_saturn")
        self.assertEqual(self.path("yaba"), "/cache/yabasanshiro")

    def test_the_environment_picks_a_core_or_overrides_a_build(self):
        self.assertEqual(self.path(None, {"SATURN_CORE": "yaba"}), "/cache/yabasanshiro")
        self.assertEqual(self.path(None, {"SATURN_CORE": "/y/b.so"}), "/y/b.so")
        self.assertEqual(self.path("yaba", {"SATURN_YABA_CORE": "/y/yabasanshiro.so"}), "/y/yabasanshiro.so")
        self.assertEqual(self.path("yaba", {"SATURN_CORE": "/y/b.so"}), "/cache/yabasanshiro")     # the Beetle path says nothing about the other core

    def test_a_path_is_known_by_its_file_name(self):
        self.assertEqual(cores.kind_of(YABA_SO), "yaba")
        self.assertEqual(cores.kind_of("/x/mednafen_saturn_libretro.so"), "beetle")

    def test_each_core_reads_the_image_under_its_own_names(self):
        self.assertEqual(cores.CORES["beetle"].bios_names, host.BIOS_NAMES)
        self.assertEqual(cores.CORES["yaba"].bios_names, ("saturn_bios.bin",))
        with tempfile.TemporaryDirectory() as d:
            host.stage_bios(d, b"\1" * host.BIOS_SIZE, cores.CORES["yaba"].bios_names)
            self.assertEqual(os.listdir(d), ["saturn_bios.bin"])

    def test_the_second_core_never_runs_its_own_bios_in_place_of_the_image(self):
        self.assertEqual(cores.CORES["yaba"].options["yabasanshiro_force_hle_bios"], "disabled")


class SecondCoreRam(unittest.TestCase):
    def test_symbol_listing(self):
        text = "00000000001cfc00 b HighWram\n00000000001cfbf8 b LowWram\n                 U memcpy\n00000000000f1e60 T retro_run\n"
        self.assertEqual(yaba.parse_symbols(text), {"HighWram": 0x1CFC00, "LowWram": 0x1CFBF8, "retro_run": 0xF1E60})

    def test_the_two_banks_are_separate_buffers_in_16_bit_word_order(self):
        m = yaba.YabaMachine.__new__(yaba.YabaMachine)
        high, low = C.create_string_buffer(host.BANK), C.create_string_buffer(host.BANK)
        m._banks = lambda: (C.addressof(low), C.addressof(high))
        m.put32(0x06000010, 0x11223344)
        m.put32(0x00200010, 0x55667788)
        self.assertEqual(high.raw[0x10:0x14], b"\x22\x11\x44\x33")
        self.assertEqual(low.raw[0x10:0x14], b"\x66\x55\x88\x77")
        self.assertEqual(m.u32(0x06000010), 0x11223344)

    def test_a_repeated_frame_keeps_the_picture(self):
        m = yaba.YabaMachine.__new__(yaba.YabaMachine)
        m.hashes, m.blank, m.capture, m._screen = [], [], False, object()
        m._pixels = lambda w, h: b"\1\2\3\4" * (w * h - 1) + b"\0\0\0\0"
        m._video(None, 0, 0, 0)
        m._video(-1, 4, 2, 0)
        m._video(None, 4, 2, 0)
        self.assertEqual(m.hashes[1], m.hashes[2])
        self.assertEqual(m.blank, [True, False, False])

    def test_a_software_picture_is_read_from_the_frame_the_core_hands_over(self):
        m = yaba.YabaMachine.__new__(yaba.YabaMachine)
        m.hashes, m.blank, m.capture, m._screen, m.fmt, m.video_sink = [], [], False, None, 1, None
        frame = C.create_string_buffer(b"\1\2\3\4" * 7 + b"\0\0\0\0", 32)
        m._video(C.addressof(frame), 4, 2, 16)
        self.assertEqual((m.blank, len(m.hashes)), ([False], 1))


def play_words(**change):
    words = dict.fromkeys(L.PLAY_WORDS, 0)
    words.update(magic=L.MAGIC, stage=3, irqs_in_60=60, cd_reads=4, cd_irqs=23, slave_read=1, slave_ran=1, reset_seen=1, clean=1, irqs_again=30,
                 slave_set=1, slave_chg=1, mask_after=1, rom_calls=7)
    words.update(change)
    return words


class WhatACoreCannotShow(unittest.TestCase):
    def checks(self, core, saves=False, **change):
        return suites.play_checks(suites.PlayRun(words=play_words(**change), core=core, saves=saves))

    def test_saves_are_judged_by_what_the_loaded_build_exposes(self):
        self.assertFalse(cores.keeps_saves("yaba", 0))
        self.assertTrue(cores.keeps_saves("yaba", 0x10000))
        self.assertTrue(cores.keeps_saves("beetle", 0))
        judged = self.checks("yaba", saves=True)
        self.assertEqual([c.name for c in judged if c.na], ["play: " + n for n in (
            "a disc change is seen and the new disc read", "the second disc is asked for: the wrong one refused, the right one read",
            "a reset with the second disc in starts that disc")])
        failed = [c.name for c in judged if not c.ok and not c.na]
        self.assertEqual(failed, ["play: a saved file reads back", "play: the saved file is still there after the reset"])

    def test_saves_and_disc_changes_are_not_judged_on_the_second_core(self):
        checks = self.checks("yaba")
        self.assertEqual([c.name for c in checks if c.na], ["play: " + n for n in (
            "a saved file reads back", "the saved file is still there after the reset", "a disc change is seen and the new disc read",
            "the second disc is asked for: the wrong one refused, the right one read", "a reset with the second disc in starts that disc")])
        self.assertTrue(all(c.ok != bool(c.na) for c in checks))              # the other eight pass

    def test_the_same_run_fails_those_checks_on_the_first_core(self):
        self.assertEqual(sum(1 for c in self.checks("beetle") if not c.ok), 5)

    def test_a_check_a_core_cannot_judge_never_counts_as_a_pass(self):
        checks = {c.name: c for c in self.checks("yaba", saved=1, cd_reads=3)}
        saved = checks["play: a saved file reads back"]
        self.assertEqual((saved.ok, bool(saved.na)), (False, True))
        reads = checks["play: disc reads under interrupts give the disc's data"]
        self.assertEqual((reads.ok, reads.na), (False, ""))

    def test_a_crash_is_never_excused(self):
        self.assertFalse(any(c.ok or c.na for c in suites.play_checks(suites.PlayRun(crashed="boom", core="yaba"))))

    def test_the_report_names_what_was_not_judged_and_why(self):
        out = suites.format_results(self.checks("yaba"))
        self.assertIn("NOT JUDGED play: a saved file reads back\n    reason: this build keeps nothing", out)
        self.assertNotIn("PASS play: a saved file reads back", out)
        self.assertTrue(out.endswith("13 checks, 0 failed, 5 not judged"), out)
        self.assertNotIn("not judged", suites.format_results([model.Check("x", True)]))

    def test_the_check_is_the_shared_report_one(self):
        self.assertTrue(issubclass(model.Check, report.Check))

    def test_a_core_without_disc_control_gets_the_first_disc_alone(self):
        given = []

        def session(bios, disc, drive, core=None):
            given.append(os.path.basename(disc))
            return suites.PlayRun()

        with mock.patch.object(host, "session", session):
            for core in (YABA_SO, "/x/mednafen_saturn_libretro.so"):
                suites.boot_play(b"", core)
        self.assertEqual(given, ["disc1.cue", "set.m3u"])


class ExitCodes(unittest.TestCase):
    def code(self, *checks):
        with tempfile.NamedTemporaryFile() as f, mock.patch.object(suites, "self_test", lambda *a, **k: list(checks)), \
                contextlib.redirect_stdout(io.StringIO()):
            return saturnrun.main(["--core", "yaba", "self-test", "--bios", f.name])

    def test_what_was_not_judged_does_not_fail_the_run_or_carry_it(self):
        judged, not_judged = model.Check("a", True), model.Check("b", False, na="why")
        self.assertEqual(self.code(judged, not_judged), 0)
        self.assertEqual(self.code(not_judged), 1)
        self.assertEqual(self.code(model.Check("a", False), not_judged), 1)


class BothCores(unittest.TestCase):
    def run_cli(self, argv, passes, env=None):
        seen = []

        def self_test(bios, fuzz, seed, calls, core):
            seen.append(core)
            return [model.Check("boot: entry", passes[core], "detail")]

        out = io.StringIO()
        with tempfile.NamedTemporaryFile() as f, mock.patch.object(suites, "self_test", self_test), contextlib.redirect_stdout(out), \
                mock.patch.dict(os.environ, {"SATURN_CORE": env} if env else {}, clear=True):
            code = saturnrun.main(argv + ["self-test", "--bios", f.name])
        return code, out.getvalue(), seen

    def test_both_runs_the_suite_on_each_and_says_which_failed(self):
        code, out, seen = self.run_cli(["--core", "both"], {"beetle": True, "yaba": False})
        self.assertEqual(seen, ["beetle", "yaba"])
        self.assertEqual(code, 1)
        self.assertIn("PASS [beetle] boot: entry", out)
        self.assertIn("FAIL [yaba] boot: entry", out)
        self.assertEqual(self.run_cli(["--core", "both"], {"beetle": True, "yaba": True})[0], 0)

    def test_the_suites_run_on_both_unless_a_core_is_named(self):
        everything = {"beetle": True, "yaba": True, None: True}
        self.assertEqual(self.run_cli([], everything)[2], ["beetle", "yaba"])
        self.assertEqual(self.run_cli([], everything, env="/y/b.so")[2], [None])     # SATURN_CORE names the one core to run

    def test_one_core_keeps_the_plain_names(self):
        code, out, seen = self.run_cli(["--core", "yaba"], {"yaba": True})
        self.assertEqual((code, seen), (0, ["yaba"]))
        self.assertIn("PASS boot: entry", out)


if __name__ == "__main__":
    unittest.main()
