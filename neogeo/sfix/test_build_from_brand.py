# SPDX-License-Identifier: MPL-2.0
"""A change under branding/ reaches the built images: the boot animation is generated from the brand source at build time, never copied.

Builds neogeo in temp copies of the repo's build inputs, with one brand fact changed in the copy, and compares the images."""
import os
import shutil
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BRAND = os.path.join("branding", "options", "src", "brand_core.py")


def toolchain():
    """neogeo/build.sh assembles the 68000 image (m68k) and the Z80 sm1 (z80): both toolchains are needed."""
    return all(subprocess.run([os.path.join(ROOT, "build", "toolchains.sh"), arch], capture_output=True).returncode == 0 for arch in ("m68k", "z80"))


def build(tmp, name, edit=None):
    """Copy build/, neogeo/ and the brand source to tmp/name, apply edit(text) -> text to the brand source, build; returns the out dir."""
    top = os.path.join(tmp, name)
    shutil.copytree(os.path.join(ROOT, "build"), os.path.join(top, "build"))
    shutil.copytree(os.path.join(ROOT, "neogeo"), os.path.join(top, "neogeo"), ignore=shutil.ignore_patterns("prebuilt", "__pycache__"))
    for d in (os.path.join("branding", "options", "src"), os.path.join("branding", "fonts")):
        shutil.copytree(os.path.join(ROOT, d), os.path.join(top, d), ignore=shutil.ignore_patterns("__pycache__", "*.html", "*.md", "test_*"))
    with open(os.path.join(ROOT, BRAND)) as f:
        text = f.read()
    if edit:
        new = edit(text)
        assert new != text, "the edit did not change the brand source"
        text = new
    with open(os.path.join(top, BRAND), "w") as f:
        f.write(text)
    out = os.path.join(tmp, name + "-out")
    subprocess.run([os.path.join(top, "neogeo", "build.sh"), out], check=True, capture_output=True)
    return out


def read(out, name):
    with open(os.path.join(out, name), "rb") as f:
        return f.read()


@unittest.skipUnless(toolchain(), "no m68k or z80 binutils (build/toolchains.sh m68k, z80)")
class BuiltFromBrand(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.base = build(cls.tmp, "base")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_a_brand_timing_changes_the_built_bios(self):
        out = build(self.tmp, "timing", lambda t: t.replace("WORD_STEP = 0.125", "WORD_STEP = 0.2"))
        self.assertNotEqual(read(out, "mvs.bin"), read(self.base, "mvs.bin"))

    def test_a_brand_kerning_change_changes_the_fix_rom_and_the_bios(self):
        out = build(self.tmp, "kerning", lambda t: t.replace("WORD_GAP = 1 ", "WORD_GAP = 0 "))
        self.assertNotEqual(read(out, "sfix.bin"), read(self.base, "sfix.bin"))
        self.assertNotEqual(read(out, "mvs.bin"), read(self.base, "mvs.bin"))

    def test_the_committed_prebuilt_images_are_the_build_of_the_brand_source(self):
        for n in ("sfix.bin", "mvs.bin", "aes.bin"):
            self.assertEqual(read(self.base, n), read(os.path.join(ROOT, "neogeo", "prebuilt"), n), n)


if __name__ == "__main__":
    unittest.main()
