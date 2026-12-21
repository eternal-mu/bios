# SPDX-License-Identifier: MPL-2.0
import importlib.util
import json
import os
import shutil
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("manifest_mod", os.path.join(HERE, "..", "manifest.py"))
manifest = importlib.util.module_from_spec(spec)
spec.loader.exec_module(manifest)

BIOS_TOML = """[bios]
name = "demo"
arch = "m68k"
licence = "MPL-2.0"
version = "0.3.1"
sources = ["demo/a.S"]
[[image]]
file = "demo.bin"
system = "demo"
region = "eu"
"""


class ManifestTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.dir = os.path.join(self.root, "demo")
        os.makedirs(os.path.join(self.dir, "prebuilt"))
        open(os.path.join(self.dir, "bios.toml"), "w").write(BIOS_TOML)
        open(os.path.join(self.dir, "a.S"), "w").write("nop\n")
        open(os.path.join(self.dir, "prebuilt", "demo.bin"), "wb").write(b"\xff" * 16)

    def tearDown(self):
        shutil.rmtree(self.root)

    def test_round_trip(self):
        out = os.path.join(self.dir, "manifest.json")
        self.assertEqual(manifest.main(["generate", self.dir]), 0)
        m = json.load(open(out))
        self.assertEqual(manifest.validate(m), [])
        self.assertEqual(m["version"], "0.3.1")
        img = m["images"][0]
        self.assertEqual(img["size"], 16)
        self.assertEqual(len(img["sha256"]), 64)
        self.assertEqual(manifest.main(["check", self.dir]), 0)

    def test_stale_manifest_fails(self):
        manifest.main(["generate", self.dir])
        open(os.path.join(self.dir, "prebuilt", "demo.bin"), "wb").write(b"\x00" * 16)
        self.assertEqual(manifest.main(["check", self.dir]), 1)

    def test_missing_manifest_fails(self):
        self.assertEqual(manifest.main(["check", self.dir]), 1)

    def test_missing_image_raises(self):
        os.remove(os.path.join(self.dir, "prebuilt", "demo.bin"))
        with self.assertRaises(FileNotFoundError):
            manifest.main(["generate", self.dir])

    def test_validate_flags_bad_fields(self):
        self.assertTrue(manifest.validate({"schema_version": 1, "images": [{"file": "x", "sha256": "abc", "size": 0}]}))

    def test_sources_digest_is_content_not_git(self):
        # A manifest must not go stale when its own commit lands: it records a digest of the source files, not a commit.
        open(os.path.join(self.dir, "a.S"), "w").write("nop\n")
        m1 = manifest.build_manifest(self.root, self.dir)
        self.assertEqual(len(m1["sources_sha256"]), 64)
        self.assertNotIn("source_commit", m1)
        self.assertEqual(m1["images"][0]["sources_sha256"], m1["sources_sha256"])
        self.assertEqual(manifest.build_manifest(self.root, self.dir)["sources_sha256"], m1["sources_sha256"])
        open(os.path.join(self.dir, "a.S"), "w").write("rts\n")
        self.assertNotEqual(manifest.build_manifest(self.root, self.dir)["sources_sha256"], m1["sources_sha256"])

    def test_committed_neogeo_manifest_is_valid(self):
        path = os.path.join(HERE, "..", "..", "..", "neogeo", "manifest.json")
        self.assertEqual(manifest.validate(json.load(open(path))), [])

    def test_an_image_built_from_the_pixel_font_lists_its_licence(self):
        font = BIOS_TOML.replace('sources = ["demo/a.S"]', 'sources = ["demo/a.S", "branding/fonts/PressStart2P-Regular.ttf"]')
        os.makedirs(os.path.join(self.root, "branding", "fonts"))
        open(os.path.join(self.root, "branding", "fonts", "PressStart2P-Regular.ttf"), "wb").write(b"ttf")
        open(os.path.join(self.dir, "bios.toml"), "w").write(font)
        self.assertEqual(manifest.main(["generate", self.dir]), 1)
        open(os.path.join(self.dir, "bios.toml"), "w").write(font.replace('"MPL-2.0"', '"MPL-2.0 AND OFL-1.1"'))
        self.assertEqual(manifest.main(["generate", self.dir]), 0)
        m = json.load(open(os.path.join(self.dir, "manifest.json")))
        self.assertEqual(m["images"][0]["licence"], "MPL-2.0 AND OFL-1.1")


    def test_version_is_required_and_must_be_semver(self):
        for bad in ("", 'version = "1.0"\n', 'version = 1\n'):
            open(os.path.join(self.dir, "bios.toml"), "w").write(BIOS_TOML.replace('version = "0.3.1"\n', bad))
            self.assertEqual(manifest.main(["generate", self.dir]), 1, bad)
        self.assertFalse(os.path.exists(os.path.join(self.dir, "manifest.json")))

    def test_version_change_makes_the_manifest_stale(self):
        manifest.main(["generate", self.dir])
        open(os.path.join(self.dir, "bios.toml"), "w").write(BIOS_TOML.replace("0.3.1", "0.3.2"))
        self.assertEqual(manifest.main(["check", self.dir]), 1)


if __name__ == "__main__":
    unittest.main()
