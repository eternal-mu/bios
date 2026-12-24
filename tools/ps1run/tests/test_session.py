# SPDX-License-Identifier: MPL-2.0
"""What every check starts from, and the checks that judge nothing."""
import unittest

from ps1run import framework as fw
from ps1run import session, suites


class Machine:
    def __init__(self):
        self.events = []

    def boot(self):
        self.events.append("boot")

    def call(self, table, number, *args):
        self.events.append(("call", table, number) + args)
        return 0

    def save(self):
        self.events.append("save")


class Handoff(unittest.TestCase):
    def test_the_exit_hook_is_reset_between_the_hand_off_and_the_saved_state(self):
        m = Machine()
        session.ready(m)
        self.assertEqual(m.events, ["boot", ("call", 0xb0, 0x18), "save"])


class Patching(unittest.TestCase):
    def test_every_patch_check_gets_a_boot_of_its_own_up_to_the_hand_off(self):
        checks = [c for c in suites.CASES if c.suite == "patches"]
        self.assertTrue(checks)
        self.assertEqual({c.boot for c in checks}, {"fresh"})
        self.assertIn("fresh", session.STARTS_AT_HANDOFF)


class NotJudging(unittest.TestCase):
    def test_the_checks_that_call_what_never_returns_are_listed_as_not_judging(self):
        keys = sorted(c.key for c in suites.CASES if c.unjudged)
        self.assertEqual(keys, ["calls: A0:52 GetSysSp", "cdfiles: a second _96_init (A0:54), then open a file",
                                "cdfiles: a second _96_init (A0:71), then open a file"])

    def test_they_are_neither_run_nor_counted_and_are_listed(self):
        cases, case = fw.collector()
        ran = []
        case("calls", "judged")(lambda c: c.expect(True))
        case("calls", "hangs", unjudged="never returns")(lambda c: ran.append(1))

        def execute(bios, cell, todo, seed, fuzz):
            return {c.key: fw.Result([(True, True)]) for c in todo if not ran.append(c.key)}

        report = fw.self_test(b"", [("beetle", "na")], cases, execute=execute, jobs=1)
        self.assertEqual((report.total, report.failed), (1, 0))
        self.assertIn("SKIP calls: hangs (not judging: never returns)", fw.format_report(report))


if __name__ == "__main__":
    unittest.main()
