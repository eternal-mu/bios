# SPDX-License-Identifier: MPL-2.0
import json
import os
import struct
import tempfile
import textwrap
import unittest
import zipfile

from emuboot import generic, runner
from emuboot.trace import Probe, Snap, Trace

PROBE = Probe(8, lambda r: r[0:2] == b"HO", lambda r: r[2:3] == b"P", lambda r: struct.unpack(">H", r[4:6])[0])


def blk(up=True, ok=False, ticks=0):
    return (b"HO" if up else b"\0\0") + (b"P" if ok else b"\0") + b"\0" + struct.pack(">H", ticks) + b"\0\0"


class FakeEmulator:
    """Stands in for a real emulator: a scripted behaviour per image name."""

    def __init__(self, behaviour="boots"):
        self.behaviour = behaviour

    def __call__(self, tmp):
        t = Trace("fake", frames_run=100)
        for f in range(5, 101, 5):
            if self.behaviour == "boots":
                r = blk(f >= 20, f >= 30, max(0, f - 20))
            elif self.behaviour == "never_hands_off":
                r = blk(False)
            else:                                                    # reset loop: the board restarts every 10 frames
                r = blk(False) if f % 10 == 0 else blk(True, False, 3)
            t.snaps.append(Snap(f, r, "dg%d" % f if f in (10, 100) else None))
        t.shots = {10: (2, 1, bytes([0, 0, 255, 255] * 2))}
        return t


def item(name, behaviour="boots", keys=(10, 100)):
    return runner.Item("fake " + name, "fake", name, "plain", FakeEmulator(behaviour), PROBE, 100, 40, keys)


class ExecuteTest(unittest.TestCase):
    def run_items(self, items, golden=None, record=False, artifacts=None):
        lines = []
        res = runner.execute(items, {} if golden is None else golden, record, artifacts, log=lines.append)
        return res, lines

    def test_golden_missing_fails_then_recording_fills_it_and_a_second_run_passes(self):
        golden = {}
        res, _ = self.run_items([item("a.bin")], golden)
        self.assertFalse(res[0].outcome.ok)
        res, _ = self.run_items([item("a.bin")], golden, record=True)
        self.assertTrue(res[0].outcome.ok)
        self.assertEqual(golden, {"fake": {"a.bin": {"plain": {"10": "dg10", "100": "dg100"}}}})
        res, _ = self.run_items([item("a.bin")], golden)
        self.assertTrue(res[0].outcome.ok)

    def test_a_changed_golden_fails(self):
        golden = {"fake": {"a.bin": {"plain": {"10": "dg10", "100": "different"}}}}
        res, lines = self.run_items([item("a.bin")], golden)
        self.assertFalse(res[0].outcome.ok)
        self.assertIn("frame 100", lines[0])

    def test_recording_never_records_a_run_that_failed_its_boot_checks(self):
        golden = {}
        res, _ = self.run_items([item("a.bin", "never_hands_off")], golden, record=True)
        self.assertFalse(res[0].outcome.ok)
        self.assertEqual(golden, {})

    def test_reset_loop_and_no_handoff_both_fail(self):
        res, _ = self.run_items([item("loop.bin", "reset_loop", ()), item("dead.bin", "never_hands_off", ())])
        self.assertEqual([r.outcome.ok for r in res], [False, False])

    def test_no_key_frames_means_no_golden_needed(self):
        res, _ = self.run_items([item("a.bin", "boots", ())])
        self.assertTrue(res[0].outcome.ok)

    def test_failure_writes_png_frames_and_the_outcome_only_for_failing_runs(self):
        with tempfile.TemporaryDirectory() as d:
            self.run_items([item("good.bin", "boots", ()), item("bad.bin", "never_hands_off", ())], artifacts=d)
            self.assertEqual(os.listdir(d), ["fake-bad-plain"])
            files = sorted(os.listdir(os.path.join(d, "fake-bad-plain")))
            self.assertEqual(files, ["frame-010.png", "outcome.json"])
            self.assertFalse(json.load(open(os.path.join(d, "fake-bad-plain", "outcome.json")))["ok"])

    def test_summary_lists_each_run_and_counts_failures(self):
        res, _ = self.run_items([item("a.bin", "boots", ()), item("b.bin", "never_hands_off", ())])
        text = runner.summary_markdown("emu boot: fake", res, ["a note"])
        self.assertIn("- a note", text)
        self.assertIn("| fake | `a.bin` | plain | ok |", text)
        self.assertIn("| fake | `b.bin` | plain | **FAIL** |", text)
        self.assertIn("2 runs, 1 failed", text)


class DropinTest(unittest.TestCase):
    def dist(self, d, containers):
        data = {"version": "1.0.0", "zips": {"stable": "reliabios-1.0.0.zip", "unstable": "reliabios-unstable-1.0.0.zip"}, "images": []}
        if containers:
            data["containers"] = containers
        json.dump(data, open(os.path.join(d, "release.json"), "w"))
        with zipfile.ZipFile(os.path.join(d, "reliabios-1.0.0.zip"), "w") as z:
            z.writestr("neogeo.zip", b"inner")
            z.writestr("aes.zip", b"inner2")

    def test_a_release_without_containers_is_skipped_with_a_visible_notice(self):
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as t:
            self.dist(d, [])
            items, notes = runner.dropin_items(runner.root_dir(), d, t)
        self.assertEqual(items, [])
        self.assertTrue(notes[0].startswith("SKIPPED"))

    def test_a_container_only_the_unstable_zip_holds_is_not_booted(self):
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as t:
            self.dist(d, [{"container": "neogeo.zip", "path": "neogeo.zip", "system": "mvs", "zips": ["reliabios-unstable-1.0.0.zip"]}])
            items, notes = runner.dropin_items(runner.root_dir(), d, t)
        self.assertEqual(items, [])
        self.assertTrue(notes[0].startswith("SKIPPED"))

    def test_each_container_is_booted_on_every_region_in_geolith_and_once_in_mame(self):
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as t:
            self.dist(d, [{"container": "neogeo.zip", "path": "neogeo.zip", "system": "mvs"}, {"container": "aes.zip", "path": "aes.zip", "system": "aes"}])
            items, notes = runner.dropin_items(runner.root_dir(), d, t)
            labels = [i.label for i in items]
            self.assertTrue(os.path.isfile(os.path.join(t, "dropin-neogeo", "neogeo.zip")))
        self.assertEqual(notes, [])
        self.assertEqual(len(items), 2 * (4 + 1))
        self.assertIn("mame aes.zip eu", labels)
        self.assertIn("geolith neogeo.zip jp", labels)


class GenericTest(unittest.TestCase):
    def write(self, root, rel, text=b""):
        p = os.path.join(root, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, "wb").write(text if isinstance(text, bytes) else text.encode())

    def bios(self, root, planned, with_image=True, with_cart=True, with_probe=True):
        self.write(root, "cv/bios.toml", '[bios]\nname = "cv"\nroot_name = "cv.rom"\n%s\n[[image]]\nfile = "cv.bin"\ndefault = true\n' % ('status = "planned"' if planned else ""))
        if with_image:
            self.write(root, "cv/prebuilt/cv.bin", b"\0" * 16)
        if with_cart:
            self.write(root, "testcarts/cv/prebuilt/test.rom", b"\0" * 16)
        if with_probe:
            self.write(root, "testcarts/cv/probe.toml", textwrap.dedent("""
                [probe]
                offset = 48
                size = 8
                handoff = { at = 0, min = 1 }
                pass = { at = 0, equals = "03" }
                ticks = { at = 1, size = 2, endian = "little" }
            """))

    def test_a_planned_bios_is_skipped(self):
        with tempfile.TemporaryDirectory() as r:
            self.bios(r, planned=True)
            plans, why = generic.plan_for(r, "cv", "cv/prebuilt/*.rom", ["core"])
        self.assertEqual(plans, [])
        self.assertIn("planned", why)

    def test_no_cart_or_no_probe_or_no_image_is_skipped_not_failed(self):
        for kw in ({"with_cart": False}, {"with_probe": False}, {"with_image": False}):
            with tempfile.TemporaryDirectory() as r:
                self.bios(r, planned=False, **kw)
                plans, why = generic.plan_for(r, "cv", "cv/prebuilt/*.rom", ["core"])
            self.assertEqual(plans, [])
            self.assertTrue(why)

    def test_a_ready_bios_gets_one_plan_per_core_with_the_image_under_its_root_name(self):
        with tempfile.TemporaryDirectory() as r:
            self.bios(r, planned=False)
            plans, why = generic.plan_for(r, "cv", "cv/prebuilt/*.rom", ["a", "b"])
        self.assertIsNone(why)
        self.assertEqual([p.core for p in plans], ["a", "b"])
        self.assertEqual(list(plans[0].sysdir_files), ["cv.rom"])
        self.assertEqual(plans[0].offset, 48)

    def test_an_image_with_its_own_root_name_is_also_placed_in_the_system_folder_under_its_own_name(self):
        with tempfile.TemporaryDirectory() as r:
            self.bios(r, planned=False)
            with open(os.path.join(r, "cv/bios.toml"), "a") as f:
                f.write('\n[[image]]\nfile = "font.bin"\nroot_name = "font.bin"\n\n[[image]]\nfile = "other.bin"\n')
            self.write(r, "cv/prebuilt/font.bin", b"F" * 4)
            self.write(r, "cv/prebuilt/other.bin", b"O" * 4)
            plans, why = generic.plan_for(r, "cv", "cv/prebuilt/*.rom", ["core"])
        self.assertIsNone(why)
        self.assertEqual(sorted(plans[0].sysdir_files), ["cv.rom", "font.bin"])
        self.assertEqual(plans[0].sysdir_files["font.bin"], b"F" * 4)

    def test_a_second_root_image_that_was_not_built_is_a_skip_not_a_crash(self):
        with tempfile.TemporaryDirectory() as r:
            self.bios(r, planned=False)
            with open(os.path.join(r, "cv/bios.toml"), "a") as f:
                f.write('\n[[image]]\nfile = "font.bin"\nroot_name = "font.bin"\n')
            plans, why = generic.plan_for(r, "cv", "cv/prebuilt/*.rom", ["core"])
        self.assertEqual(plans, [])
        self.assertIn("font.bin", why)

    def test_an_image_that_has_a_run_of_its_own_is_not_also_in_the_default_runs_folder(self):
        with tempfile.TemporaryDirectory() as r:
            self.bios(r, planned=False)
            with open(os.path.join(r, "cv/bios.toml"), "a") as f:
                f.write('\n[[image]]\nfile = "pal.bin"\nroot_name = "cv-pal.rom"\n')
            self.write(r, "cv/prebuilt/pal.bin", b"P" * 4)
            self.write(r, "testcarts/cv/prebuilt/pal.rom", b"\0" * 16)
            more = [{"case": "boot-pal", "cart": "cv/prebuilt/pal.rom", "image": "pal.bin", "root_name": "cv-pal.rom"}]
            plans, why = generic.plan_for(r, "cv", "cv/prebuilt/test.rom", ["core"], more_images=more)
        self.assertIsNone(why)
        self.assertEqual([sorted(p.sysdir_files) for p in plans], [["cv.rom"], ["cv-pal.rom"]])

    def test_the_old_root_file_key_is_no_longer_read(self):
        with tempfile.TemporaryDirectory() as r:
            self.bios(r, planned=False)
            with open(os.path.join(r, "cv/bios.toml"), "a") as f:
                f.write('\n[[image]]\nfile = "font.bin"\nroot_file = true\n')
            self.write(r, "cv/prebuilt/font.bin", b"F" * 4)
            plans, why = generic.plan_for(r, "cv", "cv/prebuilt/*.rom", ["core"])
        self.assertEqual(list(plans[0].sysdir_files), ["cv.rom"])

    def test_two_images_sharing_a_root_name_is_a_skip_with_the_reason(self):
        with tempfile.TemporaryDirectory() as r:
            self.bios(r, planned=False)
            with open(os.path.join(r, "cv/bios.toml"), "a") as f:
                f.write('\n[[image]]\nfile = "font.bin"\nroot_name = "cv.rom"\n')
            plans, why = generic.plan_for(r, "cv", "cv/prebuilt/*.rom", ["core"])
        self.assertEqual(plans, [])
        self.assertIn("listed twice", why)

    def test_a_second_image_with_its_own_cart_and_file_name_is_one_more_plan_per_core(self):
        extra = [{"case": "boot-pal", "cart": "cv/prebuilt/pal.rom", "image": "cv-pal.bin", "root_name": "cv-pal.rom"}]
        with tempfile.TemporaryDirectory() as r:
            self.bios(r, planned=False)
            plans, why = generic.plan_for(r, "cv", "cv/prebuilt/test.rom", ["a", "b"], None, extra)
            self.assertEqual(plans, [])                       # the second image is not there yet: skipped with a reason, never half a matrix
            self.assertIn("boot-pal", why)
            self.write(r, "cv/prebuilt/cv-pal.bin", b"\1" * 16)
            self.write(r, "testcarts/cv/prebuilt/pal.rom", b"\0" * 16)
            plans, why = generic.plan_for(r, "cv", "cv/prebuilt/test.rom", ["a", "b"], None, extra)
        self.assertIsNone(why)
        self.assertEqual([(p.core, p.case, list(p.sysdir_files)) for p in plans],
                         [("a", "boot", ["cv.rom"]), ("b", "boot", ["cv.rom"]), ("a", "boot-pal", ["cv-pal.rom"]), ("b", "boot-pal", ["cv-pal.rom"])])
        self.assertTrue(plans[2].cart.endswith("pal.rom"))

    def test_the_probe_can_ask_for_the_nmi_to_be_enabled(self):
        for extra, want in (("", None), ("nmi = 0xE0\n", 0xE0)):
            with tempfile.TemporaryDirectory() as r:
                self.bios(r, planned=False)
                p = os.path.join(r, "testcarts/cv/probe.toml")
                open(p, "a").write(extra)
                plans, why = generic.plan_for(r, "cv", "cv/prebuilt/*.rom", ["core"])
            self.assertIsNone(why)
            self.assertEqual(plans[0].nmi, want)

    def test_probe_from_toml(self):
        pr = generic.probe_from_toml({"size": 8, "handoff": {"at": 0, "min": 1}, "pass": {"at": 0, "equals": "03"}, "ticks": {"at": 1, "size": 2, "endian": "little"}})
        self.assertFalse(pr.handed_off(b"\0" * 8))
        self.assertTrue(pr.handed_off(b"\x01" + b"\0" * 7))
        self.assertTrue(pr.passed(b"\x03" + b"\0" * 7))
        self.assertFalse(pr.passed(b"\x02" + b"\0" * 7))
        self.assertEqual(pr.ticks(b"\x01\x34\x12" + b"\0" * 5), 0x1234)

    def test_probe_handoff_max_ignores_a_power_up_pattern(self):
        pr = generic.probe_from_toml({"size": 8, "handoff": {"at": 0, "min": 1, "max": 3}, "pass": {"at": 0, "equals": "03"}, "ticks": {"at": 1}})
        self.assertFalse(pr.handed_off(b"\xFF" * 8))
        self.assertFalse(pr.handed_off(b"\x04" + b"\0" * 7))
        for stage in (1, 2, 3):
            self.assertTrue(pr.handed_off(bytes([stage]) + b"\0" * 7))


class RealTreeTest(unittest.TestCase):
    def test_the_repo_s_planned_systems_are_skipped_today(self):
        root = runner.root_dir()
        for bios in ("lynx", "intv"):
            items, notes = runner.generic_items(root, bios)
            self.assertEqual(items, [], bios)
            self.assertTrue(notes[0].startswith("SKIPPED"), bios)

    def test_fetch_and_matrix_skip_a_bios_with_no_emulator_boot_check(self):
        import contextlib
        import io
        from emuboot import cli
        for argv in (["fetch", "intv"], ["matrix", "intv"]):
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                code = cli.main(argv)
            self.assertEqual(code, 0, argv)
            self.assertIn("SKIPPED", out.getvalue(), argv)

    def test_the_7800_boot_checks_are_defined_and_live_now_the_bios_is_built(self):
        self.assertEqual(runner.EMUS_FOR["a7800"], ["prosystem"])
        self.assertEqual([e["case"] for e in runner.GENERIC["a7800"]["extra"]], ["boot-pal"])
        items, notes = runner.generic_items(runner.root_dir(), "a7800")
        self.assertEqual(sorted(i.case for i in items), ["boot", "boot-pal", "jingle", "picture"])
        self.assertEqual(notes, [])

    def test_the_fds_boot_check_is_live_now_the_bios_is_built(self):
        self.assertEqual(runner.EMUS_FOR["fds"], ["fceumm", "mesen_nes", "arq_nes"])
        items, notes = runner.generic_items(runner.root_dir(), "fds")
        self.assertEqual([i.case for i in items], ["boot", "boot", "picture", "picture", "save", "save", "save", "stack", "stack", "stack", "jingle", "jingle"])
        self.assertEqual(notes, [])

    def test_every_emulator_a_bios_needs_has_a_pin(self):
        from emuboot import provision
        pins = provision.pins()
        for bios, names in runner.EMUS_FOR.items():
            for n in names:
                self.assertIn(n, pins)
        for n, p in pins.items():
            if "assets" in p:          # a released library: a version and a checksum for each machine's download
                self.assertTrue(p["version"] and all(len(a["sha256"]) == 64 for a in p["assets"].values()), n)
            else:
                self.assertTrue(len(p.get("commit", p.get("version", ""))) >= 7, n)

    def test_a_bios_with_no_emulator_boot_check_has_an_empty_pin_key(self):
        self.assertEqual(runner.pin_key("a_bios_without_one"), "")

    def test_the_a5200_pin_key_names_its_core_commit(self):
        self.assertIn(runner.provision.pins()["a5200"]["commit"][:12], runner.pin_key("a5200"))

    def test_the_pin_key_changes_with_the_commit(self):
        self.assertIn(runner.provision.pins()["geolith"]["commit"][:12], runner.pin_key("neogeo"))


CORE_A5200 = os.path.join(runner.provision.core_dir("a5200"), "a5200_libretro.so")


CORE_PROSYSTEM = os.path.join(runner.provision.core_dir("prosystem"), "prosystem_libretro.so")


@unittest.skipUnless(os.path.exists(CORE_PROSYSTEM), "prosystem core not built")
class A7800BootCheckTest(unittest.TestCase):
    """The 7800 boot check really boots each region's image, and `check.sh --emu a7800` runs that BIOS and no other (the argument was once dropped, and the
    last BIOS's summary, "1 runs, 0 s", was read as the 7800's)."""

    def plans(self):
        g = runner.GENERIC["a7800"]
        plans, why = generic.plan_for(runner.root_dir(), "a7800", g["cart"], ["prosystem"], None, g["extra"], bios_in_ram=True)
        self.assertIsNone(why)
        return plans

    def outcome(self, plan, mode):
        """ok of one run in a fresh process (the core keeps global state, so a run after another can look different): mode real, none (no BIOS file) or zero (a blank image)."""
        import subprocess
        import sys
        code = ("import sys, dataclasses, tempfile\n"
                "from emuboot import generic, runner\n"
                "from emuboot.trace import Spec, judge\n"
                "g = runner.GENERIC['a7800']\n"
                "plans, why = generic.plan_for(runner.root_dir(), 'a7800', g['cart'], ['prosystem'], None, g['extra'], bios_in_ram=True)\n"
                "p = [p for p in plans if p.case == sys.argv[1]][0]\n"
                "files = p.sysdir_files if sys.argv[2] == 'real' else ({} if sys.argv[2] == 'none' else {k: bytes(len(v)) for k, v in p.sysdir_files.items()})\n"
                "q = dataclasses.replace(p, sysdir_files=files)\n"
                "with tempfile.TemporaryDirectory() as t: tr = generic.run_plan(q, t)\n"
                "print('OK' if judge(tr, q.probe, Spec(q.frames, q.frames // 2)).ok else 'FAIL')\n")
        r = subprocess.run([sys.executable, "-W", "ignore", "-c", code, plan.case, mode], capture_output=True, text=True, cwd=os.path.join(runner.root_dir(), "tools"), env=dict(os.environ, PYTHONPATH="."))
        return r.stdout.strip() == "OK"

    def test_each_region_boots_its_image_and_the_cart_is_handed_off(self):
        plans = self.plans()
        self.assertEqual(sorted(p.case for p in plans), ["boot", "boot-pal"])
        for p in plans:
            self.assertTrue(self.outcome(p, "real"), p.case)

    def test_a_missing_or_blank_bios_fails_the_boot_check(self):
        for p in self.plans():
            self.assertFalse(self.outcome(p, "none"), p.case)     # the core then runs the cart directly: a false pass unless the check proves the BIOS was read
            self.assertFalse(self.outcome(p, "zero"), p.case)

    def test_check_sh_emu_runs_only_the_bios_it_is_given(self):
        import subprocess
        r = subprocess.run(["bash", os.path.join(runner.root_dir(), "check.sh"), "--emu", "a7800"], capture_output=True, text=True, timeout=600)
        self.assertEqual(r.returncode, 0, r.stdout[-400:] + r.stderr[-400:])
        steps = [l for l in r.stdout.splitlines() if l.startswith("== ")]
        self.assertEqual(steps, ["== a7800: emulator boot checks"])
        self.assertIn("4 runs, 0 failed", r.stdout)


class A5200StateReadTest(unittest.TestCase):
    """The a5200 core has no RAM pointer, so the result block comes from the savestate's memory image (a5200state.py)."""

    def test_the_probe_names_the_state_source(self):
        self.assertTrue(generic.tomllib.loads(open(os.path.join(runner.root_dir(), "testcarts", "a5200", "probe.toml")).read())["probe"]["source"] == "state")

    def test_the_plan_reads_from_the_state_and_carries_the_core_option(self):
        plans, why = generic.plan_for(runner.root_dir(), "a5200", runner.GENERIC["a5200"]["cart"], ["a5200"], runner.GENERIC["a5200"]["options"])
        self.assertIsNone(why)
        self.assertEqual((plans[0].source, plans[0].offset, plans[0].probe.size), ("state", 1024, 32))
        self.assertEqual(list(plans[0].sysdir_files), ["5200.rom"])

    @unittest.skipUnless(os.path.exists(CORE_A5200), "a5200 core not built")
    def test_the_committed_image_boots_the_entry_probe_to_stage_3(self):
        items, notes = runner.generic_items(runner.root_dir(), "a5200")
        self.assertEqual(notes, [])
        res = runner.execute(items, {}, log=lambda *a: None)
        self.assertTrue(all(r.outcome.ok for r in res), [runner.first_failure(r.outcome) for r in res])

    @unittest.skipUnless(os.path.exists(CORE_A5200), "a5200 core not built")
    def test_an_image_that_never_starts_the_cart_fails_not_passes(self):
        plans, _ = generic.plan_for(runner.root_dir(), "a5200", runner.GENERIC["a5200"]["cart"], ["a5200"], runner.GENERIC["a5200"]["options"])
        bad = plans[0]
        bad.sysdir_files = {"5200.rom": bytes(2048)}
        with tempfile.TemporaryDirectory() as t:
            tr = generic.run_plan(bad, t, frames=40)
        self.assertFalse(runner.judge(tr, bad.probe, runner.Spec(40, 20)).ok)

    @unittest.skipUnless(os.path.exists(CORE_A5200), "a5200 core not built")
    def test_a_missing_image_is_a_crash_not_a_run_on_the_cores_built_in_os(self):
        plans, _ = generic.plan_for(runner.root_dir(), "a5200", runner.GENERIC["a5200"]["cart"], ["a5200"], runner.GENERIC["a5200"]["options"])
        bad = plans[0]
        bad.sysdir_files = {"5200.rom": b"\0" * 100}
        with tempfile.TemporaryDirectory() as t:
            tr = generic.run_plan(bad, t, frames=40)
        self.assertTrue(tr.crashed)


if __name__ == "__main__":
    unittest.main()
