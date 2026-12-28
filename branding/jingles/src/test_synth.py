# SPDX-License-Identifier: MPL-2.0
"""The modern voicing as samples (synth.py): the standard library only, so a BIOS build needs nothing more. test_render.py holds its notes to render.py's."""
import math
import unittest

import synth

RATE = 22050


def amplitude(samples, rate, at, length, f):
    seg = samples[int(at * rate):int((at + length) * rate)]
    c = sum(v * math.cos(2 * math.pi * f * i / rate) for i, v in enumerate(seg))
    s = sum(v * math.sin(2 * math.pi * f * i / rate) for i, v in enumerate(seg))
    return 2 * math.hypot(c, s) / len(seg) / 32768


class Modern(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pcm = synth.modern(RATE, 1.32)

    def test_it_is_as_long_as_asked_and_ends_in_silence(self):
        self.assertEqual(len(self.pcm), int(round(1.32 * RATE)))
        self.assertEqual(self.pcm[-1], 0)
        self.assertLess(max(map(abs, self.pcm[-int(0.01 * RATE):])), 600)

    def test_it_peaks_at_the_level_of_the_other_systems_without_clipping(self):
        self.assertAlmostEqual(max(map(abs, self.pcm)) / 32768, synth.PEAK, delta=0.01)

    def test_both_lines_sound_at_their_times(self):
        from score import hz
        for voice, pitch, start, _ in synth.lines():
            self.assertGreater(amplitude(self.pcm, RATE, start + 0.008, 0.06, hz(pitch)), 0.01, (voice, pitch))

    def test_the_lines_are_the_falling_and_the_climbing_one_on_the_beats(self):
        for voice, want in (("sq1", "B5 A5 F#5 E5 D5"), ("sq2", "E3 F#3 A3 B3 D4")):
            got = [(p, round(s * 60)) for v, p, s, _ in synth.lines() if v == voice]
            self.assertEqual(got, list(zip(want.split(), (0, 5, 10, 14, 36))))


if __name__ == "__main__":
    unittest.main()
