# SPDX-License-Identifier: MPL-2.0
"""The runner's own logic without an emulator: a fixed total whatever a BIOS does, and verdicts that never carry a value."""
import random
import unittest

from ps1run import framework as fw, host, suites

SECRET = 0x5EC12E7


def cases():
    def good(c):
        for _ in range(3):
            c.expect(True, 1)

    def valued(c):
        c.expect(True, c.m.value)
        c.expect(True, 2)

    def nothing(c):
        pass

    def boom(c):
        c.expect(True, 1)
        raise RuntimeError("address %08X" % SECRET)

    def recorded_only(c):
        c.expect(True, c.m.value)

    return [fw.Case("calls", "good", good), fw.Case("calls", "valued", valued), fw.Case("calls", "nothing", nothing), fw.Case("events", "boom", boom),
            fw.Case("state", "recorded", recorded_only, record_only=True)]


class Fake:
    """A machine that is always fresh; `value` is what this image answers."""

    def __init__(self, value):
        self.value = value

    def restore(self):
        pass


def executor(value=1, handoff=True):
    def run(bios, cell, todo, seed, fuzz):
        if not handoff:
            return {c.key: fw.Result([], "no hand-off") for c in todo}
        return {c.key: fw.run_case(Fake(value), c, cell, seed, fuzz) for c in todo}
    return run


CELLS = [("beetle", "na"), ("rearmed", "eu")]


class OneCore(unittest.TestCase):
    def test_a_check_only_one_core_can_run_counts_and_runs_in_that_cores_cells_alone(self):
        only, case = fw.collector()
        case("calls", "one core", core="beetle")(lambda c: c.expect(True))
        r = fw.self_test(b"", CELLS, only, execute=executor())
        self.assertEqual((r.total, r.failed), (1, 0))


class LeftOut(unittest.TestCase):
    def test_a_cell_a_check_leaves_out_is_neither_run_nor_counted(self):
        only, case = fw.collector()
        case("nodisc", "not there", not_in=(("rearmed", "eu"),))(lambda c: c.expect(True))
        r = fw.self_test(b"", CELLS, only, execute=executor())
        self.assertEqual((r.total, r.failed), (1, 0))

    def test_the_screen_checks_leave_out_the_one_cell_with_the_known_fault(self):
        left = sorted((c.key, c.not_in) for c in suites.CASES if c.not_in)
        cell = (("beetle", "eu"),)
        self.assertEqual(left, [("nodisc: lid open: its own screen by frame 600", cell), ("nodisc: lid open: the screen stays up", cell),
                                ("nodisc: unreadable disc: its own screen by frame 600", cell), ("nodisc: unreadable disc: the screen stays up", cell)])


class Totals(unittest.TestCase):
    def test_every_check_counts_in_every_cell(self):
        r = fw.self_test(b"", CELLS, cases(), execute=executor())
        self.assertEqual((r.total, r.failed), (8, 4))     # 4 judged checks x 2 cells; "nothing" and "boom" fail in both

    def test_a_bios_that_never_hands_off_fails_all_of_the_same_total(self):
        r = fw.self_test(b"", CELLS, cases(), execute=executor(handoff=False))
        self.assertEqual((r.total, r.failed), (8, 8))

    def test_a_check_a_child_never_reported_fails(self):
        r = fw.self_test(b"", CELLS, cases(), execute=lambda *a: {})
        self.assertEqual((r.total, r.failed), (8, 8))

    def test_an_exception_text_never_reaches_the_output(self):
        r = fw.self_test(b"", CELLS, cases(), execute=executor())
        self.assertNotIn("%08X" % SECRET, fw.format_report(r))
        self.assertIn("FAIL events: boom", fw.format_report(r))

    def test_wrong_inputs_are_numbered(self):
        def two_of_three(c):
            for ok in (False, True, False):
                c.expect(ok, SECRET)
        out = fw.format_report(fw.self_test(b"", CELLS[:1], [fw.Case("calls", "x", two_of_three)], execute=executor()))
        self.assertIn("beetle/na: 2 of 3 wrong, input 1, 3", out)
        self.assertNotIn(str(SECRET), out)


class Seeds(unittest.TestCase):
    def test_inputs_depend_on_seed_and_check_only(self):
        seen = []

        def draw(c):
            seen.append(c.rng.random())
            c.expect(True, 1)
        case = fw.Case("calls", "draw", draw)
        for value in (1, 2):
            fw.run_case(Fake(value), case, CELLS[0], 9, 4)
        fw.run_case(Fake(1), case, CELLS[1], 10, 4)
        self.assertEqual(seen[0], seen[1])
        self.assertNotEqual(seen[0], seen[2])


class Recompiler(unittest.TestCase):
    def test_its_cell_runs_only_the_checks_marked_for_it(self):
        def ok(c):
            c.expect(True)
        marked, plain = fw.Case("handoff", "marked", ok, drc=True), fw.Case("handoff", "plain", ok)
        cell = (host.DRC, "na")
        self.assertTrue(marked.runs_on(cell))
        self.assertFalse(plain.runs_on(cell))
        self.assertTrue(plain.runs_on(("rearmed", "na")))


if __name__ == "__main__":
    unittest.main()
