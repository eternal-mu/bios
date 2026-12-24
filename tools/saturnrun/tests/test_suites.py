# SPDX-License-Identifier: MPL-2.0
"""The judging and the CLI with the emulator replaced by canned runs."""
import contextlib
import io
import unittest
from unittest import mock

from saturnrun import host, model, saturnrun, suites
from saturnrun.layout import L
from saturnrun.tests.test_model import block, slots


def good_run(ents=None, hung=None):
    r = suites.DiscRun(entry_frame=375, first_read_frame=375, ready_frame=375, frames=375, block=block(), slots=slots())
    if ents is not None:
        results = []
        m = {}
        for fn, a0, a1, a2 in ents:
            name = model.FN_NAME[fn]
            if name in ("scu_ihr_get", "cpu_ihr_get"):
                results.append((m.get((name[:3], a0), 0x06000600), 0, 0, 0))
            elif name in ("scu_ihr_set", "cpu_ihr_set"):
                v = a1 or 0x06000600
                m[(name[:3], a0)] = v
                results.append((0, v, v, 0))
            elif name == "mask_set":
                m["mask"] = a0
                results.append((0, a0, 0, 0))
            elif name == "mask_chg":
                old = m.get("mask", 0)
                m["mask"] = ((old & a0) | a1) & 0xFFFFFFFF
                results.append((0, m["mask"], 0, old))
            else:
                results.append((0, 0, 0, 0))
        n = L.Q_MAX
        r.batches = [results[i:i + n] for i in range(0, len(results), n)] + [[(0, 1, 0, 0), (0, 0, 0, 0), (0, 1, 0, 0), (0, 0, 0, 0)]]
    return r


def names(checks, ok):
    return [c.name for c in checks if c.ok == ok]


class BootCheckTests(unittest.TestCase):
    def test_reached(self):
        c = suites.boot_checks(good_run())
        self.assertEqual(names(c, False), [])
        self.assertIn("375", c[0].detail)

    def test_no_handoff(self):
        c = suites.boot_checks(suites.DiscRun(frames=1800))
        self.assertEqual(len(c), 2)
        self.assertEqual(names(c, True), [])

    def test_entry_but_no_first_read(self):
        c = suites.boot_checks(suites.DiscRun(entry_frame=10, frames=1800))
        self.assertEqual([x.ok for x in c], [True, False])

    def test_a_crashed_core_is_one_failed_check(self):
        c = suites.boot_checks(suites.DiscRun(crashed="signal 11"))
        self.assertEqual([x.ok for x in c], [False, False])
        self.assertIn("signal 11", c[0].detail)

    def test_nodisc(self):
        ok = suites.nodisc_checks(suites.NoDiscRun(frames=900, first_picture=3, distinct=16, last_blank=False))
        self.assertEqual(names(ok, False), [])
        none = suites.nodisc_checks(suites.NoDiscRun(frames=900, first_picture=None, distinct=1))
        self.assertEqual(len(names(none, False)), 2)
        late = suites.nodisc_checks(suites.NoDiscRun(frames=900, first_picture=601, distinct=5))
        self.assertEqual(len(names(late, False)), 1)
        crashed = suites.nodisc_checks(suites.NoDiscRun(crashed="x"))
        self.assertEqual((len(crashed), names(crashed, True)), (len(ok), []))


class CallCheckTests(unittest.TestCase):
    def setUp(self):
        self.ents, self.tables, self.batches = suites.call_batches(30, 2)

    def test_batches_split_at_the_queue_size(self):
        self.assertEqual(sum(len(b) for b in self.batches), len(self.ents))
        big = suites.call_batches(400, 2)[2]
        self.assertTrue(all(len(b) <= L.Q_MAX for b in big))
        self.assertEqual(len(big), 3)

    def test_the_call_filter_keeps_only_those_calls(self):
        ents, _, _ = suites.call_batches(10, 1, ["mask_set"])
        self.assertEqual({model.FN_NAME[e[0]] for e in ents}, {"mask_set"})

    def test_a_well_behaved_bios_passes(self):
        c = suites.call_checks(good_run(self.ents), self.ents, len(self.batches))
        self.assertEqual(names(c, False), [])
        self.assertEqual(len(c), len(model.JUDGED) + 1)

    def test_a_wrong_result_names_the_call_and_input(self):
        r = good_run(self.ents)
        i = next(i for i, e in enumerate(self.ents) if model.FN_NAME[e[0]] == "mask_set")
        res = list(r.batches[0][i])
        res[1] ^= 1
        r.batches[0][i] = tuple(res)
        c = suites.call_checks(r, self.ents, len(self.batches))
        bad = [x for x in c if not x.ok]
        self.assertEqual([x.name for x in bad], ["call mask_set: documented result"])
        self.assertEqual(bad[0].differs[0], "input %d" % i)

    def test_a_hung_call_is_named(self):
        r = good_run(self.ents)
        r.batches = []
        r.hung, r.hung_at = 0, 3
        c = suites.call_checks(r, self.ents, len(self.batches))
        hung = [x for x in c if x.name == "calls: every call returns"][0]
        self.assertFalse(hung.ok)
        self.assertIn("stuck at call 3", hung.detail)
        self.assertIn(model.FN_NAME[self.ents[2][0]], hung.detail)

    def test_not_ready_keeps_the_same_checks_all_failed(self):
        c = suites.call_checks(suites.DiscRun(), self.ents, len(self.batches))
        self.assertEqual(len(c), len(model.JUDGED) + 1)
        self.assertEqual(names(c, True), [])

    def test_clock(self):
        n = len(self.batches)
        self.assertTrue(suites.clock_checks(good_run(self.ents), n)[0].ok)
        r = good_run(self.ents)
        r.batches[n] = [(0, 0, 0, 0)] * 4
        self.assertFalse(suites.clock_checks(r, n)[0].ok)
        r.batches = r.batches[:n]
        r.hung = n
        self.assertIn("did not return", suites.clock_checks(r, n)[0].detail)


class SelfTestTests(unittest.TestCase):
    def run_self_test(self, run, nodisc=None, **kw):
        nodisc = nodisc or suites.NoDiscRun(frames=900, first_picture=3, distinct=16)
        with mock.patch.object(suites, "boot_disc", return_value=run), mock.patch.object(suites, "boot_nodisc", return_value=nodisc):
            return suites.self_test(b"x" * 10, **kw)

    def test_the_total_is_fixed_whatever_happens(self):
        _, _, batches = suites.call_batches(20, 1)
        ents = suites.call_batches(20, 1)[0]
        good = self.run_self_test(good_run(ents))
        dead = self.run_self_test(suites.DiscRun(frames=1800), suites.NoDiscRun(crashed="x"))
        self.assertEqual(len(good), len(dead))
        self.assertEqual(names(good, False), [])
        self.assertEqual(names(dead, True), [])

    def test_calls_none_leaves_the_call_checks_out(self):
        c = self.run_self_test(good_run([]), calls=())
        self.assertFalse([x for x in c if x.name.startswith("call ")])


class StageTests(unittest.TestCase):
    def track(self, stages):
        t = suites.StageTracker()
        for f, s in enumerate(stages, 1):
            t.see(f, s)
        return t.entry_frame, t.first_read_frame

    def test_the_stages_in_order(self):
        self.assertEqual(self.track([0, 0, L.STAGE_ENTRY, L.STAGE_FIRST_READ, L.STAGE_SNAPSHOT]), (3, 4))

    def test_memory_the_bios_used_itself_is_no_entry(self):
        self.assertEqual(self.track([0x06001234, 0xFFFFFFFF, 0]), (None, None))
        self.assertEqual(self.track([L.STAGE_SNAPSHOT, 0x1234, 0, L.STAGE_ENTRY, L.STAGE_READY]), (4, 5))


class FormatTests(unittest.TestCase):
    def test_shape(self):
        out = suites.format_results([model.Check("a", True), model.Check("b", False, "why", ["x", "y"])])
        self.assertEqual(out.splitlines(), ["PASS a", "FAIL b", "    note: why", "    differs: x", "    differs: y", "2 checks, 1 failed"])


class CliTests(unittest.TestCase):
    def run_cli(self, argv, **patches):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = saturnrun.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_self_test_exit_code_follows_the_checks(self):
        with tempfile_bios() as p, mock.patch.object(suites, "self_test", return_value=[model.Check("a", True)]) as st:
            code, out, _ = self.run_cli(["self-test", "--bios", p, "--fuzz", "7", "--seed", "3", "--calls", "mask_set,mask_chg"])
            self.assertEqual(code, 0)
            self.assertEqual(st.call_args[0][1:4], (7, 3, ["mask_set", "mask_chg"]))
        with tempfile_bios() as p, mock.patch.object(suites, "self_test", return_value=[model.Check("a", False)]):
            self.assertEqual(self.run_cli(["self-test", "--bios", p])[0], 1)

    def test_unknown_call_name_is_refused(self):
        with tempfile_bios() as p:
            with self.assertRaises(SystemExit):
                self.run_cli(["self-test", "--bios", p, "--calls", "nope"])

    def test_no_checks_at_all_is_a_failure(self):
        with tempfile_bios() as p, mock.patch.object(suites, "self_test", return_value=[]):
            self.assertEqual(self.run_cli(["self-test", "--bios", p])[0], 1)

    def test_missing_disc_is_a_usage_error_not_a_traceback(self):
        with tempfile_bios() as p, mock.patch.object(suites, "self_test", side_effect=host.HostError("no test disc at x")):
            code, _, err = self.run_cli(["self-test", "--bios", p])
            self.assertEqual(code, 2)
            self.assertIn("no test disc", err)

    def test_no_command_prints_help(self):
        self.assertEqual(self.run_cli([])[0], 2)

@contextlib.contextmanager
def tempfile_bios(data=b"x"):
    import os
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "bios.bin")
        with open(p, "wb") as f:
            f.write(data)
        yield p


if __name__ == "__main__":
    unittest.main()
