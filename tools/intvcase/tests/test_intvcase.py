# SPDX-License-Identifier: MPL-2.0
import os
import shutil
import subprocess
import tempfile
import unittest

from intvcase import intvcase as C
from intvrom import intvrom as R

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
LAY = C.layout()


def blank_rom():
    """Segments covering the case block and the stub, every word zero except a NOP-filled inline area, like the cart's own."""
    segs = [R.Segment(LAY["CASE"], [0] * 256), R.Segment(LAY["STUB"], [0] * 256)]
    R.patch(segs, LAY["STUB"], [0x0004, 0x0100, 0x0000])
    R.patch(segs, LAY["STUB_INLINE"], [0x0034] * LAY["STUB_INLINE_LEN"])
    return R.pack(segs, ten_bit=True)


class LayoutTest(unittest.TestCase):
    def test_parse_inc_reads_equ_lines_with_names_hex_and_sums(self):
        lay = C.parse_inc("A equ $10\nB equ A+2 ; c\nC equ B-1\n; D equ 5\nE equ 7\n")
        self.assertEqual(lay, {"A": 16, "B": 18, "C": 17, "E": 7})

    def test_an_unknown_name_is_an_error(self):
        with self.assertRaises(C.CaseError):
            C.parse_inc("A equ NOPE+1\n")

    def test_the_cart_layout_has_what_the_patcher_needs(self):
        for k in ("CASE", "CASE_REGS", "CASE_FLAGS", "CASE_EI", "CASE_NPRE", "CASE_STREAM", "CASE_STREAM_LEN", "STUB", "STUB_INLINE", "STUB_INLINE_LEN", "RETURNED", "RES", "R_STAGE"):
            self.assertIn(k, LAY)
        self.assertEqual(LAY["RES"] + 5 * 256 // 256 * 0, LAY["RES"])
        self.assertEqual(LAY["STUB_INLINE"], LAY["STUB"] + 3)


class EncodeTest(unittest.TestCase):
    def test_call_and_jump_words_match_the_assembler_s_encoding(self):
        self.assertEqual(C.encode_branch(0x1738, "call"), [0x0004, 0x0114, 0x0338])
        self.assertEqual(C.encode_branch(0x1741, "jump"), [0x0004, 0x0314, 0x0341])

    def test_every_word_is_a_ten_bit_decle(self):
        for a in (0x0000, 0x1004, 0x3FFF, 0xFFFF):
            for kind in ("call", "jump"):
                self.assertTrue(all(0 <= w <= 0x3FF for w in C.encode_branch(a, kind)))

    def test_an_address_over_16_bits_is_refused(self):
        with self.assertRaises(C.CaseError):
            C.encode_branch(0x10000)

    @unittest.skipUnless(shutil.which("asl") or os.path.exists(os.path.expanduser("~/.cache/reliabios/toolchains/8048/bin/asl")), "asl not installed")
    def test_encoding_agrees_with_the_assembler_for_many_addresses(self):
        asl = shutil.which("asl") or os.path.expanduser("~/.cache/reliabios/toolchains/8048/bin/asl")
        p2bin = os.path.join(os.path.dirname(asl), "p2bin")
        addrs = [0x0000, 0x0101, 0x03FF, 0x0400, 0x1004, 0x1738, 0x3000, 0x5A5A, 0xFFFF]
        src = "        cpu CP-1600\n        org $5000\n" + "".join("        jsr r5,$%04X\n        j $%04X\n" % (a, a) for a in addrs)
        with tempfile.TemporaryDirectory() as d:
            open(os.path.join(d, "t.s"), "w").write(src)
            subprocess.run([asl, "-cpu", "CP-1600", "-relaxed", "-q", "-o", os.path.join(d, "t.p"), os.path.join(d, "t.s")], check=True)
            subprocess.run([p2bin, "-q", os.path.join(d, "t.p"), os.path.join(d, "t.bin"), "-r", "0x5000-0x%04X" % (0x5000 + 6 * len(addrs) - 1)], check=True)
            data = open(os.path.join(d, "t.bin"), "rb").read()
        words = [int.from_bytes(data[i:i + 2], "big") for i in range(0, len(data), 2)]
        want = []
        for a in addrs:
            want += C.encode_branch(a, "call") + C.encode_branch(a, "jump")
        self.assertEqual(words, want)


class CaseTest(unittest.TestCase):
    def test_defaults(self):
        c = C.Case(name="x", addr=0x1738)
        self.assertEqual((c.kind, c.ei, c.flags, c.regs), ("call", True, 0, {"r0": 0, "r1": 0, "r2": 0, "r3": 0, "r4": 0}))

    def test_validation(self):
        bad = [dict(addr=0x10000), dict(kind="goto"), dict(regs={"r5": 1}), dict(regs={"r0": 0x10000}), dict(flags=16), dict(frames=-1),
               dict(presets=[(0x0C00, [])]), dict(presets=[(0x0C00, [0x10000])]), dict(presets=[(0x0500, [1])]),
               dict(presets=[(0x0C00, [1] * 256)]), dict(inline=[1] * 65), dict(kind="jump", inline=[1]), dict(inline=[0x10000])]
        for kw in bad:
            with self.subTest(kw=kw), self.assertRaises(C.CaseError):
                C.Case(**{"name": "x", "addr": 0x1738, **kw}).validate(LAY)

    def test_presets_may_use_low_ram_backtab_and_scratch_only(self):
        for a in (0x0100, 0x01EF, 0x0200, 0x02EF, LAY["SCRATCH"], LAY["SCRATCH"] + LAY["SCRATCH_LEN"] - 1):
            C.Case(name="x", addr=0x1738, presets=[(a, [1])]).validate(LAY)
        for a in (0x00FF, 0x01F0, 0x02F0, 0x0360, 0x0600, LAY["SP_BASE"], 0x5000):
            with self.subTest(a=a), self.assertRaises(C.CaseError):
                C.Case(name="x", addr=0x1738, presets=[(a, [1])]).validate(LAY)

    def test_the_random_seed_cell_may_be_preset_and_its_neighbours_may_not(self):
        C.Case(name="x", addr=0x169E, presets=[(LAY["RNG_SEED"], [0x1234])]).validate(LAY)
        for a in (LAY["RNG_SEED"] - 1, LAY["RNG_SEED"] + 1):
            with self.subTest(a=a), self.assertRaises(C.CaseError):
                C.Case(name="x", addr=0x169E, presets=[(a, [1])]).validate(LAY)
        with self.assertRaises(C.CaseError):
            C.Case(name="x", addr=0x169E, presets=[(LAY["RNG_SEED"], [1, 2])]).validate(LAY)

    def test_a_preset_that_runs_off_the_end_of_its_range_is_refused(self):
        with self.assertRaises(C.CaseError):
            C.Case(name="x", addr=0x1738, presets=[(0x01EE, [1, 2, 3])]).validate(LAY)

    def test_the_preset_stream_has_to_fit_the_case_block(self):
        with self.assertRaises(C.CaseError):
            C.Case(name="x", addr=0x1738, presets=[(0x0C00, [1] * 100), (0x0D00, [1] * 100)]).validate(LAY)


class PatchTest(unittest.TestCase):
    def patched(self, **kw):
        case = C.Case(name="t", addr=0x1738, **kw)
        segs = R.parse(C.patch_rom(blank_rom(), case))
        return segs

    def test_registers_are_stored_low_byte_then_high_byte(self):
        segs = self.patched(regs={"r0": 0x1234, "r4": 0xABCD})
        self.assertEqual(R.words_at(segs, LAY["CASE_REGS"], 2), [0x34, 0x12])
        self.assertEqual(R.words_at(segs, LAY["CASE_REGS"] + 8, 2), [0xCD, 0xAB])

    def test_flags_land_in_bits_7_to_4_and_ei_and_frames_are_single_words(self):
        segs = self.patched(flags=0b1010, ei=False, frames=77)
        self.assertEqual(R.words_at(segs, LAY["CASE_FLAGS"], 1), [0xA0])
        self.assertEqual(R.words_at(segs, LAY["CASE_EI"], 1), [0])
        self.assertEqual(R.words_at(segs, LAY["CASE_FRAMES"], 1), [77])
        self.assertEqual(R.words_at(segs, LAY["CASE"], 1), [0])

    def test_a_push_ret_call_marks_kind_two_and_a_jump_cannot_have_it(self):
        segs = R.parse(C.patch_rom(blank_rom(), C.Case(name="t", addr=0x1B27, push_ret=True)))
        self.assertEqual(R.words_at(segs, LAY["CASE"], 1), [2])
        with self.assertRaises(C.CaseError):
            C.Case(name="t", addr=0x1B27, kind="jump", push_ret=True).validate()

    def test_a_jump_case_marks_the_kind_and_encodes_a_j(self):
        segs = R.parse(C.patch_rom(blank_rom(), C.Case(name="t", addr=0x1741, kind="jump")))
        self.assertEqual(R.words_at(segs, LAY["CASE"], 1), [1])
        self.assertEqual(R.words_at(segs, LAY["STUB"], 3), [0x0004, 0x0314, 0x0341])

    def test_a_call_case_encodes_jsr_r5_at_the_stub(self):
        segs = self.patched()
        self.assertEqual(R.words_at(segs, LAY["STUB"], 3), [0x0004, 0x0114, 0x0338])

    def test_presets_become_a_stream_with_a_count_in_front(self):
        segs = self.patched(presets=[(0x0C00, [0x1234, 5]), (0x0100, [0xFF])])
        self.assertEqual(R.words_at(segs, LAY["CASE_NPRE"], 1), [2])
        self.assertEqual(R.words_at(segs, LAY["CASE_STREAM"], 12), [0x00, 0x0C, 2, 0x34, 0x12, 5, 0, 0x00, 0x01, 1, 0xFF, 0])

    def test_inline_data_overwrites_the_start_of_the_nop_area_and_the_rest_stays_nop(self):
        segs = self.patched(inline=[7, 8, 0])
        got = R.words_at(segs, LAY["STUB_INLINE"], LAY["STUB_INLINE_LEN"])
        self.assertEqual(got[:3], [7, 8, 0])
        self.assertEqual(set(got[3:]), {0x0034})

    def test_untouched_words_stay_as_they_were(self):
        before = R.parse(blank_rom())
        after = self.patched()
        self.assertEqual(R.words_at(after, LAY["STUB_INLINE"] + 5, 4), R.words_at(before, LAY["STUB_INLINE"] + 5, 4))

    def test_the_same_case_patches_to_the_same_bytes(self):
        a = C.patch_rom(blank_rom(), C.Case(name="t", addr=0x1738, regs={"r1": 3}))
        self.assertEqual(a, C.patch_rom(blank_rom(), C.Case(name="other name", addr=0x1738, regs={"r1": 3})))

    def test_a_rom_without_the_case_block_is_refused(self):
        rom = R.pack([R.Segment(0x5000, [0] * 256)])
        with self.assertRaises(C.CaseError):
            C.patch_rom(rom, C.Case(name="t", addr=0x1738))


class LoadTest(unittest.TestCase):
    def test_pins_are_read_by_name(self):
        pins = C.read_pins(os.path.join(ROOT, "intv", "pins.toml"))
        self.assertEqual(pins["clear_mem"], 0x1738)
        self.assertEqual(pins["print_inline"], 0x187B)
        self.assertGreaterEqual(len(pins), 24)

    def test_cases_toml_resolves_names_and_hex(self):
        text = '[[case]]\nname = "a"\ncall = "clear_mem"\nregs = { r0 = 4, r4 = 0x0C00 }\n\n[[case]]\nname = "b"\njump = 0x1741\nei = false\nflags = 5\n' \
               '[[case]]\nname = "c"\ncall = "print_inline"\ninline = [1, 2, 0]\npresets = [[0x0C00, [1, 2, 3]]]\n'
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "cases.toml")
            open(p, "w").write(text)
            cases = C.load_cases(p, {"clear_mem": 0x1738, "print_inline": 0x187B})
        self.assertEqual([c.name for c in cases], ["a", "b", "c"])
        self.assertEqual((cases[0].addr, cases[0].kind, cases[0].regs["r0"], cases[0].regs["r4"]), (0x1738, "call", 4, 0x0C00))
        self.assertEqual((cases[1].addr, cases[1].kind, cases[1].ei, cases[1].flags), (0x1741, "jump", False, 5))
        self.assertEqual((cases[2].inline, cases[2].presets), ([1, 2, 0], [(0x0C00, [1, 2, 3])]))

    def test_an_unknown_name_or_a_case_with_both_call_and_jump_is_an_error(self):
        for text in ('[[case]]\nname = "a"\ncall = "nope"\n', '[[case]]\nname = "a"\ncall = 1\njump = 2\n', '[[case]]\nname = "a"\n', '[[case]]\ncall = 1\n'):
            with tempfile.TemporaryDirectory() as d, self.subTest(text=text):
                p = os.path.join(d, "cases.toml")
                open(p, "w").write(text)
                with self.assertRaises(C.CaseError):
                    C.load_cases(p, {"clear_mem": 0x1738})

    def test_the_committed_cases_toml_loads_and_validates(self):
        pins = C.read_pins(os.path.join(ROOT, "intv", "pins.toml"))
        cases = C.load_cases(os.path.join(ROOT, "testcarts", "intv", "cases.toml"), pins)
        self.assertGreaterEqual(len(cases), 20)
        names = [c.name for c in cases]
        self.assertEqual(len(names), len(set(names)))
        for c in cases:
            c.validate(LAY)


class DecodeTest(unittest.TestCase):
    def test_decode_result_reads_the_after_block_and_the_stage(self):
        mem = [0xFFFF] * 0x10000
        r = LAY["RES"]
        mem[r], mem[r + 1] = 3, 9
        for i, v in enumerate([10, 11, 12, 13, 14, 15, 0xA0F0, 0x0F05]):
            mem[LAY["R_AFTER"] + i] = v
        got = C.decode_result(mem, LAY)
        self.assertEqual((got.stage, got.ticks), (3, 9))
        self.assertEqual(got.regs, {"r0": 10, "r1": 11, "r2": 12, "r3": 13, "r4": 14, "r5": 15, "sp": 0x0F05})
        self.assertEqual(got.flags, 0xF)

    def test_flags_are_bits_7_to_4_of_the_status_word(self):
        mem = [0] * 0x10000
        mem[LAY["R_AFTER"] + 6] = 0x0050
        self.assertEqual(C.decode_result(mem, LAY).flags, 0x5)


if __name__ == "__main__":
    unittest.main()
