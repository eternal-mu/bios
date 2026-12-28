# SPDX-License-Identifier: MPL-2.0
"""The Saturn boot check: tools/saturnrun's suites as emuboot runs. The suites are faked here; no emulator or image is needed."""
import contextlib
import io
import os
import tempfile
import unittest
from unittest import mock

from emuboot import cli, picture, provision, runner, saturn, trace
from saturnrun import host, model, run_jingle, suites


def tree(root, status="", image=True):
    os.makedirs(os.path.join(root, "saturn", "prebuilt"), exist_ok=True)
    with open(os.path.join(root, "saturn", "bios.toml"), "w") as f:
        f.write('[bios]\nname = "saturn"\n%s\n[[image]]\nfile = "saturn.bin"\ndefault = true\n' % status)
    if image:
        with open(os.path.join(root, "saturn", "prebuilt", "saturn.bin"), "wb") as f:
            f.write(b"IMG")


def checks(*ok):
    return [model.Check("check %d" % i, good, "detail %d" % i) for i, good in enumerate(ok)]


class SaturnCellTest(unittest.TestCase):
    def run_cell(self, self_test, play, back=lambda run: [], jingle=lambda bios, core: checks(True)):
        with tempfile.TemporaryDirectory() as r:
            tree(r)
            with mock.patch.object(suites, "self_test", self_test), mock.patch.object(suites, "boot_play", lambda bios, core=None: (bios, core)), \
                    mock.patch.object(suites, "play_checks", play), mock.patch.object(suites, "boot_back", lambda bios, core=None: (bios, core)), \
                    mock.patch.object(suites, "back_checks", back), mock.patch.object(run_jingle, "check", jingle), mock.patch.object(saturn, "screen_shot", lambda bios, core: (bios, core)), \
                    mock.patch.object(picture, "check_modern", lambda shot, spec: trace.Check("picture", shot[0] == b"IMG", "drawn")):
                items, notes = saturn.items(r)
                return items, notes, runner.execute(items, {}, log=lambda line: None)

    def test_the_image_runs_the_self_test_and_the_play_disc(self):
        items, notes, res = self.run_cell(lambda bios, *a, core=None, **k: checks(True, bios == b"IMG", core in ("beetle", "yaba")),
                                          lambda run: checks(run[0] == b"IMG" and run[1] in ("beetle", "yaba")))
        self.assertEqual(notes, [])
        self.assertEqual([(i.emu, i.image, i.case) for i in items], [(e, "saturn.bin", c) for e in ("beetle_saturn", "yabasanshiro") for c in ("self-test", "play", "picture", "jingle")])
        self.assertEqual([r.outcome.ok for r in res], [True] * 8)
        self.assertEqual([c.id for c in res[0].outcome.checks], ["check 0", "check 1", "check 2"])

    def test_the_play_run_also_judges_the_return_disc(self):
        _, _, res = self.run_cell(lambda *a, **k: checks(True), lambda run: [model.Check("reads", True)],
                                  lambda run: [model.Check("return", run[0] == b"IMG" and run[1] in ("beetle", "yaba"))])
        self.assertEqual([c.id for c in res[1].outcome.checks], ["reads", "return"])
        self.assertEqual([c.id for c in res[2].outcome.checks], ["picture"])
        self.assertTrue(res[1].outcome.ok)

    def test_each_core_judges_the_sound_of_the_startup(self):
        _, _, res = self.run_cell(lambda *a, **k: checks(True), lambda run: checks(True), jingle=lambda bios, core: checks(bios == b"IMG" and core in ("beetle", "yaba"), False))
        self.assertEqual([r.outcome.ok for r in res], [True, True, True, False, True, True, True, False])

    def test_one_failed_check_fails_its_run_and_names_it(self):
        _, _, res = self.run_cell(lambda *a, **k: checks(True, False), lambda run: checks(True))
        self.assertEqual([r.outcome.ok for r in res], [False, True, True, True, False, True, True, True])
        self.assertEqual(runner.first_failure(res[0].outcome), "check 1: detail 1")

    def test_a_check_a_core_cannot_judge_is_reported_not_judged_and_is_no_pass(self):
        play = [model.Check("saves", False, na="no saves on this build"), model.Check("reads", True)]
        _, _, res = self.run_cell(lambda *a, **k: checks(True), lambda run: play)
        v = res[1].outcome
        self.assertEqual([(c.ok, c.na) for c in v.checks], [(False, "no saves on this build"), (True, "")])
        self.assertTrue(v.ok)                                                   # the judged check passed
        self.assertEqual(v.to_dict()["checks"][0]["na"], "no saves on this build")
        self.assertEqual(runner.first_failure(v), "")
        summary = runner.summary_markdown("t", res, [])
        self.assertIn("Not judged: yabasanshiro saturn play: saves (no saves on this build)", summary)

    def test_a_run_with_nothing_judged_fails(self):
        _, _, res = self.run_cell(lambda *a, **k: checks(True), lambda run: [model.Check("saves", False, na="why")])
        self.assertFalse(res[1].outcome.ok)

    def test_a_suite_without_checks_fails(self):
        _, _, res = self.run_cell(lambda *a, **k: [], lambda run: checks(True))
        self.assertFalse(res[0].outcome.ok)

    def test_a_host_error_fails_the_run_with_the_reason(self):
        def refused(*a, **k):
            raise host.HostError("the core refused to start")

        _, _, res = self.run_cell(refused, lambda run: checks(True))
        self.assertEqual(runner.first_failure(res[0].outcome), "boot: the core refused to start")
        self.assertTrue(res[1].outcome.ok)

    def test_planned_or_unbuilt_is_skipped_not_failed(self):
        for kw in ({"status": 'status = "planned"'}, {"image": False}):
            with tempfile.TemporaryDirectory() as r:
                tree(r, **kw)
                items, notes = saturn.items(r)
            self.assertEqual(items, [])
            self.assertTrue(notes[0].startswith("SKIPPED"), notes)

    def test_matrix_saturn_exits_by_the_outcomes(self):
        for good, code in ((True, 0), (False, 1)):
            with tempfile.TemporaryDirectory() as r:
                tree(r)
                with mock.patch.object(runner, "root_dir", lambda: r), mock.patch.object(suites, "self_test", lambda *a, **k: checks(good)), \
                        mock.patch.object(suites, "boot_play", lambda *a, **k: None), mock.patch.object(suites, "play_checks", lambda run: checks(True)), \
                        mock.patch.object(suites, "boot_back", lambda *a, **k: None), mock.patch.object(suites, "back_checks", lambda run: []), mock.patch.object(run_jingle, "check", lambda *a: checks(True)), \
                        mock.patch.object(saturn, "screen_shot", lambda bios, core: None), mock.patch.object(picture, "check_modern", lambda *a: trace.Check("picture", True)), \
                        mock.patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": ""}), contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(cli.main(["matrix", "saturn"]), code)

    def test_fetch_and_the_cache_key_use_the_pinned_core(self):
        self.assertEqual(runner.EMUS_FOR["saturn"], ["beetle_saturn", "yabasanshiro"])
        self.assertEqual(runner.pin_key("saturn"), "-".join(n + provision.pins()[n]["commit"][:12] for n in runner.EMUS_FOR["saturn"]))


if __name__ == "__main__":
    unittest.main()
