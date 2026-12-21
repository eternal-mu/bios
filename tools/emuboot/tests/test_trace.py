# SPDX-License-Identifier: MPL-2.0
import os
import struct
import tempfile
import unittest
import zlib

from emuboot.trace import Probe, Snap, Spec, Trace, frame_digest, judge, write_png

PROBE = Probe(8, lambda r: r[0:2] == b"HO", lambda r: r[2:3] == b"P", lambda r: struct.unpack(">H", r[4:6])[0])


def blk(handoff=True, ok=False, ticks=0):
    return (b"HO" if handoff else b"\0\0") + (b"P" if ok else b"\0") + b"\0" + struct.pack(">H", ticks) + b"\0\0"


def healthy(frames=100):
    t = Trace("fake", frames_run=frames)
    for f in range(5, frames + 1, 5):
        up = f >= 20
        t.snaps.append(Snap(f, blk(up, f >= 30, max(0, f - 20)), "d%d" % f if f in (10, 100) else None))
    return t


def check(v, cid):
    return next(c for c in v.checks if c.id == cid)


class JudgeTest(unittest.TestCase):
    spec = Spec(frames=100, handoff_by=40)

    def test_healthy_run_passes(self):
        v = judge(healthy(), PROBE, self.spec)
        self.assertTrue(v.ok, v.to_json())
        self.assertEqual([c.id for c in v.checks], ["boot", "handoff", "pass", "alive", "stable"])

    def test_no_handoff_fails(self):
        t = Trace("fake", [Snap(f, blk(False)) for f in range(5, 101, 5)], 100)
        v = judge(t, PROBE, self.spec)
        self.assertFalse(check(v, "handoff").ok)
        self.assertFalse(check(v, "pass").ok)
        self.assertFalse(v.ok)

    def test_late_handoff_fails(self):
        t = Trace("fake", [Snap(f, blk(f >= 60, f >= 70, f)) for f in range(5, 101, 5)], 100)
        v = judge(t, PROBE, self.spec)
        self.assertFalse(check(v, "handoff").ok)
        self.assertIn("limit 40", check(v, "handoff").detail)

    def test_missing_pass_marker_fails(self):
        t = Trace("fake", [Snap(f, blk(f >= 20, False, max(0, f - 20))) for f in range(5, 101, 5)], 100)
        v = judge(t, PROBE, self.spec)
        self.assertTrue(check(v, "handoff").ok)
        self.assertFalse(check(v, "pass").ok)

    def test_frozen_cart_is_not_alive(self):
        t = Trace("fake", [Snap(f, blk(f >= 20, True, 7 if f >= 20 else 0)) for f in range(5, 101, 5)], 100)
        v = judge(t, PROBE, self.spec)
        self.assertFalse(check(v, "alive").ok)
        self.assertTrue(check(v, "stable").ok)

    def test_reset_loop_is_unstable(self):
        # the board resets: the hand-off is gone again at frame 60 and the counter starts over
        t = healthy()
        t.snaps = [Snap(s.frame, blk(False) if s.frame in (60, 65) else s.result) for s in t.snaps]
        v = judge(t, PROBE, self.spec)
        self.assertFalse(check(v, "stable").ok)
        self.assertIn("hand-off lost at frame 60", check(v, "stable").detail)

    def test_tick_counter_going_backwards_is_unstable(self):
        t = healthy()
        t.snaps[10] = Snap(t.snaps[10].frame, blk(True, True, 1))
        v = judge(t, PROBE, self.spec)
        self.assertIn("went backwards", check(v, "stable").detail)

    def test_emulator_reported_reset_is_unstable(self):
        t = healthy()
        t.resets = 2
        v = judge(t, PROBE, self.spec)
        self.assertFalse(check(v, "stable").ok)
        self.assertIn("2 machine reset", check(v, "stable").detail)

    def test_crash_or_short_run_fails_boot(self):
        t = healthy(60)
        t.crashed = "the core refused the content"
        v = judge(t, PROBE, self.spec)
        self.assertFalse(check(v, "boot").ok)
        self.assertIn("refused", check(v, "boot").detail)
        self.assertFalse(judge(healthy(60), PROBE, self.spec).ok)   # ran 60 of 100 frames

    def test_unreadable_result_block_fails_everything_but_does_not_raise(self):
        v = judge(Trace("fake", [Snap(5, b"")], 100), PROBE, self.spec)
        self.assertFalse(v.ok)

    def test_goldens(self):
        spec = Spec(100, 40, golden={10: "d10", 100: "d100"})
        v = judge(healthy(), PROBE, spec)
        self.assertTrue(v.ok)
        self.assertEqual(v.digests, {10: "d10", 100: "d100"})
        bad = judge(healthy(), PROBE, Spec(100, 40, golden={10: "other", 100: "d100"}))
        self.assertFalse(check(bad, "frame 10").ok)
        self.assertTrue(check(bad, "frame 100").ok)
        missing = judge(healthy(), PROBE, Spec(100, 40, golden={10: "missing", 55: "x"}))
        self.assertIn("no frame", check(missing, "frame 55").detail)

    def test_no_golden_means_no_frame_checks(self):
        self.assertFalse(any(c.id.startswith("frame") for c in judge(healthy(), PROBE, self.spec).checks))

    def test_json_is_stable(self):
        a, b = judge(healthy(), PROBE, self.spec).to_json(), judge(healthy(), PROBE, self.spec).to_json()
        self.assertEqual(a, b)


class FrameTest(unittest.TestCase):
    def test_digest_ignores_the_fourth_byte_and_sees_pixels(self):
        a = bytes([1, 2, 3, 255, 4, 5, 6, 255])
        b = bytes([1, 2, 3, 0, 4, 5, 6, 7])
        self.assertEqual(frame_digest(2, 1, a), frame_digest(2, 1, b))
        self.assertNotEqual(frame_digest(2, 1, a), frame_digest(2, 1, bytes([1, 2, 3, 255, 4, 5, 7, 255])))
        self.assertNotEqual(frame_digest(1, 2, a), frame_digest(2, 1, a))    # the size is part of it
        self.assertEqual(len(frame_digest(2, 1, a)), 16)

    def test_png_is_a_valid_small_png(self):
        px = bytes([0, 0, 255, 255] * 6)          # 3x2 red (B, G, R, A)
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "f.png")
            write_png(p, 3, 2, px)
            data = open(p, "rb").read()
        self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
        w, h = struct.unpack(">II", data[16:24])
        self.assertEqual((w, h), (3, 2))
        idat = data[data.index(b"IDAT") + 4:data.index(b"IEND") - 8]
        raw = zlib.decompress(idat)
        self.assertEqual(raw, (b"\0" + bytes([255, 0, 0]) * 3) * 2)


if __name__ == "__main__":
    unittest.main()
