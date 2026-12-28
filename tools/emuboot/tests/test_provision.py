# SPDX-License-Identifier: MPL-2.0
"""ensure_core: a pin may list git submodules, which are fetched at their recorded commits before the build."""
import hashlib
import os
import pathlib
import tempfile
import unittest
import zipfile
from unittest import mock

from emuboot import provision


def _pin(**extra):
    return {"repo": "https://example.invalid/core.git", "commit": "0123456789abcdef", "build_dir": ".", "artifact": "core_libretro.so", **extra}


class SubmoduleTest(unittest.TestCase):
    def _commands(self, pin):
        ran = []

        def fake_run(cmd, cwd=None):
            ran.append(cmd)
            if "make" in cmd:
                src = cmd[cmd.index("-C") + 1]
                with open(os.path.join(src, pin["artifact"]), "wb") as f:
                    f.write(b"x")

        with tempfile.TemporaryDirectory() as cache, mock.patch.object(provision, "pins", lambda: {"c": pin}), \
                mock.patch.object(provision, "_run", fake_run), mock.patch.dict(os.environ, {"RELIABIOS_EMU_CACHE": cache}):
            provision.ensure_core("c")
        return ran

    def test_listed_submodules_are_fetched_after_the_checkout_and_before_the_build(self):
        ran = self._commands(_pin(submodules=["a/b", "c"]))
        sub = next(i for i, c in enumerate(ran) if "submodule" in c)
        self.assertEqual(ran[sub][-2:], ["a/b", "c"])
        self.assertIn("--init", ran[sub])
        self.assertLess(next(i for i, c in enumerate(ran) if "checkout" in c), sub)
        self.assertLess(sub, next(i for i, c in enumerate(ran) if "make" in c))

    def test_a_pin_without_submodules_fetches_none(self):
        self.assertFalse([c for c in self._commands(_pin()) if "submodule" in c])


class ReleaseTest(unittest.TestCase):
    """A pin without a source commit is a released library: downloaded, checked against its checksum, taken out of the zip."""

    def _ensure(self, sha=None, machine="x86_64"):
        with tempfile.TemporaryDirectory() as cache, tempfile.TemporaryDirectory() as site:
            archive = os.path.join(site, "core.zip")
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("core_libretro.so", b"library")
                z.writestr("../outside", b"no")
            with open(archive, "rb") as f:
                digest = hashlib.sha256(f.read()).hexdigest()
            pin = {"version": "1.6", "artifact": "core_libretro.so", "assets": {"x86_64": {"url": pathlib.Path(archive).as_uri(), "sha256": sha or digest}}}
            with mock.patch.object(provision, "pins", lambda: {"c": pin}), mock.patch.object(provision.platform, "machine", lambda: machine), \
                    mock.patch.dict(os.environ, {"RELIABIOS_EMU_CACHE": cache}):
                path = provision.ensure_core("c")
                with open(path, "rb") as f:
                    return os.path.relpath(path, cache), f.read(), sorted(os.listdir(os.path.dirname(path)))

    def test_the_library_alone_lands_in_a_folder_named_by_the_version(self):
        self.assertEqual(self._ensure(), (os.path.join("c-1.6", "core_libretro.so"), b"library", ["core_libretro.so"]))

    def test_a_download_that_does_not_match_its_checksum_is_refused(self):
        with self.assertRaisesRegex(provision.ProvisionError, "checksum"):
            self._ensure(sha="0" * 64)

    def test_a_machine_with_no_released_library_is_said_so(self):
        with self.assertRaisesRegex(provision.ProvisionError, "riscv64"):
            self._ensure(machine="riscv64")


class EditedBuildTest(unittest.TestCase):
    """A pin may set make variables and replace a line of the pinned source before the build."""

    def _build(self, pin, config="#define USE_EMBEDDED 1\n"):
        ran, seen = [], []

        def fake_run(cmd, cwd=None):
            ran.append(cmd)
            if "checkout" in cmd:
                with open(os.path.join(cmd[2], "config.h"), "w") as f:
                    f.write(config)
            if "make" in cmd:
                src = cmd[cmd.index("-C") + 1]
                seen.append(pathlib.Path(src, "config.h").read_text())
                pathlib.Path(src, pin["artifact"]).write_bytes(b"x")

        with tempfile.TemporaryDirectory() as cache, mock.patch.object(provision, "pins", lambda: {"c": pin}), \
                mock.patch.object(provision, "_run", fake_run), mock.patch.dict(os.environ, {"RELIABIOS_EMU_CACHE": cache}):
            provision.ensure_core("c")
        return ran, seen

    def test_make_variables_and_source_edits_apply_to_the_build(self):
        ran, seen = self._build(_pin(make_args=["EMUTYPE=x64sc"], edits=[{"file": "config.h", "old": "#define USE_EMBEDDED 1", "new": "/* off */"}]))
        self.assertIn("EMUTYPE=x64sc", next(c for c in ran if "make" in c))
        self.assertEqual(seen, ["/* off */\n"])

    def test_an_edit_whose_text_is_gone_stops_the_build(self):
        with self.assertRaises(provision.ProvisionError):
            self._build(_pin(edits=[{"file": "config.h", "old": "#define GONE 1", "new": ""}]))
