# SPDX-License-Identifier: MPL-2.0
"""What the tests of the built image share: the image (built once a run), the two emulator cores, discs and probe programs. A test case runs on
the core its class names; a second class over the other core repeats it there. What a core cannot judge is skipped with the reason, so it never
counts as a pass. Skipped without the SH toolchain and an already built core (the tests never build one)."""
import atexit
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.join(ROOT, "testcarts", "saturn"))
import build_disc  # noqa: E402
from saturnrun import cores, host  # noqa: E402
from saturnrun.layout import L  # noqa: E402

DISC = os.path.join(ROOT, "testcarts", "saturn", "prebuilt", "saturn-test.iso")
NAMES = {"beetle": "Beetle Saturn", "yaba": "Yaba Sanshiro"}
_built = []


def core_file(name):
    """The built library of a core, or None."""
    try:
        return cores.built_path(name)
    except Exception:          # no cache layout on this machine: nothing to run on
        return None


def prefix():
    r = subprocess.run([os.path.join(ROOT, "build", "toolchains.sh"), "sh"], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else None


def compiler():
    """The pinned GCC (build/toolchains.sh), where prefix() found a toolchain."""
    return subprocess.run([os.path.join(ROOT, "build", "toolchains.sh"), "sh", "--cc"], capture_output=True, text=True, check=True).stdout.strip()


def image():
    if not _built:
        tmp = tempfile.TemporaryDirectory()
        atexit.register(tmp.cleanup)
        subprocess.run([os.path.join(HERE, "build.sh"), tmp.name], check=True, capture_output=True)
        with open(os.path.join(tmp.name, "saturn.bin"), "rb") as f:
            _built.append(f.read())
    return _built[0]


def build_program(tmp, disc, sources):
    """The test disc with a first-read program built from `sources` in tests/ on its initial program."""
    pre = prefix()
    objs = []
    for name in sources:
        obj = os.path.join(tmp, name + ".o")
        src = os.path.join(HERE, "tests", name)
        if name.endswith(".c"):
            asm = obj + ".s"
            subprocess.run([compiler(), "-m4-nofpu", "-mb", "-Os", "-ffreestanding", "-fno-builtin", "-fno-pic", "-fno-jump-tables",
                            "-fno-tree-loop-distribute-patterns", "-Wall", "-Werror", "-S", src, "-o", asm], check=True)
            src = asm
        subprocess.run([pre + "as", "-big", "-isa=sh2", src, "-o", obj], check=True)
        objs.append(obj)
    elf, raw = os.path.join(tmp, "p.elf"), os.path.join(tmp, "p.bin")
    subprocess.run([pre + "ld", "-z", "noexecstack", "--no-warn-rwx-segments", "-m", "shlelf_linux", "--oformat", "elf32-shbig-linux",
                    "-T", os.path.join(HERE, "tests", "link.ld"), "-o", elf] + objs, check=True)
    subprocess.run([pre + "objcopy", "-O", "binary", elf, raw], check=True)
    with open(raw, "rb") as f:
        return build_disc.build_image(disc[:L.IP_SIZE], f.read())


class Emulated(unittest.TestCase):
    core = "beetle"

    @classmethod
    def setUpClass(cls):
        if not (core_file(cls.core) and prefix()):
            raise unittest.SkipTest("needs the SH toolchain and a built %s core" % NAMES[cls.core])
        cls.bios = image()
        with open(DISC, "rb") as f:
            cls.disc = f.read()

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.tmp = d.name

    def not_judged(self, why):
        self.skipTest("not judged on %s: %s" % (NAMES[self.core], why))

    def needs_tray(self):
        if not cores.CORES[self.core].disc_control:
            self.not_judged(cores.NO_TRAY)

    def needs_saves(self):
        if not cores.keeps_saves(self.core, self.session(lambda m: m.lib.retro_get_memory_size(host.SAVE_RAM))):
            self.not_judged(cores.NO_SAVES)

    def session(self, drive, disc=None, home=None):
        return host.session(self.bios, disc, drive, core_file(self.core), home=home)

    def write_disc(self, data, name="disc"):
        """An image written out with its cue; returns the cue's path."""
        with open(os.path.join(self.tmp, name + ".iso"), "wb") as f:
            f.write(data)
        cue = os.path.join(self.tmp, name + ".cue")
        with open(cue, "w") as f:
            f.write(build_disc.cue(name + ".iso"))
        return cue

    def playlist(self, *cues):
        path = os.path.join(self.tmp, "set.m3u")
        with open(path, "w") as f:
            f.write("".join(os.path.basename(c) + "\n" for c in cues))
        return path

    def variant(self, offset, data):
        img = bytearray(self.disc)
        img[offset:offset + len(data)] = data
        return bytes(img)

    def program(self, sources):
        return build_program(self.tmp, self.disc, sources)
