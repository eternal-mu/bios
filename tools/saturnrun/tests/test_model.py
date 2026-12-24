# SPDX-License-Identifier: MPL-2.0
import struct
import unittest

from saturnrun import model
from saturnrun.layout import L


def block(**over):
    entry = {n: 0 for n in L.ENTRY_NAMES}
    entry.update(r15=L.MASTER_STACK, vbr=L.VECTOR_BASE)
    vec = [0x06000800] * L.VEC_WORDS
    snap = {s.name: 0 for s in L.SNAPSHOT}
    b = model.Block(L.MAGIC, L.STAGE_READY, 1, 0x1234, entry, vec, snap)
    for k, v in over.items():
        setattr(b, k, v)
    return b


def slots(value=0x06000800):
    return {name: value for name in L.SLOTS}


def raw_block(b):
    out = bytearray(L.O_SNAP + 4 * len(L.SNAPSHOT))
    struct.pack_into(">4I", out, 0, b.magic, b.stage, b.sum_ok, b.sum_seen)
    for i, n in enumerate(L.ENTRY_NAMES):
        struct.pack_into(">I", out, L.O_ENTRY + 4 * i, b.entry[n])
    for i, v in enumerate(b.vec):
        struct.pack_into(">I", out, L.O_VEC + 4 * i, v)
    for i, s in enumerate(L.SNAPSHOT):
        struct.pack_into(">I", out, L.O_SNAP + 4 * i, b.snap[s.name])
    return bytes(out)


class ParseTests(unittest.TestCase):
    def test_round_trip(self):
        b = block()
        b.snap["smpc_sf"] = 1
        b.vec[5] = 0xDEADBEE0
        got = model.parse_block(raw_block(b))
        self.assertEqual((got.magic, got.stage, got.sum_ok, got.sum_seen), (L.MAGIC, L.STAGE_READY, 1, 0x1234))
        self.assertEqual(got.entry, b.entry)
        self.assertEqual(got.vec, b.vec)
        self.assertEqual(got.snap, b.snap)
        self.assertTrue(got.ready)

    def test_short_block_is_refused(self):
        with self.assertRaises(ValueError):
            model.parse_block(b"\0" * 100)

    def test_not_ready_without_magic_or_stage(self):
        self.assertFalse(block(magic=0).ready)
        self.assertFalse(block(stage=L.STAGE_SNAPSHOT).ready)


class StateCheckTests(unittest.TestCase):
    def failed(self, checks):
        return [c.name for c in checks if not c.ok]

    def test_good_state_passes_everything(self):
        checks = model.state_checks(block(), slots())
        self.assertEqual(self.failed(checks), [])
        self.assertEqual(len(checks), 5 + len(L.SLOTS) + 1)

    def test_each_rule_can_fail(self):
        self.assertIn("handoff: first-read program loaded whole", self.failed(model.state_checks(block(sum_ok=0), slots())))
        b = block()
        b.entry["r15"] = L.MASTER_STACK - 4       # a usable stack, but not the one the header asked for
        self.assertIn("handoff: SP is the header's Stack-M", self.failed(model.state_checks(b, slots())))
        b = block()
        b.entry["vbr"] = 0
        self.assertIn("handoff: VBR is the work-RAM vector table", self.failed(model.state_checks(b, slots())))
        b = block()
        b.vec[0x50] = 0
        self.assertIn("vectors: 0x40-0x7F point at code", self.failed(model.state_checks(b, slots())))
        b = block()
        b.vec[4] = 0x00200001
        self.assertIn("vectors: error vectors point at code", self.failed(model.state_checks(b, slots())))
        b = block()
        b.snap["smpc_sf"] = 1
        self.assertIn("smpc: command register idle", self.failed(model.state_checks(b, slots())))

    def test_a_null_or_odd_slot_fails_only_its_check(self):
        s = slots()
        s["mask_set"] = 0
        s["cpu_ihr_get"] = 0x06000801
        self.assertEqual(self.failed(model.state_checks(block(), s)), ["slot cpu_ihr_get points at code", "slot mask_set points at code"])

    def test_no_block_fails_every_check_with_the_same_total(self):
        good, none = model.state_checks(block(), slots()), model.state_checks(None, {})
        self.assertEqual([c.name for c in good], [c.name for c in none])
        self.assertTrue(all(not c.ok and c.detail == "no hand-off" for c in none))

    def test_valid_code_rule(self):
        for p, ok in ((0x100, True), (0xFF, False), (0x000FFFFE, True), (0x00100000, False), (0x06000000, True), (0x060FFFFE, True),
                      (0x06100000, False), (0x06000001, False), (0, False), (0xFFFFFFFE, False)):
            self.assertEqual(model.valid_code(p), ok, hex(p))


class GenTests(unittest.TestCase):
    def test_deterministic_and_seeded(self):
        a, ta = model.gen_calls(12, 5)
        b, tb = model.gen_calls(12, 5)
        c, _ = model.gen_calls(12, 6)
        self.assertEqual((a, ta), (b, tb))
        self.assertNotEqual(a, c)

    def test_inputs_stay_inside_the_documented_domains(self):
        ents, tables = model.gen_calls(60, 3)
        names = model.FN_NAME
        self.assertEqual(len(ents), 60 * 7)
        for fn, a0, a1, _ in ents:
            n = names[fn]
            if n.startswith("scu_ihr"):
                self.assertIn(a0, L.SCU_VECTORS)
            if n.startswith("cpu_ihr"):
                self.assertIn(a0, L.CPU_VECTORS)
            if n in ("scu_ihr_set", "cpu_ihr_set"):
                self.assertEqual(a1 % 2, 0)
            if n == "mask_set":
                self.assertLess(a0, 0x10000)
            if n == "mask_chg":
                self.assertLess(a0, 0x10000)
                self.assertLess(a1, 0x10000)
            self.assertNotEqual(n, "clock_set")
        for fn, a0, _, _ in ents:
            if names[fn] == "pri_table_set":
                self.assertTrue(a0 & L.UNCACHED)
        self.assertEqual(len(tables), 60)
        self.assertTrue(all(len(t) == L.TABLE_BYTES for _, t in tables))

    def test_boundary_values_come_first(self):
        ents, _ = model.gen_calls(4, 9)
        masks = [e[1] for e in ents if model.FN_NAME[e[0]] == "mask_set"]
        self.assertEqual(masks, [0, 0xFFFF, 0x5555, 0xAAAA])

    def test_every_vector_of_a_domain_is_hit_once_the_count_allows(self):
        ents, _ = model.gen_calls(len(L.CPU_VECTORS), 1)
        self.assertEqual({e[1] for e in ents if model.FN_NAME[e[0]] == "cpu_ihr_set"}, set(L.CPU_VECTORS))

    def test_queue_encoding_round_trips(self):
        ents = [(1, 2, 3, 4), (5, 6, 7, 8)]
        raw = model.encode_entries(ents)
        self.assertEqual(len(raw), 2 * L.ENT_SIZE)
        filled = bytearray(raw)
        struct.pack_into(">4I", filled, 16, 9, 10, 11, 12)
        self.assertEqual(model.decode_results(bytes(filled), 2), [(9, 10, 11, 12), (0, 0, 0, 0)])


class ModelTests(unittest.TestCase):
    F = L.FUNCS

    def judge(self, steps):
        m = model.Model()
        return [m.judge(e, r) for e, r in steps]

    def test_set_then_get_must_agree(self):
        v = 0x44
        steps = [((self.F["scu_ihr_set"], v, 0x06004000, 0), (0, 0x06004000, 0, 0)),
                 ((self.F["scu_ihr_get"], v, 0, 0), (0x06004000, 0, 0, 0)),
                 ((self.F["scu_ihr_get"], v, 0, 0), (0x06004002, 0, 0, 0))]
        self.assertEqual(self.judge(steps), [True, True, False])

    def test_get_of_an_untouched_vector_is_not_judged(self):
        self.assertEqual(self.judge([((self.F["scu_ihr_get"], 0x45, 0, 0), (0x1234, 0, 0, 0))]), [None])

    def test_a_null_handler_resets_to_a_default_that_is_code(self):
        steps = [((self.F["scu_ihr_set"], 0x40, 0, 0), (0, 0x06000610, 0, 0)),
                 ((self.F["scu_ihr_get"], 0x40, 0, 0), (0x06000610, 0, 0, 0)),
                 ((self.F["scu_ihr_set"], 0x41, 0, 0), (0, 0, 0, 0))]
        self.assertEqual(self.judge(steps), [True, True, False])

    def test_cpu_set_reads_back_and_lands_in_the_vector_table(self):
        ok = (self.F["cpu_ihr_set"], 0x68, 0x06004000, 0), (0, 0x06004000, 0x06004000, 0)
        bad = (self.F["cpu_ihr_set"], 0x68, 0x06004000, 0), (0, 0x06004000, 0, 0)
        self.assertEqual(self.judge([ok]), [True])
        self.assertEqual(self.judge([bad]), [False])
        reset = (self.F["cpu_ihr_set"], 0x69, 0, 0), (0, 0x06000600, 0x06000600, 0)
        self.assertEqual(self.judge([reset]), [True])

    def test_masks(self):
        self.assertEqual(self.judge([((self.F["mask_set"], 0x5555, 0, 0), (0, 0x5555, 0, 0))]), [True])
        self.assertEqual(self.judge([((self.F["mask_set"], 0x5555, 0, 0), (0, 0xFFFF, 0, 0))]), [False])
        chg = lambda a, o, before, after: ((self.F["mask_chg"], a, o, 0), (0, after, 0, before))
        self.assertEqual(self.judge([chg(0xFF00, 0x000F, 0x1234, 0x120F)]), [True])
        self.assertEqual(self.judge([chg(0xFF00, 0x000F, 0x1234, 0x1234)]), [False])

    def test_a_dead_slot_marker_fails_any_call(self):
        self.assertEqual(self.judge([((self.F["mask_set"], 1, 0, 0), (model.BAD_SLOT, 0, 0, 0))]), [False])

    def test_the_priority_table_call_is_not_judged_alone(self):
        self.assertEqual(self.judge([((self.F["pri_table_set"], 0x26090000, 0, 0), (0, 1, 2, 3))]), [None])

    def test_clock_stores_the_mode(self):
        self.assertEqual(self.judge([((self.F["clock_set"], 1, 0, 0), (0, 1, 0, 0)), ((self.F["clock_set"], 0, 0, 0), (0, 1, 0, 0))]), [True, False])

    def test_judge_all_counts_per_call(self):
        ents = [(self.F["mask_set"], 1, 0, 0), (self.F["mask_set"], 2, 0, 0), (self.F["pri_table_set"], 0x26090000, 0, 0)]
        res = [(0, 1, 0, 0), (0, 9, 0, 0), (0, 0, 0, 0)]
        self.assertEqual(model.judge_all(ents, res), {"mask_set": (2, 1, [1])})

if __name__ == "__main__":
    unittest.main()
