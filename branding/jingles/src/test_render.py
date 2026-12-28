# SPDX-License-Identifier: MPL-2.0
"""Jingles unit tests: python3 -m unittest discover -s branding/jingles/src -p 'test_*.py'"""
import glob, math, os, re, sys, unittest, wave
try:
    import numpy as np
except ImportError:   # the other optional-dependency tests skip the same way
    raise unittest.SkipTest("numpy missing")

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import measure  # noqa: E402
import render  # noqa: E402
import video  # noqa: E402

OPTIONS_SRCS = [os.path.join(HERE, "..", "..", "options", "src", n) for n in ("make_options.py", "brand_core.py")]  # the brand timings live in brand_core.py


class Beats(unittest.TestCase):
    def test_beats_match_the_grow_animation(self):
        src = "\n".join(open(p).read() for p in OPTIONS_SRCS)
        word_t = float(re.search(r"^WORD_T = ([\d.]+)", src, re.M).group(1))
        self.assertIn("(t - i*BAR_STAGGER) / BAR_GROW", src)  # retro: bar i starts at i*0.08 s, 0.3 s each
        self.assertIn("(t - WORD_T) / WORD_STEP", src)  # retro: 4 word steps of 0.125 s
        self.assertEqual([float(re.search(r"^%s = ([\d.]+)" % n, src, re.M).group(1)) for n in ("BAR_STAGGER", "BAR_GROW", "WORD_STEP")],
                         [0.08, 0.3, 0.125])
        self.assertIn("t0 = 0.1 + i*0.1", src)  # modern: bar i starts at 0.1 + i*0.1 s
        self.assertIn("(t0 + 0.55, w, LIN)", src)
        self.assertIn("wstart = 0.85", src)
        r, m = render.BEATS["retro"], render.BEATS["modern"]
        self.assertEqual([r[f"bar{i}"] for i in range(4)], [0.0, 0.08, 0.16, 0.24])
        self.assertEqual((r["word"], r["word_end"]), (word_t, word_t + 3 * 0.125))
        self.assertEqual([m[f"bar{i}"] for i in range(4)], [0.1, 0.2, 0.3, 0.4])
        self.assertEqual((m["word"], m["word_end"], m["settle"]), (0.85, 1.35, 0.95))

    def test_start_resolves_beats_and_offsets(self):
        self.assertAlmostEqual(render.at("word+0.125", "retro"), 0.725)
        self.assertAlmostEqual(render.at("bar2", "modern"), 0.3)
        self.assertEqual(render.at(0.5, "retro"), 0.5)
        with self.assertRaises(ValueError):
            render.at("chorus", "retro")


class Chips(unittest.TestCase):
    def test_pitch(self):
        self.assertAlmostEqual(render.hz("A4"), 440.0)
        self.assertAlmostEqual(render.hz("Eb4"), render.hz("D#4"))

    def test_dividers(self):
        self.assertEqual(render.sn_period(440), 254)  # 3579545 / (32 * 440) = 254.2
        self.assertEqual(render.ssg_period(440), 284)  # 8e6 / (64 * 440) = 284.1
        fnum, block = render.fm_fnum(440)
        self.assertTrue(fnum < 2048)
        self.assertAlmostEqual(render.chip_hz(440, "ym2610", "fm1"), 440, delta=0.5)
        with self.assertRaises(ValueError):
            render.sn_period(100)  # below the SN76489's ~109 Hz floor

    def test_attenuation_steps(self):
        self.assertEqual(render.atten_db(1), 0)
        self.assertEqual(render.atten_db(0.5), 3)  # -6 dB = 3 steps of 2 dB
        self.assertEqual(render.atten_db(0), 15)


class Scores(unittest.TestCase):
    def test_converge_is_the_only_jingle(self):
        self.assertEqual(render.names(), ["converge"])
        for n in render.names():
            self.assertEqual(render.validate(render.load(n), n), [], n)

    def test_validate_catches_a_channel_playing_two_notes(self):
        s = render.load("converge")
        s["retro"].append({"voice": "sq1", "pitch": "C5", "start": 0.1, "len": 0.2, "level": 0.5})
        self.assertTrue(any("overlaps" in p for p in render.validate(s)))

    def test_validate_catches_length_and_range(self):
        s = render.load("converge")
        s["length"]["modern"] = 3.0
        s["retro"].append({"voice": "sq3", "pitch": "G2", "start": 1.7, "len": 0.05, "level": 0.5})
        bad = render.validate(s)
        self.assertTrue(any("outside 1.5-2.5" in p for p in bad))
        self.assertTrue(any("SN76489 range" in p for p in bad))


    def test_chime_is_gone(self):
        for p in ("README.md", "index.html", os.path.join("src", "check_page.cjs")):
            with open(os.path.join(render.ROOT, p)) as f:
                self.assertNotIn("chime", f.read().lower(), p)
        self.assertEqual(glob.glob(os.path.join(render.AUDIO, "chime-*")), [])

    def test_modern_has_no_sweep(self):
        """No noise, filter sweep or riser in the modern voicing: only pitched pad, bell and pluck notes, no glide."""
        self.assertEqual(render.MODERN, ("pad", "bell", "pluck"))
        for n in render.names():
            for e in render.load(n)["modern"]:
                self.assertIn(e["voice"], ("pad", "bell", "pluck"), n)
                self.assertNotIn("cutoff", e, n)
                self.assertNotIn("glide", e, n)

    def test_final_chords_are_open(self):
        """Notes still sounding at the end: no seconds (or ninths) between any two in the top octave (C5 up)."""
        for n in render.names():
            evs = render.load(n)["modern"]
            last = max(render.at(e["start"], "modern") + e["len"] for e in evs)
            end = [e for e in evs if render.at(e["start"], "modern") + e["len"] >= last - 0.2]
            midi = sorted({round(12 * math.log2(render.hz(e["pitch"]) / 440)) + 69 for e in end})
            top = [m for m in midi if m >= 72]
            for a in top:
                for b in top:
                    if a < b:
                        self.assertNotIn((b - a) % 12, (1, 2), f"{n}: {midi}")


class Renders(unittest.TestCase):
    def test_retro_normalized_to_minus_3_dbfs_without_clipping(self):
        for kind in ("ym2610", "sn76489"):
            x = render.master(render.render(render.load("converge"), kind), kind)
            self.assertAlmostEqual(20 * np.log10(np.abs(x).max()), -3.0, places=3)
            self.assertLess(np.abs(x).max(), 1.0)

    def test_sn76489_render_drops_the_fm(self):
        s = render.load("converge")
        self.assertFalse(np.allclose(render.render(s, "ym2610"), render.render(s, "sn76489")))

    def test_committed_audio_matches_the_scores(self):
        for n in render.names():
            for k in ("ym2610", "sn76489", "modern"):
                self.assertTrue(os.path.exists(os.path.join(render.AUDIO, f"{n}-{k}.ogg")), f"{n}-{k}.ogg")
        for p in glob.glob(os.path.join(render.AUDIO, "*.wav")):  # local renders, when present
            with wave.open(p) as w:
                self.assertEqual((w.getframerate(), w.getnchannels(), w.getsampwidth()), (48000, 1, 2))
                x = np.frombuffer(w.readframes(w.getnframes()), "<i2") / 32768
                if p.endswith("-modern.wav"):
                    self.assertLessEqual(measure.true_peak_db(x), -6.0, p)
                else:
                    self.assertAlmostEqual(20 * np.log10(np.abs(x).max()), -3.0, delta=0.01)


END_CENTROID_MAX = 560.0  # Hz, last 500 ms; before the rework 456-614 Hz with the tail chopped, after 433-494 Hz


class Modern(unittest.TestCase):
    """The modern voicing: soft, warm, and its tail fully decayed before the file ends."""
    @classmethod
    def setUpClass(cls):
        cls.x = {n: render.master(render.render(render.load(n), "modern"), "modern") for n in render.names()}

    def test_true_peak_at_most_minus_6_dbfs(self):
        for n, x in self.x.items():
            self.assertLessEqual(measure.true_peak_db(x), -6.0, n)

    def test_loudness_is_the_target_or_capped_by_true_peak(self):
        for n, x in self.x.items():
            l, tp = measure.lufs(x), measure.true_peak_db(x)
            capped = abs(tp - render.TRUE_PEAK_MAX) < 0.05 and l < render.LUFS_TARGET
            self.assertTrue(capped or abs(l - render.LUFS_TARGET) < 0.1, f"{n}: {l:.2f} LUFS, {tp:.2f} dBTP")
            self.assertGreater(l, -20.0, n)

    def test_last_50_ms_below_minus_60_dbfs(self):
        for n, x in self.x.items():
            self.assertLess(measure.tail_db(x, 0.05), -60.0, n)

    def test_end_is_warm(self):
        for n, x in self.x.items():
            self.assertLess(measure.centroid_hz(x[-int(0.5 * render.SR):]), END_CENTROID_MAX, n)

    def test_fits_the_modern_video(self):
        for n, x in self.x.items():
            self.assertLessEqual(len(x) / render.SR, video.DUR["modern"], n)

    def test_no_clicks_in_the_mix(self):
        # a step shows as a second-difference spike; the soft voices stay under 0.03 (the old renders reached 0.11)
        for n, x in self.x.items():
            self.assertLess(np.abs(np.diff(x, 2)).max(), 0.03, n)

    def test_notes_start_and_end_at_zero(self):
        e = {"len": 0.3, "level": 1.0}
        for v in ("pad", "bell", "pluck"):
            f = render.hz("A5")
            s = render.soft_note(f, int(0.3 * render.SR), e, v)
            self.assertLess(abs(s[0]), 1e-3, v)
            self.assertLess(abs(s[-1]), 1e-4, v)
            edge, body = int(0.001 * render.SR), np.abs(np.diff(s)).max()
            self.assertLess(np.abs(np.diff(s[:edge])).max(), 0.25 * body, v)  # the attack ramps, no step
            self.assertLess(np.abs(np.diff(s[-edge:])).max(), 1e-4, v)

    def test_a_cut_tail_is_refused(self):
        s = render.load("converge")
        s["modern"].append({"voice": "pad", "pitch": "C4", "start": 2.0, "len": 0.4, "level": 0.3})
        with self.assertRaises(ValueError):
            render.render(s, "modern")


class Smil(unittest.TestCase):
    SVG = ('<svg><g opacity="1"><animate attributeName="opacity" dur="3s" repeatCount="indefinite" calcMode="spline" '
           'keyTimes="0;0.5;1" values="0;1;1" keySplines="0 0 1 1;0 0 1 1"/><rect width="0" height="4">'
           '<animate attributeName="width" dur="3s" repeatCount="indefinite" calcMode="spline" keyTimes="0;0.5;1" '
           'values="0;10;10" keySplines="0 0 1 1;0 0 1 1"/></rect></g></svg>')

    def test_freezes_values_onto_parents(self):
        s = video.sample_smil(self.SVG, 0.75)
        self.assertNotIn("<animate", s)
        self.assertIn('opacity="0.5000"', s)
        self.assertIn('width="5.0000"', s)

    def test_loops_with_the_cycle(self):
        self.assertIn('width="5.0000"', video.sample_smil(self.SVG, 3.75))

    def test_spline_endpoints(self):
        self.assertAlmostEqual(video.bezier_y(0.05, 0.7, 0.1, 1, 0), 0, places=6)
        self.assertAlmostEqual(video.bezier_y(0.05, 0.7, 0.1, 1, 1), 1, places=6)


class SynthWithoutNumpy(unittest.TestCase):
    def test_every_modern_note_is_the_one_render_plays(self):
        import synth
        from score import hz, load
        for e in load("converge")["modern"]:
            f, n = hz(e["pitch"], e.get("cents", 0)), int(round(e["len"] * render.SR))
            got = np.array(synth.note(f, n, e, e["voice"], render.SR))
            want = render.soft_note(f, n, e, e["voice"])
            self.assertEqual(len(got), len(want))
            self.assertLess(np.abs(got - want).max(), 1e-9, e)

if __name__ == "__main__":
    unittest.main()
