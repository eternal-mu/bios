# SPDX-License-Identifier: MPL-2.0
"""listen.py on synthetic recordings: right notes at the right times pass; a wrong pitch, a late or missing note, clipping and sound after the hand-off fail."""
import math
import unittest

from emuboot import listen

RATE = 32000
NOTES = [("sq1 B5", 0.0, 0.08, 987.77), ("sq2 E3", 0.0, 0.08, 164.81), ("sq1 D5", 0.6, 0.5, 587.33)]


def take(notes=NOTES, lead=0.3, total=2.5, amp=0.2, detune=0.0, after=0.0):
    out = [0.0] * int(total * RATE)
    for _, on, length, hz in notes:
        f = hz * 2 ** (detune / 1200)
        for i in range(int((lead + on) * RATE), int((lead + on + length) * RATE)):
            out[i] += amp if (f * i / RATE) % 1 < 0.5 else -amp
    for i in range(int(1.9 * RATE), int(2.3 * RATE)):
        out[i] += after * math.sin(2 * math.pi * 440 * i / RATE)
    return out


def failed(samples, quiet_from=1.7):
    return [name for name, ok, _ in listen.check(samples, RATE, NOTES, quiet_from=quiet_from) if not ok]


class Listen(unittest.TestCase):
    def test_the_right_notes_pass(self):
        self.assertEqual(failed(take()), [])
        self.assertAlmostEqual(listen.onset(take(), RATE), 0.3, delta=0.005)

    def test_a_cores_power_on_click_is_not_the_first_note(self):
        samples = take()
        for i in range(int(0.02 * RATE)):
            samples[i] = 0.3 * (1 - i / (0.02 * RATE))
        self.assertAlmostEqual(listen.onset(samples, RATE), 0.3, delta=0.005)
        self.assertEqual(failed(samples), [])

    def test_a_pitch_40_cents_off_fails(self):
        self.assertIn("sq1 D5", failed(take(detune=40)))
        self.assertEqual(failed(take(detune=20)), [])

    def test_a_late_note_fails(self):
        late = NOTES[:2] + [("sq1 D5", 0.75, 0.5, 587.33)]
        self.assertIn("sq1 D5", failed(take(late)))

    def test_a_note_that_was_already_sounding_fails(self):
        early = NOTES[:2] + [("sq1 D5", 0.3, 0.8, 587.33)]
        self.assertIn("sq1 D5", failed(take(early)))

    def test_clipping_silence_and_level_fail(self):
        self.assertIn("not clipped", failed(take(amp=0.6)))
        self.assertIn("silent after", failed(take(after=0.1)))
        self.assertIn("level", failed(take(amp=0.01)))
        self.assertIn("sound", failed([0.0] * RATE * 3))


if __name__ == "__main__":
    unittest.main()
