# SPDX-License-Identifier: MPL-2.0
import hashlib
import json
import importlib.util
import io
import os
import tempfile
import unittest
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("release_mod", os.path.join(HERE, "..", "release.py"))
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)

CHANGELOG = """# Changelog

## [Unreleased]

### Added
- Thing two.

## [0.1.0] - 2026-01-01

### Added
- Thing one.

[Unreleased]: https://example.invalid/compare
[0.1.0]: https://example.invalid/0.1.0
"""


class ChangelogTest(unittest.TestCase):
    def test_section_extracts_body_only(self):
        body = release.section(CHANGELOG, "0.1.0")
        self.assertIn("Thing one.", body)
        self.assertNotIn("Thing two.", body)
        self.assertNotIn("example.invalid", body)

    def test_missing_section_is_none(self):
        self.assertIsNone(release.section(CHANGELOG, "9.9.9"))

    def test_promote_moves_unreleased(self):
        new = release.promote(CHANGELOG, "0.2.0", "2026-02-02")
        self.assertIn("## [0.2.0] - 2026-02-02", new)
        self.assertIn("Thing two.", release.section(new, "0.2.0"))
        self.assertEqual(release.section(new, "Unreleased"), "")
        self.assertIn("Thing one.", release.section(new, "0.1.0"))

    def test_promote_refuses_existing_empty_and_bad_version(self):
        with self.assertRaises(ValueError):
            release.promote(CHANGELOG, "0.1.0", "2026-02-02")
        empty = release.promote(CHANGELOG, "0.2.0", "2026-02-02")
        with self.assertRaises(ValueError):
            release.promote(empty, "0.3.0", "2026-03-03")
        with self.assertRaises(ValueError):
            release.promote(CHANGELOG, "v0.2", "2026-02-02")


class BiosDirsTest(unittest.TestCase):
    def test_planned_dirs_are_not_built(self):
        with tempfile.TemporaryDirectory() as root:
            for name, extra in (("live", ""), ("soon", 'status = "planned"\n'), ("nobuild", None)):
                os.makedirs(os.path.join(root, name))
                open(os.path.join(root, name, "bios.toml"), "w").write('[bios]\nname = "%s"\n%s' % (name, extra or ""))
                if extra is not None:
                    open(os.path.join(root, name, "build.sh"), "w").write("#!/bin/sh\n")
            self.assertEqual(release.bios_dirs(root), ["live"])


TOMLS = {
    "alpha": '[bios]\nname = "alpha"\ntitle = "Alpha"\nversion = "1.2.0"\nreleased = true\nroot_name = "alpha.rom"\n\n'
             '[[image]]\nfile = "a.bin"\nsystem = "alpha"\n\n[[image]]\nfile = "a-us.bin"\nsystem = "alpha"\ndefault = true\n',
    "beta": '[bios]\nname = "beta"\ntitle = "Beta"\nversion = "0.2.1"\nroot_note = "Needs companion files we do not ship."\n\n'
            '[[image]]\nfile = "b.bin"\nsystem = "beta"\ndefault = true\n',
}


VERSIONS = {"alpha": "1.2.0", "beta": "0.2.1"}


class LayoutTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = self.tmp.name
        self.root = os.path.join(t, "repo")
        self.built = {}
        for bios, imgs in (("alpha", ["a.bin", "a-us.bin"]), ("beta", ["b.bin"])):
            os.makedirs(os.path.join(self.root, bios))
            for doc in release.DOC_FILES:
                open(os.path.join(self.root, bios, doc), "w").write(f"{bios} {doc}")
            open(os.path.join(self.root, bios, "bios.toml"), "w").write(TOMLS[bios])
            d = os.path.join(t, "built", bios)
            os.makedirs(d)
            for i in imgs:
                open(os.path.join(d, i), "wb").write((bios + i).encode())
            self.built[bios] = d
            imgs_meta = [{"file": i, "sha256": hashlib.sha256((bios + i).encode()).hexdigest(), "size": len((bios + i).encode()),
                          "system": bios, "region": "eu"} for i in imgs]
            open(os.path.join(self.root, bios, "manifest.json"), "w").write(json.dumps({"bios": bios, "version": VERSIONS[bios], "images": imgs_meta}))
        open(os.path.join(self.root, "LICENSE"), "w").write("MPL-2.0")
        open(os.path.join(self.root, "README.md"), "w").write("# x\n\nIntro.\n\n## Legal\n\nLegal words.\n\n## After\n\nNot this.\n")
        open(os.path.join(self.root, "CHANGELOG.md"), "w").write(CHANGELOG)
        os.makedirs(os.path.join(self.root, "branding", "fonts"))
        open(os.path.join(self.root, "branding", "fonts", "PressStart2P-OFL.txt"), "w").write("Copyright font authors\nSIL OPEN FONT LICENSE")
        self.out = os.path.join(t, "dist")

    def tearDown(self):
        self.tmp.cleanup()

    def zip(self, unstable=False):
        return zipfile.ZipFile(os.path.join(self.out, "reliabios-unstable-1.2.3.zip" if unstable else "reliabios-1.2.3.zip"))

    def test_exactly_four_assets(self):
        assets = release.layout(self.root, self.built, "1.2.3", self.out)
        self.assertEqual(assets, ["reliabios-1.2.3.zip", "reliabios-unstable-1.2.3.zip", "SHA256SUMS", "release.json"])
        self.assertEqual(sorted(os.listdir(self.out)), sorted(assets))

    def test_stable_zip_has_only_released_bioses(self):
        release.layout(self.root, self.built, "1.2.3", self.out)
        self.assertEqual(sorted(self.zip().namelist()), sorted([
            "alpha.rom",  # the default image, under the name emulators look for
            "reliabios/README.md", "reliabios/LICENSE", "reliabios/CHANGELOG.md", "reliabios/SHA256SUMS", "reliabios/FONT-LICENSE.txt",
            "reliabios/alpha/a.bin", "reliabios/alpha/a-us.bin", "reliabios/alpha/manifest.json"]))
        self.assertEqual(self.zip().read("alpha.rom"), b"alphaa-us.bin")

    def test_unstable_zip_has_every_bios(self):
        release.layout(self.root, self.built, "1.2.3", self.out)
        self.assertEqual(sorted(self.zip(True).namelist()), sorted([
            "alpha.rom",  # beta has no root_name so nothing more at the root
            "reliabios/README.md", "reliabios/LICENSE", "reliabios/CHANGELOG.md", "reliabios/SHA256SUMS", "reliabios/FONT-LICENSE.txt",
            "reliabios/alpha/a.bin", "reliabios/alpha/a-us.bin", "reliabios/alpha/manifest.json",
            "reliabios/beta/b.bin", "reliabios/beta/manifest.json"]))

    def test_zip_carries_the_font_licence_and_notice(self):
        release.layout(self.root, self.built, "1.2.3", self.out)
        self.assertEqual(self.zip().read("reliabios/FONT-LICENSE.txt"), b"Copyright font authors\nSIL OPEN FONT LICENSE")
        text = self.zip().read("reliabios/README.md").decode()
        self.assertIn("Press Start 2P", text)
        self.assertIn("SIL Open Font License 1.1", text)
        self.assertIn("`reliabios/FONT-LICENSE.txt`", text)

    def test_both_zips_end_with_the_repository_readmes_legal_section_only(self):
        release.layout(self.root, self.built, "1.2.3", self.out)
        for unstable in (False, True):
            text = (self.zip(True) if unstable else self.zip()).read("reliabios/README.md").decode()
            self.assertTrue(text.rstrip().endswith("## Legal\n\nLegal words."), text[-200:])
            self.assertNotIn("Not this", text)

    def test_a_readme_without_a_legal_section_stops_the_release(self):
        open(os.path.join(self.root, "README.md"), "w").write("# x\n")
        with self.assertRaisesRegex(ValueError, "Legal"):
            release.layout(self.root, self.built, "1.2.3", self.out)

    def test_stable_readme_lists_versions_and_root_names_not_the_unfinished(self):
        release.layout(self.root, self.built, "1.2.3", self.out)
        text = self.zip().read("reliabios/README.md").decode()
        self.assertIn("| Alpha | 1.2.0 | `alpha.rom` |", text)
        self.assertIn("reliabios/alpha/a-us.bin", text)
        self.assertNotIn("Beta", text)
        self.assertNotIn("unfinished", text)

    def test_unstable_readme_says_in_progress_is_unfinished_with_versions(self):
        release.layout(self.root, self.built, "1.2.3", self.out)
        text = self.zip(True).read("reliabios/README.md").decode()
        self.assertIn("**unfinished**", text)
        self.assertIn("reliabios-1.2.3.zip", text)  # points to the stable zip
        self.assertIn("| Beta | 0.2.1 | in progress |", text)
        self.assertIn("| Alpha | 1.2.0 | released |", text)
        self.assertNotIn("gate", text.lower())
        self.assertIn("Needs companion files we do not ship.", text)
        self.assertIn("reliabios/beta/b.bin", text)

    def test_checksums_cover_every_member_of_each_zip_and_both_zips(self):
        release.layout(self.root, self.built, "1.2.3", self.out)
        for unstable in (False, True):
            z = self.zip(unstable)
            inner = z.read("reliabios/SHA256SUMS").decode().splitlines()
            self.assertEqual(len(inner), len(z.namelist()) - 1)  # every member except the list itself
            for line in inner:
                digest, name = line.split("  ", 1)
                self.assertEqual(hashlib.sha256(z.read(name)).hexdigest(), digest)
        outer = open(os.path.join(self.out, "SHA256SUMS")).read().splitlines()
        self.assertEqual([l.split("  ", 1)[1] for l in outer], ["reliabios-1.2.3.zip", "reliabios-unstable-1.2.3.zip"])
        for line in outer:
            digest, name = line.split("  ", 1)
            self.assertEqual(digest, release.sha256(os.path.join(self.out, name)))

    def test_release_json_has_version_channel_and_zips_per_image(self):
        release.layout(self.root, self.built, "1.2.3", self.out)
        data = json.load(open(os.path.join(self.out, "release.json")))
        self.assertEqual(data["version"], "1.2.3")
        self.assertEqual(data["zips"], {"stable": "reliabios-1.2.3.zip", "unstable": "reliabios-unstable-1.2.3.zip"})
        names = set(self.zip(True).namelist())
        self.assertEqual([i["path"] for i in data["images"]], ["reliabios/alpha/a-us.bin", "reliabios/alpha/a.bin", "reliabios/beta/b.bin"])
        for i in data["images"]:
            self.assertIn(i["path"], names)
            self.assertNotIn("asset", i)
            self.assertEqual(hashlib.sha256(self.zip(True).read(i["path"])).hexdigest(), i["sha256"])
            self.assertEqual(len(self.zip(True).read(i["path"])), i["size"])
        got = {i["image"]: (i["version"], i["channel"], i["zips"]) for i in data["images"]}
        both = ["reliabios-1.2.3.zip", "reliabios-unstable-1.2.3.zip"]
        self.assertEqual(got, {"a-us.bin": ("1.2.0", "stable", both), "a.bin": ("1.2.0", "stable", both),
                               "b.bin": ("0.2.1", "unstable", ["reliabios-unstable-1.2.3.zip"])})
        for i in data["images"]:
            if i["channel"] == "stable":
                self.assertIn(i["path"], self.zip().namelist())
            else:
                self.assertNotIn(i["path"], self.zip().namelist())
        flags = {i["image"]: (i["default"], i["root_name"]) for i in data["images"]}
        self.assertEqual(flags, {"a-us.bin": (True, "alpha.rom"), "a.bin": (False, None), "b.bin": (True, None)})

    def test_no_released_bios_is_an_error(self):
        toml = os.path.join(self.root, "alpha", "bios.toml")
        open(toml, "w").write(TOMLS["alpha"].replace('version = "1.2.0"\nreleased = true', 'version = "0.9.0"'))
        with self.assertRaises(ValueError):
            release.layout(self.root, self.built, "1.2.3", self.out)

    def test_bad_bios_version_is_an_error(self):
        toml = os.path.join(self.root, "beta", "bios.toml")
        for bad in ('version = "0.2"', 'version = "1.0.0"', ""):  # not semver; 1.0.0 without released; missing
            open(toml, "w").write(TOMLS["beta"].replace('version = "0.2.1"', bad))
            with self.assertRaises(ValueError, msg=bad):
                release.layout(self.root, self.built, "1.2.3", self.out)

    def test_manifest_version_must_match_bios_toml(self):
        mp = os.path.join(self.root, "beta", "manifest.json")
        m = json.load(open(mp))
        m["version"] = "0.2.0"
        json.dump(m, open(mp, "w"))
        with self.assertRaises(ValueError):
            release.layout(self.root, self.built, "1.2.3", self.out)

    def test_release_json_rejects_image_not_matching_manifest(self):
        open(os.path.join(self.built["beta"], "b.bin"), "wb").write(b"tampered")
        with self.assertRaises(ValueError):
            release.layout(self.root, self.built, "1.2.3", self.out)

    def test_zips_are_deterministic(self):
        release.layout(self.root, self.built, "1.2.3", self.out)
        a = [open(os.path.join(self.out, n), "rb").read() for n in ("reliabios-1.2.3.zip", "reliabios-unstable-1.2.3.zip")]
        release.layout(self.root, self.built, "1.2.3", self.out)
        self.assertEqual(a, [open(os.path.join(self.out, n), "rb").read() for n in ("reliabios-1.2.3.zip", "reliabios-unstable-1.2.3.zip")])

    def test_fails_safe(self):
        with self.assertRaises(ValueError):
            release.layout(self.root, {}, "1.2.3", self.out)
        with self.assertRaises(ValueError):
            release.layout(self.root, self.built, "1.2", self.out)
        os.remove(os.path.join(self.root, "alpha", "manifest.json"))
        with self.assertRaises(ValueError):
            release.layout(self.root, self.built, "1.2.3", self.out)

    def test_root_name_needs_exactly_one_default(self):
        toml = os.path.join(self.root, "alpha", "bios.toml")
        open(toml, "w").write(TOMLS["alpha"].replace("default = true", ""))
        with self.assertRaises(ValueError):
            release.layout(self.root, self.built, "1.2.3", self.out)
        open(toml, "w").write(TOMLS["alpha"].replace('system = "alpha"\n\n[[image]]', 'system = "alpha"\ndefault = true\n\n[[image]]'))
        with self.assertRaises(ValueError):
            release.layout(self.root, self.built, "1.2.3", self.out)

    def test_an_image_root_name_adds_a_second_root_file(self):
        toml = os.path.join(self.root, "alpha", "bios.toml")
        open(toml, "w").write(TOMLS["alpha"].replace('file = "a.bin"\nsystem = "alpha"', 'file = "a.bin"\nsystem = "alpha"\nroot_name = "alpha-eu.rom"'))
        release.layout(self.root, self.built, "1.2.3", self.out)
        z = self.zip()
        self.assertEqual(z.read("alpha.rom"), b"alphaa-us.bin")
        self.assertEqual(z.read("alpha-eu.rom"), b"alphaa.bin")
        self.assertIn("`alpha-eu.rom`", z.read("reliabios/README.md").decode())
        data = json.load(open(os.path.join(self.out, "release.json")))
        self.assertEqual({i["image"]: i["root_name"] for i in data["images"]}, {"a.bin": "alpha-eu.rom", "a-us.bin": "alpha.rom", "b.bin": None})

    def test_two_images_may_not_share_a_root_name(self):
        toml = os.path.join(self.root, "alpha", "bios.toml")
        open(toml, "w").write(TOMLS["alpha"].replace('file = "a.bin"\nsystem = "alpha"', 'file = "a.bin"\nsystem = "alpha"\nroot_name = "alpha.rom"'))
        with self.assertRaises(ValueError):
            release.layout(self.root, self.built, "1.2.3", self.out)

    def test_root_name_must_be_a_plain_name(self):
        toml = os.path.join(self.root, "alpha", "bios.toml")
        open(toml, "w").write(TOMLS["alpha"].replace("alpha.rom", "sub/alpha.rom"))
        with self.assertRaises(ValueError):
            release.layout(self.root, self.built, "1.2.3", self.out)


GAMMA = ('[bios]\nname = "gamma"\ntitle = "Gamma"\nversion = "1.0.0"\nreleased = true\nroot_note = "Loaded as a container."\n{swap}\n'
         '[[image]]\nfile = "g.bin"\nsystem = "mvs"\ndefault = true\n\n[[image]]\nfile = "g-us.bin"\nsystem = "mvs"\n\n'
         '[[image]]\nfile = "ga.bin"\nsystem = "aes"\n\n[[image]]\nfile = "ga-us.bin"\nsystem = "aes"\n\n'
         '[[companion]]\nid = "fix"\nfile = "fix.bin"\n\n[[companion]]\nid = "snd"\ndir = "gamma/snd"\nfile = "snd.rom"\n\n'
         '[[container]]\nname = "big.zip"\nsystem = "mvs"\n\n'
         '[[container.member]]\nname = "eu.rom"\nfrom = "g.bin"\nswap16 = true\n\n'
         '[[container.member]]\nname = "fix.rom"\ncompanion = "fix"\n\n'
         '[[container.member]]\nname = "snd.rom"\ncompanion = "snd"\n\n'
         '[[container]]\nname = "small.zip"\nsystem = "aes"\n\n'
         '[[container.member]]\nname = "aes.rom"\nfrom = "ga.bin"\nswap16 = true\n')
G_IMAGES = {"g.bin": b"\x01\x02\x03\x04", "g-us.bin": b"us", "ga.bin": b"\xaa\xbb", "ga-us.bin": b"au", "fix.bin": b"FIX!"}


class ContainerTest(unittest.TestCase):
    """root_layout: neogeo.zip / aes.zip style containers at the zip root, with fake companions."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = self.tmp.name
        self.root = os.path.join(t, "repo")
        os.makedirs(os.path.join(self.root, "gamma"))
        for doc in release.DOC_FILES:
            open(os.path.join(self.root, "gamma", doc), "w").write(doc)
        meta = [{"file": f, "sha256": hashlib.sha256(d).hexdigest(), "size": len(d), "system": "mvs", "region": "eu"}
                for f, d in G_IMAGES.items()]
        open(os.path.join(self.root, "gamma", "manifest.json"), "w").write(json.dumps({"bios": "gamma", "version": "1.0.0", "images": meta}))
        open(os.path.join(self.root, "LICENSE"), "w").write("MPL-2.0")
        open(os.path.join(self.root, "README.md"), "w").write("# x\n\nIntro.\n\n## Legal\n\nLegal words.\n\n## After\n\nNot this.\n")
        os.makedirs(os.path.join(self.root, "branding", "fonts"))
        open(os.path.join(self.root, "branding", "fonts", "PressStart2P-OFL.txt"), "w").write("OFL")
        open(os.path.join(self.root, "CHANGELOG.md"), "w").write(CHANGELOG)
        d = os.path.join(t, "built")
        os.makedirs(d)
        for f, data in G_IMAGES.items():
            open(os.path.join(d, f), "wb").write(data)
        self.built = {"gamma": d}
        snd = os.path.join(t, "snd.rom")
        open(snd, "wb").write(b"SND!")
        self.comp = {"gamma": {"fix": os.path.join(d, "fix.bin"), "snd": snd}}
        self.out = os.path.join(t, "dist")
        self.write_toml("")

    def tearDown(self):
        self.tmp.cleanup()

    def write_toml(self, swap, text=None):
        open(os.path.join(self.root, "gamma", "bios.toml"), "w").write((text or GAMMA).replace("{swap}", swap))

    def run_layout(self, comp="default"):
        return release.layout(self.root, self.built, "1.2.3", self.out, self.comp if comp == "default" else comp)

    def zip(self):
        return zipfile.ZipFile(os.path.join(self.out, "reliabios-1.2.3.zip"))

    def inner(self, name):
        return zipfile.ZipFile(io.BytesIO(self.zip().read(name)))

    def test_members_and_names(self):
        self.run_layout()
        names = self.zip().namelist()
        self.assertIn("big.zip", names)
        self.assertIn("small.zip", names)
        self.assertNotIn("gamma.rom", names)
        self.assertEqual(sorted(self.inner("big.zip").namelist()), ["eu.rom", "fix.rom", "snd.rom"])
        self.assertEqual(self.inner("small.zip").namelist(), ["aes.rom"])
        self.assertEqual(self.inner("big.zip").read("fix.rom"), b"FIX!")
        self.assertEqual(self.inner("big.zip").read("snd.rom"), b"SND!")
        # variants not named in a container stay only under reliabios/
        self.assertIn("reliabios/gamma/g-us.bin", names)
        self.assertNotIn("g-us.bin", self.inner("big.zip").namelist())

    def test_swap16_default_on_and_flag_off(self):
        self.run_layout()
        self.assertEqual(self.inner("big.zip").read("eu.rom"), b"\x02\x01\x04\x03")
        self.assertEqual(self.inner("small.zip").read("aes.rom"), b"\xbb\xaa")
        self.write_toml("swap16 = false\n")
        self.run_layout()
        self.assertEqual(self.inner("big.zip").read("eu.rom"), b"\x01\x02\x03\x04")
        self.assertEqual(self.inner("big.zip").read("fix.rom"), b"FIX!")  # companions are never swapped

    def test_swap16_function(self):
        self.assertEqual(release.swap16(b"\x01\x02\x03\x04"), b"\x02\x01\x04\x03")
        self.assertEqual(release.swap16(release.swap16(b"abcdef")), b"abcdef")
        self.assertEqual(release.swap16(b""), b"")
        with self.assertRaises(ValueError):
            release.swap16(b"abc")

    def test_byte_for_byte_deterministic(self):
        self.run_layout()
        a = open(os.path.join(self.out, "reliabios-1.2.3.zip"), "rb").read()
        with open(os.path.join(self.out, "release.json"), "rb") as f:
            aj = f.read()
        self.run_layout()
        self.assertEqual(a, open(os.path.join(self.out, "reliabios-1.2.3.zip"), "rb").read())
        self.assertEqual(aj, open(os.path.join(self.out, "release.json"), "rb").read())
        for info in self.inner("big.zip").infolist():
            self.assertEqual(info.date_time, (1980, 1, 1, 0, 0, 0))

    def test_no_partial_container(self):
        del self.comp["gamma"]["snd"]
        self.run_layout()
        names = self.zip().namelist()
        self.assertNotIn("big.zip", names)  # one member missing: no container at all
        self.assertIn("small.zip", names)   # the container that needs nothing missing is still written
        text = self.zip().read("reliabios/README.md").decode()
        self.assertIn("`big.zip` is not in this release: missing `snd.rom`", text)
        self.assertIn("`small.zip` is at the zip root", text)
        data = json.load(open(os.path.join(self.out, "release.json")))
        self.assertEqual([c["container"] for c in data["containers"]], ["small.zip"])

    def test_unreleased_companion_skips_container(self):
        self.write_toml("", GAMMA.replace('dir = "gamma/snd"', 'dir = "gamma/snd"\nreleased = false'))
        self.run_layout(comp=release.resolve_companions(self.root, "gamma", release.load_cfg(self.root, "gamma"), self.built["gamma"], self.tmp.name))
        self.assertNotIn("big.zip", self.zip().namelist())

    def test_include_unreleased_builds_the_preview_container(self):
        self.write_toml("", GAMMA.replace('dir = "gamma/snd"', 'dir = "gamma/snd"\nreleased = false'))
        sd = os.path.join(self.root, "gamma", "snd")
        os.makedirs(sd, exist_ok=True)
        with open(os.path.join(sd, "build.sh"), "w") as f:
            f.write('#!/bin/sh\nprintf snd > "$1/snd.rom"\n')
        os.chmod(os.path.join(sd, "build.sh"), 0o755)
        cfg = release.load_cfg(self.root, "gamma")
        comp = release.resolve_companions(self.root, "gamma", cfg, self.built["gamma"], self.tmp.name, include_unreleased=True)
        self.assertIn("snd", comp)
        self.run_layout(comp={"gamma": comp})
        self.assertIn("big.zip", self.zip().namelist())

    def test_no_companions_at_all(self):
        self.run_layout(comp={})
        self.assertEqual(sorted(n for n in self.zip().namelist() if "/" not in n), ["small.zip"])
        self.assertIn("missing `fix.rom`, `snd.rom`", self.zip().read("reliabios/README.md").decode())

    def test_release_json_lists_container_members_with_sha256(self):
        self.run_layout()
        data = json.load(open(os.path.join(self.out, "release.json")))
        by = {c["container"]: c for c in data["containers"]}
        self.assertEqual(sorted(by), ["big.zip", "small.zip"])
        self.assertEqual((by["big.zip"]["channel"], by["big.zip"]["version"]), ("stable", "1.0.0"))
        big = by["big.zip"]
        self.assertEqual(big["sha256"], hashlib.sha256(self.zip().read("big.zip")).hexdigest())
        z = self.inner("big.zip")
        self.assertEqual([m["name"] for m in big["members"]], ["eu.rom", "fix.rom", "snd.rom"])
        for m in big["members"]:
            self.assertEqual(m["sha256"], hashlib.sha256(z.read(m["name"])).hexdigest())
            self.assertEqual(m["size"], len(z.read(m["name"])))
        eu = big["members"][0]
        self.assertEqual((eu["source"], eu["swap16"]), ("g.bin", True))
        self.assertFalse(big["members"][1]["swap16"])
        # container hashes are in the zip's inner list
        self.assertIn(f"{big['sha256']}  big.zip", self.zip().read("reliabios/SHA256SUMS").decode())

    def test_bad_container_config_fails(self):
        for old, new in (('name = "eu.rom"', 'name = "fix.rom"'),        # duplicate member
                         ('from = "g.bin"', 'from = "nope.bin"'),         # image not built
                         ('companion = "fix"', 'companion = "zzz"'),      # unknown companion
                         ('name = "big.zip"', 'name = "a/big.zip"')):     # not plain
            self.write_toml("", GAMMA.replace(old, new))
            with self.assertRaises(ValueError, msg=new):
                self.run_layout()


class VersionsTest(unittest.TestCase):
    """versions.lock: the version changes exactly when the prebuilt bytes do."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.write("alpha", "1.0.0", True, {"a.bin": b"aaa", "a2.bin": b"a2"})
        self.write("beta", "0.1.0", False, {"b.bin": b"bbb"})
        open(os.path.join(self.root, "CHANGELOG.md"), "w").write("## [Unreleased]\n\n### alpha 1.0.0\n- x\n\n### beta 0.1.0\n- y\n")
        release.update_lock(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, bios, version, released, images=None, planned=False):
        d = os.path.join(self.root, bios)
        os.makedirs(os.path.join(d, "prebuilt"), exist_ok=True)
        open(os.path.join(d, "build.sh"), "w").write("#!/bin/sh\n")
        open(os.path.join(d, "bios.toml"), "w").write(
            f'[bios]\nname = "{bios}"\n' + (f'version = "{version}"\n' if version else "") + ("released = true\n" if released else "")
            + ('status = "planned"\n' if planned else ""))
        for f, data in (images or {}).items():
            open(os.path.join(d, "prebuilt", f), "wb").write(data)

    def bytes(self, bios, f, data):
        open(os.path.join(self.root, bios, "prebuilt", f), "wb").write(data)

    def problems(self, only=None):
        return release.version_problems(self.root, only)

    def test_clean_tree_is_ok_and_the_lock_lists_every_prebuilt_file(self):
        self.assertEqual(self.problems(), [])
        lock = release.read_lock(self.root)
        self.assertEqual(lock["alpha"], {"version": "1.0.0", "sha256": {"a.bin": hashlib.sha256(b"aaa").hexdigest(), "a2.bin": hashlib.sha256(b"a2").hexdigest()}})
        self.assertEqual(lock["beta"]["version"], "0.1.0")
        self.assertEqual(release.main(["versions", "check", "--root", self.root]), 0)

    def test_bytes_changed_with_the_same_version_fails_and_update_refuses(self):
        self.bytes("alpha", "a.bin", b"AAA")
        bad = self.problems()
        self.assertEqual(len(bad), 1)
        self.assertIn("a.bin changed but the version is still 1.0.0", bad[0])
        self.assertEqual(self.problems("beta"), [])
        before = open(os.path.join(self.root, "versions.lock")).read()
        with self.assertRaises(ValueError):
            release.update_lock(self.root)
        self.assertEqual(open(os.path.join(self.root, "versions.lock")).read(), before)  # nothing written on a refusal
        self.assertEqual(release.main(["versions", "check", "--root", self.root]), 1)
        self.assertEqual(release.main(["versions", "update", "--root", self.root]), 1)

    def test_version_changed_with_the_same_bytes_fails(self):
        self.write("beta", "0.1.1", False)
        bad = self.problems()
        self.assertEqual(len(bad), 1)
        self.assertIn("image bytes are unchanged", bad[0])
        with self.assertRaises(ValueError):
            release.update_lock(self.root)

    def test_promotion_to_1_0_0_with_the_same_bytes_is_a_bump(self):
        # beta 0.1.0 (in progress) becomes 1.0.0 released with no byte change: allowed once, and only for the 0.y.z -> 1.0.0 step
        self.write("beta", "1.0.0", True)
        self.assertIn("run `release.py versions update`", self.problems()[0])
        release.update_lock(self.root)
        open(os.path.join(self.root, "CHANGELOG.md"), "a").write("\n### beta 1.0.0\n- z\n")
        self.assertEqual(self.problems(), [])
        self.assertEqual(release.read_lock(self.root)["beta"]["version"], "1.0.0")

    def test_same_bytes_to_1_1_0_or_without_released_still_fails(self):
        self.write("beta", "1.1.0", True)
        self.assertIn("image bytes are unchanged", self.problems()[0])
        self.write("beta", "1.0.0", False)
        self.assertTrue(self.problems())
        with self.assertRaises(ValueError):
            release.update_lock(self.root)

    def test_a_proper_bump_needs_update_then_a_changelog_section(self):
        self.bytes("beta", "b.bin", b"BBB")
        self.write("beta", "0.2.0", False)
        self.assertIn("run `release.py versions update`", self.problems()[0])
        release.update_lock(self.root)
        self.assertIn("CHANGELOG.md has no `### beta 0.2.0` section", self.problems()[0])
        open(os.path.join(self.root, "CHANGELOG.md"), "a").write("\n### beta 0.2.0\n- z\n")
        self.assertEqual(self.problems(), [])
        self.assertEqual(release.read_lock(self.root)["beta"]["version"], "0.2.0")

    def test_bytes_changed_with_a_lower_or_equal_version_fails(self):
        self.bytes("alpha", "a.bin", b"AAA")
        self.write("alpha", "0.9.0", True)
        self.assertTrue(any("must increase" in p or "1.0.0 or later" in p for p in self.problems()))
        self.write("alpha", "1.0.0", True)
        self.assertIn("still 1.0.0", self.problems()[0])

    def test_a_file_added_or_removed_counts_as_changed_bytes(self):
        self.bytes("alpha", "extra.bin", b"x")
        self.assertIn("extra.bin changed", self.problems()[0])
        os.remove(os.path.join(self.root, "alpha", "prebuilt", "extra.bin"))
        os.remove(os.path.join(self.root, "alpha", "prebuilt", "a2.bin"))
        self.assertIn("a2.bin changed", self.problems()[0])

    def test_released_needs_1_0_0_and_in_progress_stays_below(self):
        self.assertEqual(release.version_rule_problems("x", {"bios": {"version": "0.9.9", "released": True}})[0].split(": ")[1][:8], "released")
        self.assertEqual(release.version_rule_problems("x", {"bios": {"version": "1.0.0", "released": True}}), [])
        self.assertEqual(release.version_rule_problems("x", {"bios": {"version": "0.9.9"}}), [])
        self.assertIn("stays at 0.y.z", release.version_rule_problems("x", {"bios": {"version": "1.0.0"}})[0])
        for bad in (None, "1.0", "v1.0.0", "1.0.0-rc1", 1):
            self.assertTrue(release.version_rule_problems("x", {"bios": {"version": bad}}), bad)
        self.assertTrue(release.version_rule_problems("x", {"bios": {"version": "0.1.0", "released": "yes"}}))
        self.write("alpha", "0.5.0", True)
        self.assertTrue(any("1.0.0 or later" in p for p in self.problems()))

    def test_missing_lock_entry_and_stale_entry_fail(self):
        self.write("gamma", "0.1.0", False, {"g.bin": b"g"})
        open(os.path.join(self.root, "CHANGELOG.md"), "a").write("\n### gamma 0.1.0\n")
        self.assertIn("not in versions.lock", self.problems()[0])
        release.update_lock(self.root)
        self.assertEqual(self.problems(), [])
        self.write("gamma", "0.1.0", False, planned=True)   # leaves the live set: its entry is stale
        self.assertIn("gamma: in versions.lock but not a live BIOS dir", self.problems()[0])
        release.update_lock(self.root)
        self.assertNotIn("gamma", release.read_lock(self.root))

    def test_no_lock_file_fails_safe(self):
        os.remove(os.path.join(self.root, "versions.lock"))
        self.assertEqual(len(self.problems()), 2)

    def test_no_prebuilt_images_fails(self):
        os.remove(os.path.join(self.root, "beta", "prebuilt", "b.bin"))
        self.assertTrue(any("no prebuilt" in p for p in self.problems()))
        with self.assertRaises(ValueError):
            release.update_lock(self.root)

    def test_planned_bios_is_not_versioned_or_locked(self):
        self.write("soon", "", False, planned=True)
        self.assertEqual(self.problems(), [])
        self.assertNotIn("soon", release.read_lock(self.root))

    def test_bios_tags(self):
        self.assertEqual(release.bios_tags(self.root), ["alpha-v1.0.0", "beta-v0.1.0"])

    def test_lock_round_trips(self):
        entries = release.read_lock(self.root)
        open(os.path.join(self.root, "versions.lock"), "w").write(release.render_lock(entries))
        self.assertEqual(release.read_lock(self.root), entries)


class RepoVersionsTest(unittest.TestCase):
    def test_this_repos_lock_and_versions_agree(self):
        root = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
        self.assertEqual(release.version_problems(root), [])


if __name__ == "__main__":
    unittest.main()
