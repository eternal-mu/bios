# SPDX-License-Identifier: MPL-2.0
"""The retro wordmark is kerned: every adjacent letter pair has the same gap between its ink. Standard library only
(python3 -m unittest discover -s branding/options/src -p 'test_*.py')."""
import os, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import brand_core as m  # noqa: E402


def empty_runs(cols):
    """Widths of the runs of blank columns strictly inside the ink."""
    on = [i for i, v in enumerate(cols) if v]
    runs, n = [], 0
    for c in cols[on[0]:on[-1] + 1]:
        if c:
            if n: runs.append(n)
            n = 0
        else:
            n += 1
    return runs


class Wordmark(unittest.TestCase):
    def test_every_pair_has_the_same_gap_in_the_rows(self):
        rows = m.word_rows()
        cols = [any(r[x] == "X" for r in rows) for x in range(len(rows[0]))]
        self.assertEqual(empty_runs(cols), [m.WORD_GAP] * (len(m.WORD) - 1))   # none inside a letter, one per pair

    def test_layout_matches_the_rows(self):
        rows = m.word_rows()
        for ch, x0, x1 in m.word_layout():
            a, z = m.ink_cols(m.FONT[ch])
            for r in range(7):
                self.assertEqual(rows[r][x0:x1 + 1], m.FONT[ch][r][a:z + 1], ch)

    def test_letters_advance_by_their_ink_not_the_cell(self):
        w = {ch: x1 - x0 + 1 for ch, x0, x1 in m.word_layout()}
        self.assertEqual((w["l"], w["i"], w["I"], w["B"]), (6, 6, 6, 7))
        self.assertEqual(len(m.word_rows()[0]), sum(w.values()) + m.WORD_GAP * (len(m.WORD) - 1))

    def test_the_font_fits_an_8x8_tile_at_1_to_1(self):
        self.assertLessEqual(m.CAP, 7)
        self.assertEqual(len(m.word_rows()), m.CAP)
        for ch in (chr(c) for c in range(0x20, 0x7F)):
            self.assertEqual((len(m.FONT[ch]), {len(r) for r in m.FONT[ch]}), (8, {8}), ch)

    def test_the_font_file_is_the_pinned_one(self):
        import hashlib
        with open(m.FONT_FILE, "rb") as f:
            self.assertEqual(hashlib.sha256(f.read()).hexdigest(), m.FONT_SHA256)


class Frames(unittest.TestCase):
    def test_the_default_is_60_fps_and_unchanged(self):
        self.assertEqual(m.FPS, 60)
        for sec in ("0", "0.1", "0.6", "0.725", "0.975", "1"):
            self.assertEqual(m.beat_frame(sec), m.beat_frame(sec, 60), sec)
        self.assertEqual([m.beat_frame(m.WORD_T + k * m.WORD_STEP) for k in range(4)], [m.beat_frame(m.WORD_T + k * m.WORD_STEP, 60) for k in range(4)])
        self.assertEqual([m.word_step_frame(f) for f in range(70)], [m.word_step_frame(f, 60) for f in range(70)])

    def test_the_60_fps_beats_are_pinned(self):
        self.assertEqual(m.beat_frame("0.975"), 59)   # the last change of the animation, frame 59 at 60 Hz
        self.assertEqual(m.beat_frame("0.725"), 44)   # a beat between two frames lands on the next

    def test_50_fps_beats(self):
        self.assertEqual(m.beat_frame("0.975", 50), 49)   # the last change, frame 49 at 50 Hz
        self.assertEqual(m.beat_frame("0.5", 50), 25)     # on an edge
        self.assertEqual(m.beat_frame("0.51", 50), 26)    # between two: the next one

    def test_word_steps_at_50_fps_are_in_order_and_end_on_the_last_step(self):
        steps = [m.word_step_frame(f, 50) for f in range(60)]
        self.assertEqual(steps, sorted(steps))
        self.assertEqual((steps[0], steps[-1]), (-1, 3))
        self.assertEqual(steps.index(3), m.beat_frame(m.WORD_T + 3 * m.WORD_STEP, 50))


if __name__ == "__main__":
    unittest.main()
