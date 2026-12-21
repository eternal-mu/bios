# SPDX-License-Identifier: MPL-2.0
import os
import re
import unittest

import cases
import records

PINS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "fds", "pins.toml")


def pins():
    with open(PINS) as f:
        return {n: int(a, 16) for n, a in re.findall(r'name = "([^"]+)"\s*\naddress = (0x[0-9A-Fa-f]+)', f.read())}


class TableTest(unittest.TestCase):
    def test_layout_header_cases_pool(self):
        t = cases.Table()
        t.add("a", "LoadFiles", p1=cases.ID_BOOT, p2=cases.file_list([5]), probe=(cases.KIND_RAM, 0x7400, 16))
        t.add("b", "LoadFiles", p1=cases.ID_BOOT, p2=cases.file_list([6]))
        out = t.encode()
        self.assertEqual(out[0], 2)
        c0 = out[2:18]
        self.assertEqual((c0[0], c0[1]), (1, cases.CALL_ORDER.index("LoadFiles")))
        base = cases.DATA + 2 + 2 * cases.CASE_LEN
        self.assertEqual(int.from_bytes(c0[5:7], "little"), base)                       # the first pointer: the head of the pool
        self.assertEqual(out[2 + 2 * 16:][:10], cases.ID_BOOT)
        self.assertEqual((c0[10], int.from_bytes(c0[11:13], "little"), c0[13]), (cases.KIND_RAM, 0x7400, 16))
        c1 = out[18:34]
        self.assertEqual(c0[5:7], c1[5:7])                                              # the same ID bytes are stored once
        self.assertNotEqual(c0[7:9], c1[7:9])

    def test_the_result_block_limits_the_case_count(self):
        t = cases.Table()
        with self.assertRaises(ValueError):
            t.encode()
        for i in range(cases.MAX_CASES + 1):
            t.add("c%d" % i, "GetNumFiles")
        with self.assertRaises(ValueError):
            t.encode()

    def test_every_disk_table_fits_and_has_unique_names(self):
        for t in (cases.load_table(), cases.info_table(8), cases.write_table(8), cases.errors_table()):
            enc = t.encode()
            self.assertLessEqual(len(enc), 0x400)
            self.assertEqual(len(set(t.names())), len(t.names()))
            self.assertEqual(enc[0], len(t.names()))

    def test_the_prefill_never_equals_file_content(self):
        for f in cases.LOAD_FILES + cases.ERROR_FILES + cases.INFO_FILES:
            self.assertNotIn(cases.PREFILL, f.data)

    def test_load_files_fit_the_regions_the_cases_probe(self):
        for f in cases.LOAD_FILES:
            self.assertLessEqual(len(f.data), 1024)
        ids = [f.id for f in cases.LOAD_FILES]
        for want in (5, 6, 7, 20):
            self.assertIn(want, ids)
        self.assertEqual(ids.count(6), 2)                                               # the duplicate-ID case needs two


class AddressesAreThePinnedOnes(unittest.TestCase):
    def test_call_addresses(self):
        p = pins()
        for name, (addr, _) in cases.CALLS.items():
            self.assertEqual(p[name], addr, name)

    def test_pad_addresses(self):
        p = pins()
        for name, addr in zip(cases.PAD_VARIANTS, cases.PAD_ADDRS):
            self.assertEqual(p[name], addr, name)

    def test_helper_addresses(self):
        p = set(pins().values())
        for h in cases.helper_list():
            self.assertIn(h.addr, p, h.name)


class HelperTableTest(unittest.TestCase):
    def test_entries_are_tagged_in_order_and_end_cleanly(self):
        table, names = cases.helpers_table()
        self.assertEqual(len(names), len(cases.helper_list()))
        self.assertEqual(table[-1], cases.OP_END_TABLE)
        self.assertLessEqual(len(table), 0x7F0)
        pos, tags = 0, []
        while table[pos] != cases.OP_END_TABLE:
            tags.append(table[pos])
            pos += 4
            while table[pos] != cases.OP_END_ENTRY:                                   # ops are 5 bytes; an entry ends at its END op
                pos += cases.OP_LEN
            pos += cases.OP_LEN
        self.assertEqual(tags, list(range(1, len(names) + 1)))

    def test_every_entry_has_exactly_one_call(self):
        for h in cases.helper_list():
            e = cases.encode_helper(h)
            ops = [e[4 + i] for i in range(0, len(e) - 4, cases.OP_LEN)]
            self.assertEqual(ops.count(cases.OP_CALL), 1, h.name)
            self.assertEqual(ops[-1], cases.OP_END_ENTRY, h.name)

    @staticmethod
    def _ops(ops):
        return [tuple(o) for o in ops]

    def test_the_probes_record_pointer_is_not_in_a_fuzzed_zero_page_range(self):
        """rp sat at $10-$11 and Random/CounterLogic fuzz $10-$13, so every later record went to a random address and nine checks passed empty."""
        with open(os.path.join(os.path.dirname(__file__), "common.inc")) as f:
            text = f.read()
        rp = int(text.split("rp      = $")[1][:2], 16)
        for h in cases.helper_list():
            for op in h.pre:
                if op[0] in (cases.OP_RND, cases.OP_STORE):
                    addr = op[1] | (op[2] << 8)
                    self.assertNotIn(addr, (rp, rp + 1), h.name)

    def test_the_probes_record_pointer_overlaps_no_other_zero_page_name(self):
        """rp is in common.inc, shared by every probe program: no program may keep its own variable on it (the first move to $22 broke the calls disks)."""
        import re
        here = os.path.dirname(__file__)
        text = open(os.path.join(here, "common.inc")).read()
        rp = int(text.split("rp      = $")[1][:2], 16)
        for prog in ("calls.s", "helpers.s", "pads.s", "vectors.s", "probe.s"):
            with open(os.path.join(here, prog)) as f:
                for line in f:
                    m = re.match(r"^(\w+)\s*=\s*\$([0-9A-Fa-f]{2})\b[^;]*;\s*(\d+)?", line)
                    if m:
                        a, n = int(m.group(2), 16), int(m.group(3) or 1)
                        self.assertFalse(a < rp + 2 and rp < a + n, "%s: %s overlaps rp" % (prog, m.group(1)))

    def test_vram_digests_are_prefilled_and_the_status_is_synced(self):
        """What the BIOS's own boot screen left in VRAM, or in the status flags, is not state a game relies on: every helper that digests VRAM fills the range first,
        and every helper that writes VRAM or reads the status waits for a vertical blank after its last PPU access and before the call."""
        for h in cases.helper_list():
            post = self._ops(h.post)
            for op in post:
                if op[0] == cases.OP_SUMVRAM:
                    fills = [p for p in self._ops(h.pre) if p[0] == cases.OP_VFILL and p[1] == op[1] and p[2] >= op[2]]
                    self.assertTrue(fills, "%s digests VRAM it never prefilled" % h.name)
                    pre = self._ops(h.pre)
                    last_fill = max(i for i, p in enumerate(pre) if p[0] == cases.OP_VFILL)
                    self.assertTrue(any(p[0] == cases.OP_VSYNC for p in pre[last_fill:]), "%s has no vblank wait after its fill" % h.name)

    def test_scratch_a_routine_documents_is_masked_not_compared(self):
        by = {h.name: h for h in cases.helper_list()}
        for name in ("LoadTileset", "UploadObject"):
            kinds = [o[0] for o in self._ops(by[name].post)]
            self.assertIn(cases.OP_REGMASK, kinds, name)
            self.assertIn(cases.OP_ZPCLEAR, kinds, name)
            self.assertLess(kinds.index(cases.OP_REGMASK), kinds.index(cases.OP_SUMRAM if name == "UploadObject" else cases.OP_SUMVRAM), name)

    def test_op_codes_are_distinct_and_unknown_ones_are_skipped(self):
        codes = [cases.OP_END_TABLE, cases.OP_REGA, cases.OP_REGX, cases.OP_REGY, cases.OP_RND, cases.OP_STORE, cases.OP_FILL, cases.OP_PTR, cases.OP_VFILL,
                 cases.OP_SUMRAM, cases.OP_SUMVRAM, cases.OP_VSYNC, cases.OP_SUMBYTES, cases.OP_REGMASK, cases.OP_ZPCLEAR, cases.OP_CALL, cases.OP_END_ENTRY]
        self.assertEqual(len(set(codes)), len(codes))
        for op in (cases.vsync(), cases.sumbytes(0x10, 4), cases.regmask(0, 0, 0, 0), cases.zpclear(0xFC, 0x1F)):
            self.assertEqual(len(op), cases.OP_LEN)

    def test_scratch_areas_do_not_overlap_the_tables(self):
        self.assertGreater(cases.BUF, cases.DATA + 0x7F0)
        self.assertGreaterEqual(cases.BUF - 0x100, 0x7800 + 12 - 0x100 + 0x100 - 0x100)   # PARAMS at $7800 is below the buffer
        self.assertLess(0x7800 + cases.PARAMS_LEN, cases.BUF)

    def test_params(self):
        p = cases.params(0x1234, 9, [0, 9])
        self.assertEqual(len(p), cases.PARAMS_LEN)
        self.assertEqual((p[0], p[1], p[2]), (0x34, 0x12, 9))
        self.assertEqual(p[4:], bytes([0x01, 0x02, 0, 0, 0, 0, 0, 0]))
        self.assertEqual(cases.params()[4:], b"\xff" * 8)
        for bad in (0, 256):
            with self.assertRaises(ValueError):
                cases.params(1, bad)


class IdHelpers(unittest.TestCase):
    def test_disk_id_with_and_file_header(self):
        self.assertEqual(cases.disk_id_with("side", 1, cases.ID_BOOT)[6], 1)
        self.assertEqual(len(cases.ID_BOOT), 10)
        h = cases.file_header(0x40, "APPENDED", 0x7600, 16, 0, 0x7D00, 0)
        self.assertEqual((len(h), h[0], h[1:9], h[9:11], h[11:13], h[13]), (17, 0x40, b"APPENDED", b"\x00\x76", b"\x10\x00", 0))
        with self.assertRaises(ValueError):
            cases.disk_id_with("nonsense", 0)


class RecordsRegistry(unittest.TestCase):
    def test_labels_match_the_tables(self):
        reg = records.registry()
        self.assertEqual(reg["calls-load"].labels, cases.load_table().names())
        self.assertEqual(reg["helpers"].labels, cases.helpers_table()[1])
        self.assertEqual(len(reg["pads"].labels), len(cases.PAD_ADDRS))
        for spec in reg.values():
            self.assertLessEqual(len(spec.labels), cases.MAX_CASES, spec.name)

    def test_vector_labels_follow_the_order_the_source_writes(self):
        names, kinds = records._vector_labels()
        self.assertEqual(len(names), 6 + 14 + 8 + 1)
        self.assertEqual(kinds[:6], ["vectors"] * 6)
        self.assertEqual(kinds[6:20], ["cycles"] * 14)
        self.assertEqual(names[20], "irq.selector-00")
        self.assertEqual(names[-1], "irq.watchdog-service")
        self.assertEqual(names[6], "cycles.nmi.selector-40")
        self.assertEqual(names[9], "cycles.irq.selector-C0")
        self.assertEqual(names[10], "cycles.irq.selector-40")       # the byte-transfer cost probe

    def test_every_disk_has_a_suite_and_a_program(self):
        for spec in records.registry().values():
            self.assertIn(spec.suite, ("handoff", "reset", "load", "info", "write", "errors", "vectors", "helpers", "pads"), spec.name)
            self.assertIn(spec.program, ("probe", "calls", "helpers", "pads", "vectors"), spec.name)

    def test_script_names_exist(self):
        scripts = {s.script for s in records.registry().values() if s.script}
        self.assertEqual(scripts, {"pads", "boot-wrong-side", "boot-no-disk", "boot-damaged-info"})


class DecodeTest(unittest.TestCase):
    def test_records_decode_to_named_fields_and_mask_p(self):
        spec = records.registry()["calls-load"]
        b = bytearray(1024)
        b[3] = 2
        b[16] = 1
        b[17:22] = bytes([0x11, 0x22, 0x33, 0xFF, 0xFD])
        b[32] = 2
        out = records.decode(spec, bytes(b))
        self.assertEqual(out["%s.a" % spec.labels[0]], 0x11)
        self.assertEqual(out["%s.p" % spec.labels[0]], 0xFF & records.P_MASK)
        self.assertEqual(out["%s.s" % spec.labels[0]], 0xFD)
        self.assertIn("%s.a" % spec.labels[1], out)
        self.assertNotIn("%s.a" % spec.labels[2], out)                                  # not reached: absent, so it is named missing

    def test_a_bad_tag_is_a_field(self):
        spec = records.registry()["pads"]
        b = bytearray(1024)
        b[3], b[16] = 1, 99
        self.assertEqual(records.decode(spec, bytes(b)), {"record.0.tag": 99})

    def test_vectors_records_use_their_own_field_names(self):
        spec = records.registry()["vectors"]
        b = bytearray(1024)
        b[3] = 7
        for i in range(7):
            b[16 + 16 * i] = i + 1
        b[16 + 16 * 6 + 1] = 5
        out = records.decode(spec, bytes(b))
        self.assertEqual(out["cycles.nmi.selector-40.t.lo"], 5)
        self.assertIn("nmi.selector-00.hit", out)

    def test_handoff_and_soft_blocks(self):
        b = bytearray(1024)
        b[records.HO["A"]:records.HO["A"] + 5] = bytes([1, 2, 3, 0xFF, 0xF0])
        b[records.HO["stack"] + 0x50] = 7
        f = records.decode(records.registry()["handoff"], bytes(b))
        self.assertEqual((f["cpu.A"], f["cpu.P"], f["cpu.S"], f["stack.$0150"]), (1, 0xFF & records.P_MASK, 0xF0, 7))
        self.assertEqual(len([k for k in f if k.startswith("zp.")]), 256)
        self.assertEqual(len([k for k in f if k.startswith(("ppu.", "ram."))]), 16 + 32)
        s = records.decode(records.registry()["reset-53"], bytes(b))
        self.assertIn("var.$0102.reset-flag", s)

    def test_a_short_block_is_an_error(self):
        with self.assertRaises(ValueError):
            records.decode(records.registry()["pads"], b"")

    def test_soft_record_fits_the_block_after_the_handoff_record(self):
        self.assertLessEqual(records.HO["soft"] + records.SOFT_LEN, records.BLOCK_SIZE)
        self.assertGreater(records.HO["soft"], records.HO["pal"] + 32 - 1)


class TagsInc(unittest.TestCase):
    def test_constants_and_tables(self):
        t = records.tags_inc()
        self.assertTrue(t.startswith("; SPDX-License-Identifier: MPL-2.0"))
        self.assertIn("RES          = $0400", t)
        self.assertIn("CALL_LOADFILES", t)
        self.assertEqual(t.count(".word $E"), len(cases.CALLS) + len(cases.PAD_ADDRS))
        self.assertEqual(t.count(".macro"), 4)
        self.assertEqual(t.count(".endmacro"), 4)


if __name__ == "__main__":
    unittest.main()
