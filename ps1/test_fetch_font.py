# SPDX-License-Identifier: MPL-2.0
"""The font the build downloads (fonts/unifont.toml): only the pinned bytes are ever used, and every failure is one line."""
import contextlib
import gzip
import hashlib
import io
import os
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import unittest
from unittest import mock

import fetch_font

HERE = os.path.dirname(os.path.abspath(__file__))
GOOD = b"0041:00\n"
HEX = b"0041:0000\n"          # the font's text, what the second source's archive holds
PACKED = gzip.compress(HEX, compresslevel=1, mtime=1)   # the first source's file: its gzip bytes are not the ones made here
MEMBER = "font-1/precompiled/font.hex"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def archive(text=HEX, member=MEMBER):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as tar:
        info = tarfile.TarInfo(member)
        info.size = len(text)
        tar.addfile(info, io.BytesIO(text))
    return out.getvalue()


class Fetch(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.cache = os.path.join(self.tmp, "cache")
        env = mock.patch.dict(os.environ, {"RELIABIOS_EMU_CACHE": self.cache})
        env.start()
        self.addCleanup(env.stop)
        self.served = os.path.join(self.tmp, "served.hex.gz")
        self.serve(GOOD)

    def serve(self, data):
        with open(self.served, "wb") as f:
            f.write(data)

    def pin(self, url=None, data=GOOD):
        path = os.path.join(self.tmp, "pin.toml")
        with open(path, "w") as f:
            f.write('file = "font.hex.gz"\nurl = "%s"\nsha256 = "%s"\n' % (url or "file://" + self.served, hashlib.sha256(data).hexdigest()))
        return path

    def cached(self):
        return sorted(n for _, _, names in os.walk(self.cache) for n in names)

    def failure(self, pin):
        with self.assertRaises(SystemExit) as caught:
            fetch_font.fetch(pin)
        line = str(caught.exception.code)
        self.assertNotIn("\n", line)
        self.assertTrue(line.startswith("ps1 font: "), line)
        return line

    def test_it_downloads_into_the_emulator_cache(self):
        path = fetch_font.fetch(self.pin())
        self.assertTrue(path.startswith(self.cache + os.sep), path)
        with open(path, "rb") as f:
            self.assertEqual(f.read(), GOOD)
        self.assertEqual(self.cached(), ["font.hex.gz"])

    def test_a_cached_file_needs_no_network(self):
        first = fetch_font.fetch(self.pin())
        os.unlink(self.served)
        self.assertEqual(fetch_font.fetch(self.pin()), first)

    def test_a_download_with_the_wrong_checksum_stops_and_is_not_kept(self):
        self.serve(b"something else")
        self.assertIn("wrong sha256", self.failure(self.pin()))
        self.assertEqual(self.cached(), [])

    def test_a_cached_file_with_the_wrong_checksum_stops(self):
        path = fetch_font.fetch(self.pin())
        with open(path, "wb") as f:
            f.write(b"damaged")
        line = self.failure(self.pin())
        self.assertIn("wrong sha256", line)
        self.assertIn(path, line)

    def test_no_network_and_no_cache_stops(self):
        line = self.failure(self.pin(url="file://" + os.path.join(self.tmp, "nowhere")))
        self.assertIn("cannot download", line)
        self.assertEqual(self.cached(), [])

    def test_the_real_pin_names_the_version_the_readme_names(self):
        with open(fetch_font.PIN, "rb") as f:
            pin = tomllib.load(f)
        with open(os.path.join(os.path.dirname(fetch_font.PIN), "README.md"), encoding="utf-8") as f:
            readme = f.read()
        self.assertTrue(pin["url"].startswith("https://unifoundry.com/"))
        self.assertTrue(pin["url"].endswith("/" + pin["file"]))
        self.assertIn(pin["sha256"], readme)


class SecondSource(unittest.TestCase):
    """The font out of the second source's archive: only when the first gives nothing good, and only if it is the pinned text."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.cache = os.path.join(self.tmp, "cache")
        env = mock.patch.dict(os.environ, {"RELIABIOS_EMU_CACHE": self.cache})
        env.start()
        self.addCleanup(env.stop)
        self.first = os.path.join(self.tmp, "font.hex.gz")
        self.second = os.path.join(self.tmp, "source.tar.gz")
        self.write(self.first, PACKED)
        self.write(self.second, archive())

    def write(self, path, data):
        with open(path, "wb") as f:
            f.write(data)

    def pin(self, packed=PACKED, tar=None):
        path = os.path.join(self.tmp, "pin.toml")
        with open(path, "w") as f:
            f.write('file = "font.hex.gz"\nurl = "file://%s"\nsha256 = "%s"\nhex_sha256 = "%s"\n' % (self.first, sha(packed), sha(HEX)))
            f.write('[second]\nurl = "file://%s"\nsha256 = "%s"\nmember = "%s"\n' % (self.second, sha(tar or archive()), MEMBER))
        return path

    def fetch(self, pin):
        """-> (path, what it said on stderr, the addresses it asked for)"""
        said, asked = io.StringIO(), []
        real = fetch_font.urllib.request.urlopen

        def urlopen(request, **options):
            asked.append(request.full_url)
            return real(request, **options)

        with mock.patch.object(fetch_font.urllib.request, "urlopen", urlopen), contextlib.redirect_stderr(said):
            return fetch_font.fetch(pin), said.getvalue(), asked

    def files(self):
        return sorted(n for _, _, names in os.walk(self.cache) for n in names)

    def text(self, path):
        with gzip.open(path, "rb") as f:
            return f.read()

    def failure(self, pin):
        with self.assertRaises(SystemExit) as caught, contextlib.redirect_stderr(io.StringIO()):
            fetch_font.fetch(pin)
        line = str(caught.exception.code)
        self.assertNotIn("\n", line)
        self.assertTrue(line.startswith("ps1 font: "), line)
        self.assertEqual(self.files(), [], line)
        return line

    def test_a_good_first_source_leaves_the_second_alone(self):
        path, said, asked = self.fetch(self.pin())
        self.assertEqual((self.text(path), said, asked), (HEX, "", ["file://" + self.first]))

    def test_other_bytes_from_the_first_source_bring_the_second(self):
        self.write(self.first, b"<html>not the font</html>")
        path, said, asked = self.fetch(self.pin())
        self.assertEqual(self.text(path), HEX)
        self.assertEqual(asked, ["file://" + self.first, "file://" + self.second])
        self.assertIn("wrong sha256", said)
        self.assertEqual(self.files(), ["font.hex.gz"])          # the font, never the archive

    def test_a_first_source_that_is_down_brings_the_second(self):
        os.unlink(self.first)
        path, said, _ = self.fetch(self.pin())
        self.assertEqual(self.text(path), HEX)
        self.assertIn("cannot download", said)
        self.assertEqual(self.files(), ["font.hex.gz"])

    def test_the_font_kept_from_the_second_source_needs_no_network(self):
        os.unlink(self.first)
        pin = self.pin()
        kept, _, _ = self.fetch(pin)
        os.unlink(self.second)
        self.assertEqual(self.fetch(pin), (kept, "", []))

    def test_a_cached_gzip_of_other_text_stops(self):
        path, _, _ = self.fetch(self.pin())
        self.write(path, gzip.compress(b"0041:FFFF\n"))
        with self.assertRaises(SystemExit) as caught:
            fetch_font.fetch(self.pin())
        self.assertIn("wrong sha256 for the cached", str(caught.exception.code))

    def test_two_bad_sources_are_one_line_naming_both(self):
        self.write(self.first, b"other")
        self.write(self.second, b"also other")
        line = self.failure(self.pin())
        self.assertIn(self.first, line)
        self.assertIn(self.second, line)
        self.assertEqual(line.count("wrong sha256"), 2, line)

    def test_two_sources_that_are_down_are_one_line_naming_both(self):
        pin = self.pin()
        os.unlink(self.first)
        os.unlink(self.second)
        line = self.failure(pin)
        self.assertEqual(line.count("cannot download"), 2, line)

    def test_a_pinned_archive_with_other_text_inside_is_refused(self):
        os.unlink(self.first)
        tar = archive(b"0041:FFFF\n")
        self.write(self.second, tar)
        self.assertIn("wrong sha256 for " + MEMBER, self.failure(self.pin(tar=tar)))

    def test_a_pinned_archive_without_the_font_is_refused(self):
        os.unlink(self.first)
        tar = archive(member="font-1/README")
        self.write(self.second, tar)
        self.assertIn("no " + MEMBER, self.failure(self.pin(tar=tar)))

    def test_a_write_that_fails_leaves_nothing_behind(self):
        with mock.patch.object(fetch_font.os, "replace", side_effect=OSError("no room")), self.assertRaises(OSError):
            fetch_font.fetch(self.pin())
        self.assertEqual(self.files(), [])

    def test_the_real_pin_has_gnus_archive_as_the_second_source(self):
        with open(fetch_font.PIN, "rb") as f:
            pin = tomllib.load(f)
        second = pin["second"]
        self.assertTrue(second["url"].startswith("https://ftp.gnu.org/gnu/unifont/"), second["url"])
        self.assertTrue(second["url"].endswith(".tar.gz"), second["url"])
        self.assertEqual(os.path.basename(second["member"]) + ".gz", pin["file"])
        with open(os.path.join(os.path.dirname(fetch_font.PIN), "README.md"), encoding="utf-8") as f:
            readme = f.read()
        for value in (second["url"], second["sha256"], pin["hex_sha256"]):
            self.assertIn(value, readme)


class NoFont(unittest.TestCase):
    """A font that cannot be had fails the tests that read it, with the reason, and the run still ends with its summary."""

    def test_only_the_classes_that_read_the_font_fail(self):
        with tempfile.TemporaryDirectory() as cache:
            env = dict(os.environ, RELIABIOS_EMU_CACHE=cache, https_proxy="http://127.0.0.1:9", no_proxy="")   # a proxy nobody answers
            r = subprocess.run([sys.executable, "-m", "unittest", "test_kanji"], cwd=HERE, env=env, capture_output=True, text=True, timeout=120)
        self.assertRegex(r.stderr, r"(?m)^Ran [1-9]\d* tests")
        self.assertIn("FAILED (errors=2)", r.stderr)
        self.assertEqual(r.stderr.count("RuntimeError: ps1 font: cannot download"), 2, r.stderr)


if __name__ == "__main__":
    unittest.main()
