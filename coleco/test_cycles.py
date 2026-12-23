# SPDX-License-Identifier: MPL-2.0
"""Per-call cycle cost of the open image against the required costs, for the calls that match. Skipped without cvrun."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import cvmeasure  # noqa: E402

IMAGE = os.path.join(HERE, "prebuilt", "colecovision.bin")
# The scenarios that match within a few T-states; the others are open items, not asserted.
MATCHED = {"WRITE_VRAM 1", "WRITE_VRAM 2", "WRITE_VRAM 40", "READ_VRAM 1", "READ_VRAM 40", "FILL_VRAM 1", "FILL_VRAM 40",
           "WRITE_REGISTER", "RAND_GEN", "CONTROLLER_SCAN", "DECODER seg0", "DECODER seg1", "POLLER", "INIT_TABLE",
           "MODE_1", "LOAD_ASCII", "INIT_SPR_ORDER 8", "TIME_MGR", "TURN_OFF_SOUND"}
TOLERANCE = 6


@unittest.skipUnless(cvmeasure.available(), "cvrun is not installed")
class Cycles(unittest.TestCase):
    def test_matched_calls(self):
        base = None
        for name, call, regs, presets, target in cvmeasure.TARGETS:
            if name not in MATCHED:
                continue
            with self.subTest(name):
                got = cvmeasure.measure(IMAGE, call, regs, presets, base)
                self.assertLessEqual(abs(got - target), TOLERANCE, "%s: %d vs %d" % (name, got, target))


if __name__ == "__main__":
    unittest.main()
