# SPDX-License-Identifier: MPL-2.0
"""The stack-page check's own logic (fdsstack.py): where the blocks go, how a disk is read back, and what counts as a failure. A fake core stands in for the emulators."""
import unittest

from emuboot import fdsstack as s


class PlacesTest(unittest.TestCase):
    def test_every_start_from_0104_to_010d_and_the_whole_page_below_the_stack_is_covered(self):
        for n in (3, 10, 17, 32, 67):
            starts = s.places(n)
            self.assertTrue(set(range(0x104, 0x10E)) <= set(starts), n)
            covered = {a for at in starts for a in range(at, at + n)}
            self.assertEqual(covered, set(range(0x104, 0x200 - s.RESERVE)), n)

    def test_blocks_above_a_low_stack_reach_the_end_of_the_page(self):
        self.assertEqual(s.places(10, 0x40), [0x141, 0x180, 0x1F6])

    def test_every_call_places_each_of_its_blocks_at_0104_to_010d(self):
        cases = s.cases()
        for call, params in s.PARAMS.items():
            for param in params:
                got = {c.at for c in cases if c.group == "%s %s" % (call, param)}
                self.assertTrue(set(range(0x104, 0x10E)) <= got, (call, param))

    def test_no_block_overlaps_the_stack_it_is_called_on(self):
        for c in s.cases():
            for at, data in c.blocks.items():
                if 0x100 <= at < 0x200:
                    self.assertFalse(set(range(at, at + len(data))) & set(range(0x100 + c.sp - s.RESERVE + 1, 0x100 + c.sp + 1)), c)

    def test_a_core_that_cannot_put_the_disk_back_gets_the_count_put_back_after_a_write(self):
        cases = s.cases()
        planned = s.plan(cases, restores=False)
        for i, c in enumerate(planned):
            if c.writes_file:
                self.assertEqual((planned[i + 1].call, planned[i + 1].a), ("SetFileCount", s.COUNT))
        self.assertEqual(s.plan(cases, restores=True), cases)


class DiskTest(unittest.TestCase):
    def test_a_side_is_read_back_block_by_block_and_stray_bytes_show(self):
        blocks = s.pristine(0)
        side = s.fds_side(0)
        self.assertEqual(s.blocks_of_fds(side), blocks)
        dirty = bytearray(side)
        dirty[-1] = 7
        self.assertNotEqual(s.blocks_of_fds(bytes(dirty)), blocks)

    def test_a_track_with_gaps_marks_and_crcs_is_read_the_same_way(self):
        track = bytearray(64)
        for b in s.pristine(0):
            track += b"\x80" + b + b"\x12\x34" + bytes(20)
        self.assertEqual(s.blocks_of_track(bytes(track) + bytes(100)), s.pristine(0))

    def test_an_ips_patch_is_applied_with_its_runs(self):
        patch = b"PATCH" + b"\x00\x00\x02" + b"\x00\x02" + b"ab" + b"\x00\x00\x06" + b"\x00\x00" + b"\x00\x03" + b"z" + b"EOF"
        self.assertEqual(s.apply_ips(b"0123456789", patch), b"01ab45zzz9")
        with self.assertRaises(ValueError):
            s.apply_ips(b"0123", b"nope")

    def test_a_written_file_replaces_what_follows_its_position(self):
        side = s.pristine(0)
        after = s.written(side, s.COUNT)
        self.assertEqual(after[1], bytes([2, s.COUNT + 1]))
        self.assertEqual(after[:1] + after[2:-2], side[:1] + side[2:])
        self.assertEqual(after[-1], b"\x04" + s.NEW_DATA)


class JudgeTest(unittest.TestCase):
    def case(self, group, at):
        return next(c for c in s.cases() if c.group == group and c.at == at)

    def after(self, case):
        """RAM as a correct call leaves it."""
        before = s.ram_before(case)
        ram = bytearray(before)
        answer(ram, case)
        for at, data in case.outputs.items():
            ram[at:at + len(data)] = data
        ram[s.DONE] = ram[s.GO]
        return before, ram

    def test_a_correct_call_has_nothing_to_say(self):
        for group in ("LoadFiles list", "GetDiskInfo buffer", "WriteFile id"):
            c = self.case(group, 0x104)
            before, ram = self.after(c)
            self.assertEqual(s.judge_ram(c, before, bytes(ram)), "", group)

    def test_a_wrong_code_a_file_not_loaded_and_a_changed_byte_of_the_callers_each_show(self):
        c = self.case("LoadFiles list", 0x105)
        before, ram = self.after(c)
        ram[s.R_A] = 4
        self.assertIn("A=$04", s.judge_ram(c, before, bytes(ram)))
        before, ram = self.after(c)
        ram[0x500] ^= 1
        self.assertIn("$0500", s.judge_ram(c, before, bytes(ram)))
        before, ram = self.after(c)
        ram[0x106] ^= 1
        self.assertIn("$0106", s.judge_ram(c, before, bytes(ram)))

    def test_the_bytes_the_call_may_use_are_not_the_callers(self):
        c = self.case("LoadFiles list", 0x105)
        before, ram = self.after(c)
        for at in (0x00, 0x0E, 0xFA, 0x1FF, 0x200 - s.RESERVE):
            ram[at] ^= 1
        self.assertEqual(s.judge_ram(c, before, bytes(ram)), "")


class FakeHost:
    """A core that answers each case the way a correct BIOS would, except where `break_at` says."""

    def __init__(self, restores=True, hang=None, damage=None):
        self.restores, self.hang, self.damage = restores, hang, damage
        self.memory = bytearray(0x800)
        self.memory[s.READY] = 0x5A
        self.sides = [s.pristine(0), s.pristine(1)]
        self.cases, self.swapped, self.boots = [], 0, 0

    def ram(self):
        return bytes(self.memory)

    def poke(self, at, data):
        self.memory[at:at + len(data)] = data

    def start(self, case):
        self.case = case

    def run(self, frames):
        c = getattr(self, "case", None)
        if c is None or self.memory[s.DONE] == self.memory[s.GO] or (self.hang and self.hang(c)):
            return
        answer(self.memory, c)
        for at, data in c.outputs.items():
            self.memory[at:at + len(data)] = data
        self.sides[0] = s.effect(self.sides[0], c)
        if self.damage and self.damage(c):
            self.sides[1] = self.sides[1][:-1]
        self.memory[s.DONE] = self.memory[s.GO]

    def disk(self):
        return list(self.sides) if self.restores else None

    def restore(self):
        self.sides = [s.pristine(0), s.pristine(1)]

    def swap_side(self):
        self.swapped += 1

    def close(self):
        return list(self.sides)


def answer(ram, c):
    """The mailbox as a correct call leaves it."""
    for at, v in ((s.R_A, c.want_a), (s.R_Y, c.want_y)):
        if v is not None:
            ram[at] = v


def run(**kw):
    hosts = []

    def open_host():
        hosts.append(FakeHost(**kw))
        return hosts[-1]

    return s.check(open_host, s.cases()), hosts


class CheckTest(unittest.TestCase):
    def failed(self, checks):
        return {c.id: c.detail for c in checks if not c.ok}

    def test_a_correct_bios_passes_on_both_kinds_of_core(self):
        for restores in (True, False):
            checks, _ = run(restores=restores)
            self.assertEqual(self.failed(checks), {})
            self.assertGreaterEqual(len(checks), sum(len(p) for p in s.PARAMS.values()))

    def test_a_block_changed_that_the_call_was_not_asked_to_write_fails(self):
        checks, _ = run(damage=lambda c: c.group == "WriteFile header" and c.at == 0x105)
        self.assertIn("side B", self.failed(checks)["WriteFile header"])
        checks, _ = run(restores=False, damage=lambda c: c.group == "WriteFile header" and c.at == 0x105)
        self.assertIn("side B", self.failed(checks)["disk after the whole boot"])

    def test_a_call_that_does_not_return_has_its_disk_side_changed_and_the_rest_runs_on_a_new_boot(self):
        checks, hosts = run(hang=lambda c: c.group == "LoadFiles list" and c.at == 0x105)
        self.assertIn("did not return", self.failed(checks)["LoadFiles list"])
        self.assertEqual(list(self.failed(checks)), ["LoadFiles list"])
        self.assertEqual((len(hosts), hosts[0].swapped), (2, 1))

    def test_after_too_many_hangs_the_cases_not_run_fail(self):
        checks, hosts = run(hang=lambda c: c.call == "LoadFiles")
        self.assertEqual(len(hosts), s.MAX_BOOTS)
        self.assertIn("not run", self.failed(checks)["OwnLoop list"])


if __name__ == "__main__":
    unittest.main()
