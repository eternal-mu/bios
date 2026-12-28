# SPDX-License-Identifier: MPL-2.0
import hashlib
import importlib.util
import os
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("nobios_mod", os.path.join(HERE, "..", "nobios.py"))
nb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(nb)

TOML = '[bios]\nname = "x"\n[[image]]\nfile = "a.bin"\n'


class GuardTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.files = []

    def tearDown(self):
        self.tmp.cleanup()

    def put(self, path, data):
        full = os.path.join(self.root, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "wb") as f:
            f.write(data)
        self.files.append(path)

    def problems(self):
        return nb.scan(self.root, self.files) + nb.prebuilt_problems(self.root, self.files)

    def test_planned_bios_needs_no_prebuilt(self):
        self.put("x/bios.toml", ('[bios]\nname = "x"\nstatus = "planned"\n[[image]]\nfile = "a.bin"\n').encode())
        self.assertEqual(self.problems(), [])

    def test_planned_bios_still_refuses_unlisted_prebuilt(self):
        self.put("x/bios.toml", ('[bios]\nname = "x"\nstatus = "planned"\n[[image]]\nfile = "a.bin"\n').encode())
        self.put("x/prebuilt/other.bin", b"\0" * 10)
        self.assertEqual(len(self.problems()), 1)

    def test_a_compressed_archive_is_refused_in_every_dir(self):
        # the term guard cannot read inside an archive, so none is tracked, not even under testcarts/ or prebuilt/
        for path, data in (("testcarts/x/set.gz", b"\x1f\x8b\x08\0abc"), ("x/prebuilt/a.zip", b"PK\x03\x04abc"),
                           ("branding/a.png", b"\xfd7zXZ\0abc"), ("tools/a.txt", b"BZh91AY&SYabc"), ("docs/a", b"7z\xbc\xaf\x27\x1cabc"),
                           ("testcarts/b.zst", b"\x28\xb5\x2f\xfdabc")):
            self.put(path, data)
        probs = nb.scan(self.root, self.files)
        self.assertEqual(sorted(p.split(":")[0] for p in probs if "compressed archive" in p),
                         sorted(["testcarts/x/set.gz", "x/prebuilt/a.zip", "branding/a.png", "tools/a.txt", "docs/a", "testcarts/b.zst"]), probs)

    def test_a_cart_image_that_is_not_an_archive_passes(self):
        self.put("testcarts/t.neo", b"NEO-GEO\0" + b"\0" * 100)
        self.put("x/prebuilt/a.bin", b"PK" + b"\0" * 10)
        self.assertEqual(nb.scan(self.root, self.files), [])

    def test_the_address_of_a_console_makers_key_is_refused(self):
        sources = {hashlib.sha256(b"someone/some-keys").hexdigest()}
        for path, line in (("testcarts/x/a.py", "https://raw.githubusercontent.com/someone/some-keys/0123/keys.h"),
                           ("docs/a.md", "see https://GitHub.com/Someone/some-keys."), ("x/b.sh", "git clone git" + "@github.com:someone/some-keys.git")):
            self.put(path, ("one\n%s\n" % line).encode())
        self.put("docs/b.md", b"https://github.com/someone/some-keys-viewer and https://github.com/cc65/cc65")
        self.assertEqual(sorted(p.split(": ")[0] for p in nb.address_problems(self.root, self.files, sources)), ["docs/a.md:2", "testcarts/x/a.py:2", "x/b.sh:2"])
        self.assertEqual(nb.address_problems(self.root, self.files), [])

    def test_clean_repo(self):
        self.put("x/bios.toml", TOML.encode())
        self.put("x/prebuilt/a.bin", b"\0" * 200000)
        self.put("testcarts/t.bin", b"\0" * 100000)
        self.put("README.md", b"text")
        self.assertEqual(self.problems(), [])

    def test_binary_outside_allowed_dirs(self):
        self.put("x/stray.bin", b"ab\0cd")
        self.assertEqual(len(nb.scan(self.root, self.files)), 1)

    def test_large_text_outside_allowed_dirs(self):
        self.put("docs/big.txt", b"a" * (64 * 1024 + 1))
        self.assertIn("over 64 KiB", nb.scan(self.root, self.files)[0])

    def test_large_markdown_is_refused_in_any_dir(self):
        for path in ("x/notes.md", "x/docs/notes.md", "x/design/notes.md"):
            self.put(path, b"a" * (64 * 1024 + 1))
        probs = nb.scan(self.root, self.files)
        self.assertEqual(len(probs), 3, probs)
        self.assertTrue(all("over 64 KiB" in p for p in probs), probs)

    def test_branding_images_and_fonts_are_allowed(self):
        self.put("branding/a.png", b"\x89PNG\r\n\x1a\n" + b"\0" * 100000)
        self.put("branding/b.webp", b"RIFF\0\0\0\0WEBP" + b"\0" * 100)
        self.put("branding/c.ico", b"\0\0\1\0" + b"\0" * 100)
        with open(os.path.join(HERE, "..", "..", "..", "branding/fonts/rbsans.woff2"), "rb") as f:
            self.put("branding/d.woff2", f.read())
        self.put("branding/f.ttf", b"\0\1\0\0" + b"\0" * 100)
        self.put("branding/e.ogg", b"OggS\0" + b"\0" * 100)
        self.assertEqual(nb.scan(self.root, self.files), [])

    def test_branding_refuses_a_bin_or_a_disguised_file(self):
        self.put("branding/x.bin", b"ab\0cd")
        self.put("branding/y.png", b"not a png\0")
        self.assertEqual(len(nb.scan(self.root, self.files)), 2)

    def test_branding_image_size_cap(self):
        self.put("branding/big.png", b"\x89PNG\r\n\x1a\n" + b"\0" * (512 * 1024))
        self.assertIn("over 512 KiB", nb.scan(self.root, self.files)[0])

    def test_image_outside_branding_still_refused(self):
        self.put("docs/a.png", b"\x89PNG\r\n\x1a\n" + b"\0" * 10)
        self.assertEqual(len(nb.scan(self.root, self.files)), 1)

    def test_64_kib_exactly_is_fine(self):
        self.put("docs/ok.txt", b"a" * (64 * 1024))
        self.assertEqual(nb.scan(self.root, self.files), [])

    def test_prebuilt_must_match_toml(self):
        self.put("x/bios.toml", TOML.encode())
        self.put("x/prebuilt/a.bin", b"1")
        self.put("x/prebuilt/extra.bin", b"2")
        self.assertEqual(len(self.problems()), 1)
        self.files.remove("x/prebuilt/a.bin")
        self.assertEqual(len(self.problems()), 2)

    def test_main_on_empty_dir_is_clean(self):
        self.assertEqual(nb.main(["--root", self.root]), 0)


def png(*chunks):
    import struct
    import zlib
    out = b"\x89PNG\r\n\x1a\n"
    for typ, body in ((b"IHDR", b"\0\0\0\1\0\0\0\1\x08\0\0\0\0"),) + chunks + ((b"IEND", b""),):
        out += struct.pack(">I", len(body)) + typ + body + struct.pack(">I", zlib.crc32(typ + body))
    return out


def webp(*chunks):
    import struct
    body = b"WEBP" + b"".join(t + struct.pack("<I", len(b)) + b + (b"\0" if len(b) % 2 else b"") for t, b in chunks)
    return b"RIFF" + struct.pack("<I", len(body)) + body


class BrandMetadataTest(unittest.TestCase):
    setUp, tearDown, put, problems = GuardTest.setUp, GuardTest.tearDown, GuardTest.put, GuardTest.problems

    def test_plain_png_passes(self):
        self.put("branding/a.png", png())
        self.assertEqual(self.problems(), [])

    def test_png_text_chunks_refused(self):
        import zlib
        for typ, body in ((b"tEXt", b"k\0v"), (b"zTXt", b"k\0\0" + zlib.compress(b"v")), (b"iTXt", b"k\0\0\0\0\0v"), (b"eXIf", b"MM")):
            self.files = []
            self.put("branding/a.png", png((typ, body)))
            out = self.problems()
            self.assertEqual(len(out), 1, typ)
            self.assertIn(typ.decode(), out[0])

    def test_webp_metadata_refused(self):
        self.put("branding/a.webp", webp((b"VP8L", b"\x2f\0\0\0\0"), (b"XMP ", b"<x/>")))
        out = self.problems()
        self.assertEqual(len(out), 1)
        self.assertIn("XMP", out[0])
        self.files = []
        self.put("branding/b.webp", webp((b"VP8L", b"\x2f\0\0\0\0")))
        self.assertEqual(self.problems(), [])

    def test_unpinned_woff2_refused(self):
        self.put("branding/fonts/x.woff2", b"wOF2" + b"\0" * 60)
        out = self.problems()
        self.assertEqual(len(out), 1)
        self.assertIn("woff2", out[0])

    def test_tree_assets_pass(self):
        root = os.path.join(HERE, "..", "..", "..")
        files = [p for p in nb.tracked(root) if p.startswith("branding/")]
        self.assertEqual(nb.scan(root, files), [])


if __name__ == "__main__":
    unittest.main()
