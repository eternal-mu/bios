# SPDX-License-Identifier: MPL-2.0
import os
import re
import subprocess
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))


def deps(*bios):
    r = subprocess.run([os.path.join(ROOT, "build", "ci-deps.sh"), *bios], capture_output=True, text=True, cwd=ROOT, check=True)
    return r.stdout.split()


def package(arch):
    r = subprocess.run([os.path.join(ROOT, "build", "toolchains.sh"), arch, "--package"], capture_output=True, text=True, cwd=ROOT, check=True)
    return r.stdout.strip()


def jobs(workflow):
    """The text of each job in a workflow file, by name (a two-space-indented key under `jobs:`)."""
    with open(os.path.join(ROOT, ".github", "workflows", workflow)) as f:
        body = f.read().split("\njobs:\n", 1)[1]
    parts = re.split(r"(?m)^  ([\w-]+):\n", body)
    return dict(zip(parts[1::2], parts[2::2]))


class CiDepsTest(unittest.TestCase):
    def test_neogeo_needs_the_m68k_and_z80_toolchains(self):
        # the Neo Geo BIOS builds a 68000 image and the Z80 sm1 image
        got = deps("neogeo")
        self.assertIn(package("m68k"), got)
        self.assertIn(package("z80"), got)

    def test_all_bioses_include_the_extra_arches(self):
        self.assertIn(package("z80"), deps())

    def test_ps1_takes_its_compiler_from_the_pinned_installer(self):
        # Ubuntu 26.04 has no mipsel gcc and another major builds other bytes: apt only brings what the installer needs
        got = deps("ps1")
        self.assertIn("curl", got)
        self.assertFalse([p for p in got if p.startswith("gcc-")])
        with open(os.path.join(ROOT, "build", "install-mipsel-gcc.sh")) as f:
            pins = re.findall(r"(?m)^  (\S+\.deb) ([0-9a-f]{64})$", f.read())
        for part in ("gcc-12-mipsel-linux-gnu_", "cpp-12-mipsel-linux-gnu_", "binutils-mipsel-linux-gnu_"):
            self.assertTrue([n for n, _ in pins if n.startswith(part)], part)

    def gcc_of(self, version):
        """build/toolchains.sh mipsel against a stand-in toolchain whose compiler reports `version`."""
        with tempfile.TemporaryDirectory() as d:
            for tool in ("as", "ld", "objcopy", "nm", "gcc"):
                path = os.path.join(d, "x-" + tool)
                with open(path, "w") as f:
                    f.write("#!/bin/sh\necho %s\n" % version)
                os.chmod(path, 0o755)
            return subprocess.run([os.path.join(ROOT, "build", "toolchains.sh"), "mipsel"], capture_output=True, text=True,
                                  env={"PATH": "/usr/bin:/bin", "HOME": d, "BINUTILS_PREFIX": os.path.join(d, "x-")})

    def test_the_pinned_mipsel_gcc_major_is_accepted(self):
        r = self.gcc_of("12.4.0")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(r.stdout.strip().endswith("x-"))

    def test_another_mipsel_gcc_major_is_refused(self):
        r = self.gcc_of("13.3.0")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("build/install-mipsel-gcc.sh", r.stderr)

    def test_every_job_that_builds_ps1_installs_the_pinned_compiler(self):
        step = r"(?m)^      - name: [^\n]*\n(        if: [^\n]*\n)?        run: build/install-mipsel-gcc\.sh$"
        ci = jobs("ci.yml")
        self.assertRegex(ci["bios"], step)
        for text in (ci["dropin"], jobs("release.yml")["release"]):
            found = re.search(step, text)
            self.assertIsNotNone(found)
            self.assertLess(found.start(), text.find("release.py dist"))

    def test_the_tests_job_installs_every_program_the_tests_call(self):
        # the unit tests build BIOS images themselves and run ffmpeg: the same list and pinned installers as the other jobs, ahead of the run
        text = jobs("ci.yml")["tests"]
        run = text.index("./check.sh --tests-only")
        for part in (r"apt-get install [^\n]*\$\(build/ci-deps\.sh\)[^\n]*\bffmpeg\b", r"run: build/install-asl\.sh\n", r"run: build/install-mipsel-gcc\.sh\n"):
            found = re.search(part, text)
            self.assertIsNotNone(found, part)
            self.assertLess(found.start(), run, part)

    def test_the_tests_job_builds_the_emulator_cores_its_tests_boot(self):
        # a test whose pinned core is not built is skipped, not failed: the runner builds the cores, with the libraries the Saturn's second one draws with
        text = jobs("ci.yml")["tests"]
        run = text.index("./check.sh --tests-only")
        for part in (r"uses: actions/cache@\w+[^\n]*\n        with:\n          path: ~/\.cache/reliabios/emu\n",
                     r"apt-get install [^\n]*\blibgl-dev libegl1 libgl1-mesa-dri\b",
                     r"run: for b in a5200 a7800 ps1 saturn; do python3 -I tools/emuboot/emuboot\.py fetch \"\$b\" \|\| exit 1; done\n"):
            found = re.search(part, text)
            self.assertIsNotNone(found, part)
            self.assertLess(found.start(), run, part)

    def test_a_mipsel_toolchain_without_gcc_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            for tool in ("as", "ld", "objcopy", "nm"):
                path = os.path.join(d, "x-" + tool)
                with open(path, "w") as f:
                    f.write("#!/bin/sh\n")
                os.chmod(path, 0o755)
            r = subprocess.run([os.path.join(ROOT, "build", "toolchains.sh"), "mipsel"], capture_output=True, text=True,
                               env={"PATH": "/usr/bin:/bin", "HOME": d, "BINUTILS_PREFIX": os.path.join(d, "x-")})
        self.assertNotEqual(r.returncode, 0)


if __name__ == "__main__":
    unittest.main()
