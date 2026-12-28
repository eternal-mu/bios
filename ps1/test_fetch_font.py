# SPDX-License-Identifier: MPL-2.0
"""The font the build downloads (fonts/unifont.toml): only the pinned bytes are ever used, and every failure is one line."""
import hashlib
import os
import subprocess
import sys
import tempfile
import tomllib
import unittest
from unittest import mock

import fetch_font

HERE = os.path.dirname(os.path.abspath(__file__))
GOOD = b"0041:00\n"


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
