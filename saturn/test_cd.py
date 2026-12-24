# SPDX-License-Identifier: MPL-2.0
"""A sector read (cd.h) built on the host over a stand-in CD block: it waits for the sectors, not for the play-end flag, and no longer
than the drive's limit."""
import ctypes as C
import os
import shutil
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SECTORS = 16
LIMIT = 600          # CD_FRAMES


@unittest.skipUnless(shutil.which("cc"), "needs a host C compiler")
class ReadTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        so = os.path.join(cls.tmp.name, "cd.so")
        subprocess.run(["cc", "-w", "-O1", "-shared", "-fPIC", "-I", HERE, os.path.join(HERE, "tests", "cd_host.c"), "-o", so], check=True)
        cls.lib = C.CDLL(so)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def read(self, after, arrive=True, end_flag=True):
        """(cd_read's result, frames from the play command until it took the sectors or gave up, the bytes at the destination)."""
        frames = C.c_uint32()
        out = C.create_string_buffer(2048 * SECTORS)
        ok = self.lib.host_read(SECTORS, after, int(arrive), int(end_flag), C.byref(frames), out)
        return ok, frames.value, out.raw

    def check_read(self, after, end_flag):
        ok, frames, data = self.read(after, end_flag=end_flag)
        self.assertEqual(ok, 1)
        self.assertLessEqual(after, frames)
        self.assertLessEqual(frames, after + 2)
        self.assertEqual(data, b"\x5A" * len(data))

    def test_reads_when_the_play_end_flag_comes(self):
        self.check_read(30, end_flag=True)

    def test_reads_when_the_play_end_flag_never_comes(self):
        self.check_read(30, end_flag=False)

    def test_waits_for_sectors_that_arrive_late(self):
        self.check_read(500, end_flag=False)

    def test_gives_up_at_the_limit_when_the_sectors_never_arrive(self):
        for end_flag in (True, False):
            ok, frames, _ = self.read(30, arrive=False, end_flag=end_flag)
            self.assertEqual(ok, 0)
            self.assertLessEqual(LIMIT, frames, end_flag)
            self.assertLessEqual(frames, LIMIT + 32, end_flag)


if __name__ == "__main__":
    unittest.main()
