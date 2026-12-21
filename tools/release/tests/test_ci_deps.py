# SPDX-License-Identifier: MPL-2.0
import os
import subprocess
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))


def deps(*bios):
    r = subprocess.run([os.path.join(ROOT, "build", "ci-deps.sh"), *bios], capture_output=True, text=True, cwd=ROOT, check=True)
    return r.stdout.split()


def package(arch):
    r = subprocess.run([os.path.join(ROOT, "build", "toolchains.sh"), arch, "--package"], capture_output=True, text=True, cwd=ROOT, check=True)
    return r.stdout.strip()


class CiDepsTest(unittest.TestCase):
    def test_neogeo_needs_the_m68k_and_z80_toolchains(self):
        # the Neo Geo BIOS builds a 68000 image and the Z80 sm1 image
        got = deps("neogeo")
        self.assertIn(package("m68k"), got)
        self.assertIn(package("z80"), got)

    def test_all_bioses_include_the_extra_arches(self):
        self.assertIn(package("z80"), deps())


if __name__ == "__main__":
    unittest.main()
