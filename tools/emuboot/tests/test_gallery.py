# SPDX-License-Identifier: MPL-2.0
import os
import shutil
import struct
import tempfile
import unittest

from emuboot import gallery, provision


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

    def test_page_escapes_text(self):
        html = gallery.page([gallery.Clip("x", "<b>", "x", "1", skipped="a & b")], "c", "d")
        self.assertIn("&lt;b&gt;", html)
        self.assertIn("a &amp; b", html)


def core_cached(name: str) -> bool:
    pin = provision.pins()[name]
    return os.path.isfile(os.path.join(provision.core_dir(name, pin), os.path.basename(pin["artifact"])))


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe") and core_cached("a5200"), "needs ffmpeg and the cached a5200 core (emuboot.py fetch a5200)")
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


if __name__ == "__main__":
    unittest.main()
