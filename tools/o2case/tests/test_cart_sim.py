# SPDX-License-Identifier: MPL-2.0
"""The call-test cartridge and a skeleton BIOS (skeleton_bios.a48: every routine a bare return, the pinned addresses only) run in tools/mcs48sim: stages, a
patched call, a patched jmp. The skeleton, not the BIOS image, so these tests keep checking the cartridge and the case patcher, not the BIOS. Skipped
without the 8048 assembler."""
import importlib.util
import os
import shutil
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..", "..")


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, path))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


oc = load("o2case_mod2", "tools/o2case/o2case.py")
sim = load("mcs48_mod2", "tools/mcs48sim/mcs48.py")
TMP = None
IMAGES = {}


def setUpModule():
    global TMP
    r = subprocess.run([os.path.join(ROOT, "build", "toolchains.sh"), "8048"], capture_output=True, text=True)
    if r.returncode:
        return
    pre = r.stdout.strip()
    TMP = tempfile.TemporaryDirectory()
    src = os.path.join(TMP.name, "src")
    os.makedirs(src)
    shutil.copy(os.path.join(HERE, "skeleton_bios.a48"), os.path.join(src, "bios.a48"))
    subprocess.run(["make", "-s", "-f", os.path.join(ROOT, "build", "8048.mk"), "PREFIX=" + pre, "NAME=o2rom", "SRC=" + os.path.join(src, "bios.a48"),
                    "OUT=" + TMP.name, "SIZE=1024", "INC=" + src], check=True, capture_output=True)
    subprocess.run([os.path.join(ROOT, "testcarts", "odyssey2", "build.sh"), TMP.name], check=True, capture_output=True)
    for n in ("o2rom", "odyssey2-calltest", "odyssey2-calltest-select"):
        with open(os.path.join(TMP.name, n + ".bin"), "rb") as f:
            IMAGES[n] = f.read()


def tearDownModule():
    if TMP:
        TMP.cleanup()


def machine(cart, bios=None):
    bus = sim.DefaultBus(bios or IMAGES["o2rom"])
    bus.rom[0x400:0x400 + len(cart)] = cart
    cpu = sim.CPU(bus)
    return cpu, bus


def run_until(cpu, bus, cond, limit=20000):
    for _ in range(limit):
        if cond():
            return True
        cpu.step()
    return False


@unittest.skipUnless(os.path.exists(os.path.join(ROOT, "build", "toolchains.sh")), "no toolchain script")
class CartInSimTest(unittest.TestCase):
    def setUp(self):
        if not IMAGES:
            self.skipTest("no 8048 assembler")

    def test_direct_build_reaches_stage_3_and_counts_ticks(self):
        cpu, bus = machine(IMAGES["odyssey2-calltest"])
        self.assertTrue(run_until(cpu, bus, lambda: bus.xram[0x10] == 3))
        for _ in range(500):
            cpu.step()
        self.assertGreater(bus.xram[0x11], 0)
        self.assertEqual(bus.xram[0x13], 0)

    def test_select_build_arrives_through_the_hook_with_the_key(self):
        cpu, bus = machine(IMAGES["odyssey2-calltest-select"])
        cpu.a = 0                                   # the skeleton's selectgame hands over with whatever A holds
        self.assertTrue(run_until(cpu, bus, lambda: bus.xram[0x10] == 3))
        self.assertEqual(bus.xram[0x13], 1)

    def test_patched_call_runs_with_the_case_inputs(self):
        # A tiny BIOS whose `multiply` stores R2 and R3 (the case's inputs, bank 1) where the test can see them.
        bios = bytearray(IMAGES["o2rom"])
        table = oc.symbols()
        at = table["multiply"]
        bios[at:at + 8] = bytes([0xFA, 0xA8, 0xFB, 0xA9, 0x93, 0, 0, 0])      # MOV A,R2 ; MOV R0,A ; MOV A,R3 ; MOV R1,A ; RETR (not reached)
        case = {"call": "multiply", "regs": {"r2": 12, "r3": 13}, "a": 0x5A}
        addr, jump, block = oc.build_case(case, table)
        cart = oc.patch(IMAGES["odyssey2-calltest"], block, addr, jump)
        cpu, bus = machine(cart, bytes(bios))
        # run to the call's first instruction: the registers of bank 1 hold the case
        self.assertTrue(run_until(cpu, bus, lambda: cpu.pc == at))
        self.assertEqual((cpu.reg(2), cpu.reg(3), cpu.a), (12, 13, 0x5A))
        self.assertEqual(bus.xram[0x10], 2)

    def test_presets_and_flags_reach_the_call(self):
        table = oc.symbols()
        case = {"call": "gfxon", "ctx": ["c", "f0"], "iram": {"0x21": "0x77"}, "xram": {"0x30": "0xEE"}}
        addr, jump, block = oc.build_case(case, table)
        cart = oc.patch(IMAGES["odyssey2-calltest"], block, addr, jump)
        cpu, bus = machine(cart)
        self.assertTrue(run_until(cpu, bus, lambda: cpu.pc == addr))
        self.assertEqual((cpu.c, cpu.f0, cpu.iram[0x21], bus.xram[0x30]), (True, True, 0x77, 0xEE))

    def test_a_jmp_that_comes_back_through_the_hook_counts_as_returned(self):
        table = oc.symbols()
        addr, jump, block = oc.build_case({"call": "selectgame", "jmp": True}, table)
        cart = oc.patch(IMAGES["odyssey2-calltest"], block, addr, jump)
        cpu, bus = machine(cart)
        self.assertTrue(run_until(cpu, bus, lambda: bus.xram[0x10] == 3))


if __name__ == "__main__":
    unittest.main()
