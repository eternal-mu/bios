# SPDX-License-Identifier: MPL-2.0
import os
import shutil
import struct
import tempfile
import unittest

from emuboot import gallery, neogeo, provision


class Pure(unittest.TestCase):
    def test_scale_factor_is_an_integer_that_stays_at_or_under_720(self):
        self.assertEqual(gallery.scale_factor(224), 3)
        self.assertEqual(gallery.scale_factor(102), 7)
        self.assertEqual(gallery.scale_factor(240), 3)
        self.assertEqual(gallery.scale_factor(2000), 1)

    def test_peak_and_signal(self):
        with tempfile.TemporaryDirectory() as t:
            quiet, loud = os.path.join(t, "q.raw"), os.path.join(t, "l.raw")
            with open(quiet, "wb") as f:
                f.write(struct.pack("<4h", 0, 3, -5, 0))
            with open(loud, "wb") as f:
                f.write(b"\0" * 44 + struct.pack("<3h", 0, -9000, 100))
            self.assertEqual(gallery.peak(quiet), 5)
            self.assertFalse(gallery.has_signal(quiet))
            self.assertEqual(gallery.peak(loud, 44), 9000)
            self.assertTrue(gallery.has_signal(loud, 44))

    def test_page_lists_clips_notes_and_hides_identical_ones(self):
        clips = [gallery.Clip("lynx", "Atari Lynx", "lynx", "1.0.0", skipped="no boot screen: nothing drawn"),
                 gallery.Clip("a5200", "Atari 5200", "a5200", "1.0.1", seconds=3.04, has_audio_signal=False),
                 gallery.Clip("neogeo-mvs-us", "Neo Geo MVS, USA", "neogeo", "1.0.10", skipped="identical to neogeo-mvs-eu"),
                 gallery.Clip("neogeo-mvs-eu", "Neo Geo MVS, Europe", "neogeo", "1.0.10", seconds=1.7, has_audio_signal=True)]
        html = gallery.page(clips, "abc1234", "2026-12-13")
        self.assertIn("abc1234", html)
        self.assertIn("2026-12-13", html)
        self.assertIn('<video controls loop preload="metadata" poster="a5200.png" src="a5200.mp4">', html)
        self.assertIn("BIOS 1.0.1 &middot; 3.0 s &middot; no sound in this boot", html)
        self.assertIn("BIOS 1.0.10 &middot; 1.7 s</p>", html)
        self.assertIn("no boot screen: nothing drawn", html)
        self.assertNotIn("neogeo-mvs-us.mp4", html)
        self.assertIn("Neo Geo MVS, USA (identical to neogeo-mvs-eu)", html)
        self.assertNotIn("http", html.replace("http-equiv", ""))     # one static file, no external assets

    def test_clip_limit_ignores_the_probe_run_length_when_the_pass_marker_is_readable(self):
        # A boot screen longer than the check's run length (Coleco holds 770 frames) still records to its hand-off.
        self.assertEqual(gallery.clip_limit(60.0, 30.0, True, 3.0), 1800)
        self.assertEqual(gallery.clip_limit(60.0, 1.0, True, 3.0), 60)
        self.assertEqual(gallery.clip_limit(60.0, 30.0, False, 3.0), 180)

    def test_the_still_is_the_first_picture_that_holds_before_the_cart_takes_over(self):
        keys = ["off"] * 30 + ["a", "b", "c"] + ["done"] * 25 + ["cart"] * 100
        self.assertEqual(keys[gallery.still_index(keys, {"off"}, takeover=True)], "done")

    def test_a_long_flat_stretch_is_not_a_picture(self):
        keys = ["ground"] * 200 + ["done"] * 30
        self.assertEqual(keys[gallery.still_index(keys, {"ground"}, takeover=True)], "done")

    def test_with_nothing_after_it_the_still_is_the_last_picture(self):
        keys = ["off"] * 5 + ["memory test"] * 100 + ["ready"] * 8 + ["cursor"] * 8 + ["off"]
        self.assertEqual(keys[gallery.still_index(keys, {"off"}, takeover=False)], "cursor")

    def test_the_still_falls_back_to_the_last_picture_then_the_last_frame(self):
        self.assertEqual(gallery.still_index(["a", "b", "c"], set(), takeover=True), 2)
        self.assertEqual(gallery.still_index(["off", "off"], {"off"}, takeover=True), 1)

    def test_every_system_with_a_boot_screen_is_planned(self):
        plans, skipped = gallery.libretro_plans(gallery.runner.root_dir(), None)
        names = [n for n, _ in plans] + list(gallery.HOSTS)
        for n in ("a5200", "a7800", "coleco", "fds", "ps1", "saturn", "intv"):
            self.assertIn(n, names)
        self.assertEqual(len(names), len(set(names)))
        self.assertNotIn("intv", [c.name for c in skipped])

    def test_only_selects_the_new_systems(self):
        self.assertTrue(gallery.wanted("ps1", None))
        self.assertTrue(gallery.wanted("ps1", ["ps1", "lynx"]))
        self.assertFalse(gallery.wanted("ps1", ["saturn"]))

    def test_a_film_of_dark_ground_only_is_lit_only_at_the_low_threshold(self):
        film = gallery.Film()
        film.add(2, 1, bytes((10, 17, 7, 255)) * 2)
        self.assertTrue(film.lit())
        self.assertFalse(film.lit(over=0x40))

    def test_page_escapes_text(self):
        html = gallery.page([gallery.Clip("x", "<b>", "x", "1", skipped="a & b")], "c", "d")
        self.assertIn("&lt;b&gt;", html)
        self.assertIn("a &amp; b", html)


def core_cached(name: str) -> bool:
    pin = provision.pins()[name]
    return os.path.isfile(os.path.join(provision.core_dir(name, pin), os.path.basename(pin["artifact"])))


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe") and core_cached("a5200"), "needs ffmpeg and the cached a5200 core (emuboot.py fetch a5200)")
class NeoCart(unittest.TestCase):
    def test_the_system_draws_its_screen_and_the_cart_has_a_sound_program(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
        with open(os.path.join(root, neogeo.CART), "rb") as f:
            raw = f.read()
        cart = gallery.neo_cart(root)
        self.assertEqual(neogeo.eyecatch_flag(cart), 0)
        # the test cart's two-instruction M ROM never enables the interrupt, so a first boot would record silence
        self.assertEqual(cart, neogeo.with_parked_m1(neogeo.with_eyecatch_flag(raw, 0)))


class Smoke(unittest.TestCase):
    def test_records_one_system_for_a_second_with_video_and_audio(self):
        with tempfile.TemporaryDirectory() as out:
            clips = gallery.run(gallery.runner.root_dir(), out, ["a5200"], max_seconds=1.0, log=lambda *a: None)
            self.assertEqual([c.name for c in clips], ["a5200"])
            self.assertEqual(clips[0].skipped, "")
            info = gallery.probe_streams(os.path.join(out, "a5200.mp4"))
            self.assertEqual((info["video"], info["audio"]), (1, 1))
            self.assertAlmostEqual(info["duration"], 1.0, delta=0.2)
            self.assertTrue(os.path.getsize(os.path.join(out, "a5200.png")) > 0)
            with open(os.path.join(out, "index.html")) as f:
                self.assertIn("a5200.mp4", f.read())


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe") and core_cached("beetle_psx"), "needs ffmpeg and the cached Beetle PSX core")
class HostSmoke(unittest.TestCase):
    def test_records_a_system_with_an_empty_drive(self):
        with tempfile.TemporaryDirectory() as out:
            clips = gallery.run(gallery.runner.root_dir(), out, ["ps1"], max_seconds=2.0, log=lambda *a: None)
            self.assertEqual([(c.name, c.skipped) for c in clips], [("ps1", "")])
            self.assertTrue(os.path.getsize(os.path.join(out, "ps1.png")) > 0)


if __name__ == "__main__":
    unittest.main()
