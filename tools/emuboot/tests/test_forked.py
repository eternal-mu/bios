# SPDX-License-Identifier: MPL-2.0
"""A session in a forked child: the value comes back, and a child that fails or dies is reported, never silent."""
import os
import signal
import tempfile
import unittest

from emuboot.forked import HostError, isolated


class IsolatedTests(unittest.TestCase):
    def test_returns_the_childs_value(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(isolated(lambda: {"a": [1, 2]}, d), {"a": [1, 2]})

    def test_an_exception_in_the_child_is_raised_with_its_type(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(HostError, "ZeroDivisionError"):
                isolated(lambda: 1 / 0, d)

    def test_a_killed_child_names_the_signal(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(HostError, "signal %d" % signal.SIGKILL):
                isolated(lambda: os.kill(os.getpid(), signal.SIGKILL), d)

    def test_nothing_the_child_changes_reaches_the_parent(self):
        box = []
        with tempfile.TemporaryDirectory() as d:
            isolated(lambda: box.append(1), d)
        self.assertEqual(box, [])


if __name__ == "__main__":
    unittest.main()
