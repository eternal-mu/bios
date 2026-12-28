# SPDX-License-Identifier: MPL-2.0
import importlib.util
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("ci_plan_mod", os.path.join(HERE, "..", "ci_plan.py"))
ci = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ci)

ALL = ["neogeo", "ps1"]


class PlanTest(unittest.TestCase):
    def test_docs_only_plans_nothing(self):
        self.assertEqual(ci.plan(["README.md", "neogeo/README.md", "docs/a.png", "docs/x/y.txt"], ALL), {"bios": [], "emu": [], "tests": False})

    def test_changelog_and_versions_lock_run_the_unit_tests_only(self):
        for f in ("CHANGELOG.md", "versions.lock"):
            self.assertEqual(ci.plan([f], ALL), {"bios": [], "emu": [], "tests": True}, f)

    def test_no_changes_plans_nothing(self):
        self.assertEqual(ci.plan([], ALL), {"bios": [], "emu": [], "tests": False})

    def test_bios_change_builds_only_that_bios(self):
        self.assertEqual(ci.plan(["neogeo/bios.S", "neogeo/README.md"], ALL), {"bios": ["neogeo"], "emu": ["neogeo"], "tests": True})

    def test_shared_paths_build_everything(self):
        for f in ("build/m68k.mk", "check.sh", ".github/workflows/ci.yml"):
            self.assertEqual(ci.plan([f], ALL)["bios"], ALL, f)

    def test_a_brand_source_a_bios_is_built_from_rebuilds_that_bios(self):
        inputs = {"neogeo": {"branding/options/src/brand_core.py"}, "ps1": set()}
        self.assertEqual(ci.plan(["branding/options/src/brand_core.py"], ALL, inputs=inputs), {"bios": ["neogeo"], "emu": ["neogeo"], "tests": True})
        self.assertEqual(ci.plan(["branding/options/src/make_options.py"], ALL, inputs=inputs)["bios"], [])   # not an input of any BIOS

    def test_real_bios_toml_lists_the_brand_source_of_the_boot_animation(self):
        root = os.path.join(HERE, "..", "..", "..")
        inputs = ci.build_inputs(root, ci.bios_dirs(root))
        self.assertIn("branding/options/src/brand_core.py", inputs["neogeo"])
        self.assertIn("branding/options/src/brand_core.py", inputs["a5200"])   # a5200 generates its character set and animation from the brand source too
        self.assertIn("branding/options/src/brand_core.py", inputs["coleco"])      # its boot screen is generated from the same sources
        self.assertEqual(ci.plan(["branding/options/src/brand_core.py"], ci.bios_dirs(root), inputs=inputs)["bios"], ["a5200", "a7800", "coleco", "fds", "neogeo", "ps1", "saturn"])   # a7800, fds, ps1 and saturn generate their boot animation from the brand source too

    def test_tools_alone_runs_only_tests(self):
        self.assertEqual(ci.plan(["tools/romfix/romfix.py"], ALL), {"bios": [], "emu": [], "tests": True})

    def test_tools_plus_bios(self):
        self.assertEqual(ci.plan(["tools/manifest/manifest.py", "ps1/x.S"], ALL), {"bios": ["ps1"], "emu": ["ps1"], "tests": True})

    def test_unknown_top_level_dir_is_not_a_bios(self):
        self.assertEqual(ci.plan(["testcarts/a.c", "LICENSE"], ALL), {"bios": [], "emu": [], "tests": True})

    def test_everything_flag(self):
        self.assertEqual(ci.plan([], ALL, everything=True), {"bios": ALL, "emu": ALL, "tests": True})

    def test_emu_runs_for_the_bios_a_testcart_change_belongs_to(self):
        self.assertEqual(ci.plan(["testcarts/neogeo/card.S"], ALL), {"bios": [], "emu": ["neogeo"], "tests": True})
        self.assertEqual(ci.plan(["testcarts/neogeo/golden/frames.json"], ALL)["emu"], ["neogeo"])

    def test_a_saturn_runner_change_boots_saturn(self):
        self.assertEqual(ci.plan(["tools/saturnrun/suites.py"], ALL + ["saturn"]), {"bios": [], "emu": ["saturn"], "tests": True})
        self.assertEqual(ci.plan(["tools/saturnrun/suites.py"], ALL)["emu"], [])

    def test_a_playstation_runner_change_boots_playstation(self):
        self.assertEqual(ci.plan(["tools/ps1run/run_jingle.py"], ALL + ["ps1"])["emu"], ["ps1"])
        self.assertEqual(ci.plan(["tools/ps1run/run_jingle.py"], [b for b in ALL if b != "ps1"])["emu"], [])

    def test_emu_runs_everywhere_when_the_runner_or_release_tool_changes(self):
        for f in ("tools/emuboot/runner.py", "tools/emuboot/pins.toml", "tools/release/release.py"):
            self.assertEqual(ci.plan([f], ALL), {"bios": [], "emu": ALL, "tests": True}, f)

    def test_emu_follows_the_bios_build_plan(self):
        self.assertEqual(ci.plan(["ps1/boot.S"], ALL)["emu"], ["ps1"])
        self.assertEqual(ci.plan(["check.sh"], ALL)["emu"], ALL)

    def test_unusable_base_means_everything(self):
        self.assertIsNone(ci.changed_files(".", ""))
        self.assertIsNone(ci.changed_files(".", "0" * 40))


class BiosDirsTest(unittest.TestCase):
    def test_planned_bios_is_not_built(self):
        import tempfile
        with tempfile.TemporaryDirectory() as root:
            for d, status in (("done", ""), ("soon", 'status = "planned"\n')):
                os.makedirs(os.path.join(root, d))
                open(os.path.join(root, d, "build.sh"), "w").close()
                open(os.path.join(root, d, "bios.toml"), "w").write("[bios]\nname = '%s'\n%s" % (d, status))
            self.assertEqual(ci.bios_dirs(root), ["done"])


if __name__ == "__main__":
    unittest.main()
