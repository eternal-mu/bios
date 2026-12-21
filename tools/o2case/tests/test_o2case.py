# SPDX-License-Identifier: MPL-2.0
import importlib.util
import os
import shutil
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("o2case_mod", os.path.join(HERE, "..", "o2case.py"))
oc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(oc)
ROOT = os.path.join(HERE, "..", "..", "..")
CASES = os.path.join(ROOT, "testcarts", "odyssey2", "cases.toml")
CART_SRC = os.path.join(ROOT, "testcarts", "odyssey2", "calltest.a48")


class BranchTest(unittest.TestCase):
    def test_call_and_jmp_encodings(self):
        self.assertEqual(oc.branch(0x2C3), bytes([0x54, 0xC3]))       # call 2C3h: 14h | 2 << 5
        self.assertEqual(oc.branch(0x2C3, True), bytes([0x44, 0xC3]))  # jmp
        self.assertEqual(oc.branch(0x0E7), bytes([0x14, 0xE7]))
        self.assertEqual(oc.branch(0x7FF), bytes([0xF4, 0xFF]))

    def test_outside_11_bits_is_refused(self):
        with self.assertRaises(ValueError):
            oc.branch(0x800)


class SymbolsTest(unittest.TestCase):
    def test_pins_load_and_resolve(self):
        t = oc.symbols()
        self.assertEqual(t["selectgame"], 0x2C3)
        self.assertEqual(t["waitvsync"], 0x176)
        self.assertEqual(oc.resolve_call("divide", t), 0x3CF)
        self.assertEqual(oc.resolve_call("0x3DD", t), 0x3DD)
        with self.assertRaises(ValueError):
            oc.resolve_call("nope", t)


class BlockTest(unittest.TestCase):
    def test_layout(self):
        b = oc.case_block(a=0x55, regs={"r0": 1, "r7": 9}, ctx=["ei", "c"], timer=7, iram=[(0x20, b"\x01\x02")], xram=[(0x30, b"\xAA")])
        self.assertEqual(len(b), 29)
        self.assertEqual(b[0], 0b10001)
        self.assertEqual((b[1], b[2], b[9], b[10]), (0x55, 1, 9, 7))
        self.assertEqual(b[11:14], bytes([2, 0x20, 1]))
        self.assertEqual(b[14:16], bytes([0x21, 2]))
        self.assertEqual(b[20], 1)
        self.assertEqual(b[21:23], bytes([0x30, 0xAA]))

    def test_refusals(self):
        with self.assertRaises(ValueError):
            oc.case_block(regs={"r8": 1})
        with self.assertRaises(ValueError):
            oc.case_block(ctx=["nmi"])
        with self.assertRaises(ValueError):
            oc.case_block(iram=[(0x1F, b"\x00")])                  # register bank / stack area
        with self.assertRaises(ValueError):
            oc.case_block(iram=[(0x3F, b"\x00\x00")])              # runs past 3Fh
        with self.assertRaises(ValueError):
            oc.case_block(xram=[(0x10, b"\x00")])                  # the cartridge's own stage cells
        with self.assertRaises(ValueError):
            oc.case_block(xram=[(0x0F, b"\x00\x00")])              # runs into them
        with self.assertRaises(ValueError):
            oc.case_block(xram=[(0x7D, b"\x00")])                  # the BIOS's register-copy table
        with self.assertRaises(ValueError):
            oc.case_block(iram=[(0x20, b"\x00" * 5)])              # more than four

    def test_xram_presets_reach_the_clock_cells(self):
        """: the BIOS's clock cells ($01 minutes, $02 seconds) are presettable; the stage cells $10-$13 stay out."""
        b = oc.case_block(xram=[(0x01, b"\x12\x34"), (0x14, b"\x56")])
        self.assertEqual(b[0x14], 3)
        self.assertEqual(list(b[0x15:0x1D]), [0x01, 0x12, 0x02, 0x34, 0x14, 0x56, 0, 0])

    def test_patch_writes_block_and_slot_only(self):
        rom = bytes([0xFF]) * oc.ROM_SIZE
        out = oc.patch(rom, oc.case_block(a=1), 0x2C3, True)
        self.assertEqual(len(out), oc.ROM_SIZE)
        self.assertEqual(out[oc.SLOT - oc.ROM_BASE:oc.SLOT - oc.ROM_BASE + 2], bytes([0x44, 0xC3]))
        self.assertEqual(out[oc.DATA - oc.ROM_BASE + 1], 1)
        self.assertEqual(out[:oc.DATA - oc.ROM_BASE], rom[:oc.DATA - oc.ROM_BASE])
        with self.assertRaises(ValueError):
            oc.patch(rom[:100], b"", 0)


class CasesFileTest(unittest.TestCase):
    def test_every_case_builds_and_every_callable_pin_has_one(self):
        import tomllib
        with open(CASES, "rb") as f:
            cfg = tomllib.load(f)
        table = oc.symbols()
        called = set()
        for c in cfg["case"]:
            addr, _, block = oc.build_case(c, table)
            self.assertEqual(len(block), 29)
            called.add(addr)
        skipped = set(cfg["not_called"]["names"])
        for name, addr in table.items():
            self.assertTrue(addr in called or name in skipped, "pin %s has no case and is not listed as not_called" % name)
        self.assertFalse(skipped & {n for n, a in table.items() if a in called})


class CartTest(unittest.TestCase):
    """The patcher's constants must match the assembled cartridge (needs the 8048 assembler; skipped without it)."""

    def test_symbols_match(self):
        tool = os.path.join(ROOT, "build", "toolchains.sh")
        r = subprocess.run([tool, "8048"], capture_output=True, text=True)
        if r.returncode:
            self.skipTest("no 8048 assembler")
        pre = r.stdout.strip()
        with tempfile.TemporaryDirectory() as d:
            shutil.copy(CART_SRC, d)
            subprocess.run([pre + "asl", "-cpu", "8048", "-q", "-U", "-g", "NoICE", "-o", os.path.join(d, "c.p"), os.path.join(d, "calltest.a48")], check=True)
            syms = {}
            with open(os.path.join(d, "calltest.noi")) as f:
                for line in f:
                    p = line.split()
                    if len(p) == 3 and p[0] == "DEFINE":
                        syms[p[1]] = int(p[2], 16)
        self.assertEqual(syms["case_data"], oc.DATA)
        self.assertEqual(syms["call_slot"], oc.SLOT)
        self.assertEqual(syms["case_return"], oc.SLOT + 2)


if __name__ == "__main__":
    unittest.main()
