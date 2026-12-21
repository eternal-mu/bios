# SPDX-License-Identifier: MPL-2.0
import importlib.util
import os
import struct
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("cvcase_mod", os.path.join(HERE, "..", "cvcase.py"))
cv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cv)
CASES = os.path.join(HERE, "..", "..", "..", "testcarts", "coleco", "cases.toml")


class SlotsTest(unittest.TestCase):
    def test_table_has_the_53_documented_slots(self):
        t = cv.slots()
        self.assertEqual(len(t), 53)
        self.assertEqual(t["PLAY_SONGS"], 0x1F61)
        self.assertEqual(t["RAND_GEN"], 0x1FFD)
        self.assertEqual(sorted(t.values()), [0x1F61 + 3 * i for i in range(53)])

    def test_resolve_name_hex_and_unknown(self):
        t = cv.slots()
        self.assertEqual(cv.resolve_call("PUT_VRAM", t), 0x1FBE)
        self.assertEqual(cv.resolve_call("0x1FD6", t), 0x1FD6)
        with self.assertRaises(ValueError):
            cv.resolve_call("NOPE", t)


class CaseBlockTest(unittest.TestCase):
    def test_layout(self):
        b = cv.case_block(0x1FFD, {"hl": 0x7040, "bc2": 0xBEEF}, ctx=1, nmi=0xE0, presets=[(0x7040, b"\x35")])
        self.assertEqual(len(b), 160)
        self.assertEqual(struct.unpack_from("<HBBB", b, 0), (0x1FFD, 1, 1, 0xE0))
        self.assertEqual(struct.unpack_from("<H", b, 5 + 6)[0], 0x7040)      # HL
        self.assertEqual(struct.unpack_from("<H", b, 5 + 14)[0], 0xBEEF)     # BC'
        self.assertEqual(b[25], 1)
        self.assertEqual(struct.unpack_from("<HB", b, 32), (0x7040, 1))
        self.assertEqual(b[35], 0x35)

    def test_no_nmi_clears_the_flag(self):
        self.assertEqual(cv.case_block(0x1F61)[3], 0)

    def test_rejects_bad_input(self):
        for kw in ({"ctx": 2}, {"regs": {"zz": 1}}, {"presets": [(0x7040, bytes(14))]}, {"presets": [(0x8000, b"\x00")]},
                   {"presets": [(0x7040, b"\x00")] * 9}):
            with self.assertRaises(ValueError, msg=str(kw)):
                cv.case_block(0x1F61, **kw)
        with self.assertRaises(ValueError):
            cv.case_block(0x10000)


class PatchTest(unittest.TestCase):
    def test_patches_only_the_case_block(self):
        rom = bytes([0xAB]) * cv.ROM_SIZE
        b = cv.case_block(0x1FD6)
        out = cv.patch(rom, b)
        self.assertEqual(len(out), cv.ROM_SIZE)
        off = cv.CASE - cv.ROM_BASE
        self.assertEqual(out[off:off + 160], b)
        self.assertEqual(out[:off], rom[:off])
        self.assertEqual(out[off + 160:], rom[off + 160:])

    def test_wrong_size_rom_is_refused(self):
        with self.assertRaises(ValueError):
            cv.patch(bytes(100), cv.case_block(0x1F61))


class EnableNmiTest(unittest.TestCase):
    def test_sets_the_flag_and_the_register_value_and_keeps_the_rest(self):
        rom = cv.patch(bytes([0xAB]) * cv.ROM_SIZE, cv.case_block(0x1FFD, {"hl": 0x1234}))
        out = cv.enable_nmi(rom, 0xE0)
        off = cv.CASE - cv.ROM_BASE
        self.assertEqual(out[off + 3], 1)
        self.assertEqual(out[off + 4], 0xE0)
        self.assertEqual(out[off:off + 3], rom[off:off + 3])
        self.assertEqual(out[off + 5:], rom[off + 5:])
        self.assertEqual(out[:off], rom[:off])

    def test_matches_a_case_built_with_the_nmi_argument(self):
        rom = bytes(cv.ROM_SIZE)
        self.assertEqual(cv.enable_nmi(cv.patch(rom, cv.case_block(0x1FFD)), 0xE0), cv.patch(rom, cv.case_block(0x1FFD, nmi=0xE0)))

    def test_wrong_size_rom_is_refused(self):
        with self.assertRaises(ValueError):
            cv.enable_nmi(bytes(100), 0xE0)


class CliTest(unittest.TestCase):
    def test_all_cases_file_resolves_every_call(self):
        with tempfile.TemporaryDirectory() as d:
            rom = os.path.join(d, "in.rom")
            open(rom, "wb").write(bytes([0xFF]) * cv.ROM_SIZE)
            out = os.path.join(d, "out")
            self.assertEqual(cv.main([rom, "--all", CASES, "--outdir", out]), 0)
            names = os.listdir(out)
            self.assertGreaterEqual(len(names), 53)
            import tomllib
            n = len(tomllib.load(open(CASES, "rb"))["case"])
            self.assertEqual(len(names), n)

    def test_single_call(self):
        with tempfile.TemporaryDirectory() as d:
            rom = os.path.join(d, "in.rom")
            open(rom, "wb").write(bytes([0xFF]) * cv.ROM_SIZE)
            o = os.path.join(d, "o.rom")
            self.assertEqual(cv.main([rom, "--call", "PLAY_IT", "--reg", "hl=0x7040", "--preset", "0x7040=35", "-o", o]), 0)
            blk = open(o, "rb").read()[cv.CASE - cv.ROM_BASE:][:160]
            self.assertEqual(struct.unpack_from("<H", blk, 0)[0], cv.slots()["PLAY_IT"])
            self.assertEqual(struct.unpack_from("<H", blk, 5 + 6)[0], 0x7040)
            self.assertEqual(blk[35], 0x35)

    def test_unknown_call_exits_1(self):
        with tempfile.TemporaryDirectory() as d:
            rom = os.path.join(d, "in.rom")
            open(rom, "wb").write(bytes([0xFF]) * cv.ROM_SIZE)
            self.assertEqual(cv.main([rom, "--call", "NOPE", "-o", os.path.join(d, "x")]), 1)


if __name__ == "__main__":
    unittest.main()
