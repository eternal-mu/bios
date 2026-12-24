# SPDX-License-Identifier: MPL-2.0
"""The Saturn scaffolding builds a right-sized image whose fixed addresses match pins.toml, and the pinned work-RAM slots match the test disc's layout
(the build tests are skipped when no SH toolchain is installed; the table tests always run)."""
import importlib.util
import os
import struct
import subprocess
import tempfile
import tomllib
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SIZE = 512 * 1024


def _layout():
    spec = importlib.util.spec_from_file_location("saturn_disc_layout", os.path.join(ROOT, "testcarts", "saturn", "layout.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _pins():
    with open(os.path.join(HERE, "pins.toml"), "rb") as f:
        return tomllib.load(f)


def _toolchain():
    return subprocess.run([os.path.join(ROOT, "build", "toolchains.sh"), "sh"], capture_output=True).returncode == 0


class ToolchainTest(unittest.TestCase):
    def test_the_packages_ci_installs_include_the_compiler(self):   # the image is C plus assembly: binutils alone cannot build it
        out = subprocess.run([os.path.join(ROOT, "build", "ci-deps.sh"), "saturn"], capture_output=True, text=True, check=True)
        self.assertEqual(out.stdout.split(), ["binutils-sh4-linux-gnu", "gcc-13-sh4-linux-gnu"])


class CompilerPinTest(unittest.TestCase):
    """The image is GCC 13's: another major builds other bytes, so the build takes no other (tools faked with scripts that name a version)."""

    def run_with(self, compilers, *command):
        with tempfile.TemporaryDirectory() as tmp:
            tools = dict.fromkeys(("as", "ld", "objcopy", "nm"), "2.42")
            for name, version in {**tools, **compilers}.items():
                path = os.path.join(tmp, "sh4-linux-gnu-" + name)
                with open(path, "w") as f:
                    f.write("#!/bin/sh\necho %s\n" % version)
                os.chmod(path, 0o755)
            prefix = os.path.join(tmp, "sh4-linux-gnu-")
            env = dict(os.environ, BINUTILS_PREFIX=prefix, HOME=tmp)
            return prefix, subprocess.run(list(command), env=env, capture_output=True, text=True)

    def compiler(self, compilers):
        return self.run_with(compilers, os.path.join(ROOT, "build", "toolchains.sh"), "sh", "--cc")

    def test_the_versioned_compiler_is_called(self):
        prefix, r = self.compiler({"gcc": "15.2.0", "gcc-13": "13.4.0"})
        self.assertEqual((r.returncode, r.stdout.strip()), (0, prefix + "gcc-13"), r.stderr)

    def test_an_unversioned_compiler_is_taken_when_it_is_a_13(self):
        prefix, r = self.compiler({"gcc": "13.3.0"})
        self.assertEqual((r.returncode, r.stdout.strip()), (0, prefix + "gcc"), r.stderr)

    def test_another_major_stops_both_builds_with_one_line(self):
        for script in (os.path.join(HERE, "build.sh"), os.path.join(ROOT, "testcarts", "saturn", "build.sh")):
            with tempfile.TemporaryDirectory() as out:
                _, r = self.run_with({"gcc": "15.2.0"}, script, out)
                self.assertNotEqual(r.returncode, 0, script)
                self.assertEqual(os.listdir(out), [], script)
            self.assertEqual(len(r.stderr.splitlines()), 1, r.stderr)
            for words in ("GCC 13", "15.2.0", "gcc-13-sh4-linux-gnu"):
                self.assertIn(words, r.stderr)


class PinTableTest(unittest.TestCase):
    def test_ram_slots_match_the_test_disc_layout(self):
        L = _layout()
        slots = {s["name"]: s["address"] for s in _pins()["ram_slot"]}
        for name, addr in L.SLOTS.items():
            self.assertEqual(slots.get(name), addr, name)
        self.assertEqual(slots["clock_mode"], L.BIOS_CLOCK_WORD)
        self.assertEqual(slots["mask_stored"], L.BIOS_MASK_WORD)
        self.assertEqual(slots["pri_table"], L.PRI_TABLE)
        self.assertEqual(set(slots) - set(L.SLOTS), {"clock_mode", "mask_stored", "pri_table"})

    def test_ram_slots_are_aligned_distinct_work_ram_words(self):
        slots = _pins()["ram_slot"]
        addrs = [s["address"] for s in slots]
        self.assertEqual(len(set(addrs)), len(addrs))
        for s in slots:
            self.assertEqual(s["address"] % 4, 0, s["name"])
            self.assertTrue(0x06000000 <= s["address"] < 0x06002000, s["name"])   # the system's first 8 KiB of work RAM
            self.assertIn(s["kind"], ("function", "data"), s["name"])

    def test_the_fixed_rom_longwords_are_pinned_where_the_test_disc_calls(self):
        pinned = {s["name"]: s["address"] for s in _pins()["symbol"]}
        for addr in _layout().ROM_CALLS:
            self.assertEqual(pinned.get("rom_call_%x" % addr), addr, hex(addr))

    def test_rom_symbols_are_inside_the_image(self):
        for s in _pins()["symbol"]:
            self.assertTrue(0 <= s["address"] < SIZE, s["name"])


@unittest.skipUnless(_toolchain(), "no SH toolchain")
class BuildTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        env = dict(os.environ, KEEP_ELF=os.path.join(cls.tmp.name, "elf"))
        subprocess.run([os.path.join(HERE, "build.sh"), os.path.join(cls.tmp.name, "out")], check=True, capture_output=True, env=env)
        cls.img = open(os.path.join(cls.tmp.name, "out", "saturn.bin"), "rb").read()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_image_is_512_kib(self):
        self.assertEqual(len(self.img), SIZE)

    def test_image_ends_padded(self):
        self.assertEqual(self.img[-1], 0xFF)

    def test_power_on_words_point_into_the_rom_and_the_stack_into_work_ram(self):
        pc, sp, mpc, msp = struct.unpack(">4I", self.img[:16])
        for p in (pc, mpc):
            self.assertTrue(0x400 <= p < SIZE and p % 2 == 0, hex(p))
        for s in (sp, msp):
            self.assertTrue(0x06000000 <= s <= 0x06100000 and s % 4 == 0, hex(s))

    def test_every_vector_word_points_at_code(self):
        words = struct.unpack(">%dI" % (0x400 // 4), self.img[:0x400])
        for i, w in enumerate(words):
            if i in (1, 3, 0x80):   # the two stack-pointer words; 0x80 is the slave's second entry (below)
                continue
            self.assertTrue(0x400 <= w < SIZE and w % 2 == 0, "vector %d: %s" % (i, hex(w)))

    def test_the_slaves_second_entry_branches_to_reset(self):   # one of our two cores starts the slave at 0x20000200
        pc = struct.unpack(">I", self.img[:4])[0]
        op, after = struct.unpack(">HH", self.img[0x200:0x204])
        self.assertEqual(op >> 12, 0xA, "0x200 holds no bra")
        self.assertEqual(0x200 + 4 + 2 * ((op & 0x0FFF) - (0x1000 if op & 0x800 else 0)), pc)
        self.assertEqual(after, 0x0009)   # nop in the delay slot

    def test_each_fixed_rom_longword_holds_a_routine_that_only_returns(self):
        for addr in _layout().ROM_CALLS:
            routine = struct.unpack(">I", self.img[addr:addr + 4])[0]
            self.assertTrue(0x400 <= routine < SIZE and routine % 2 == 0, "%x: %x" % (addr, routine))
            self.assertEqual(struct.unpack(">HH", self.img[routine:routine + 4]), (0x000B, 0x0009), hex(addr))   # rts, nop

    def test_each_other_file_name_gets_the_same_image(self):   # one image for every area; emulators ask for it under different names
        for name in ("saturn-jp.bin", "saturn-yaba.bin"):
            with open(os.path.join(self.tmp.name, "out", name), "rb") as f:
                self.assertEqual(f.read(), self.img, name)

    def test_pin_check_passes(self):
        out = subprocess.run(["python3", "-I", os.path.join(ROOT, "tools", "romfix", "romfix.py"), "pin-check", "--pins", os.path.join(HERE, "pins.toml"),
                              "--elf", os.path.join(self.tmp.name, "elf", "saturn.elf"), "--image", os.path.join(self.tmp.name, "out", "saturn.bin"),
                              "--prefix", subprocess.run([os.path.join(ROOT, "build", "toolchains.sh"), "sh"], capture_output=True, text=True).stdout.strip()],
                             capture_output=True, text=True, env=dict(os.environ, LD_LIBRARY_PATH=_libpath()))
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)


def _libpath():
    tc = os.path.expanduser("~/.cache/reliabios/toolchains/sh/usr/lib/x86_64-linux-gnu")
    cur = os.environ.get("LD_LIBRARY_PATH", "")
    return tc + (":" + cur if cur else "") if os.path.isdir(tc) else cur


if __name__ == "__main__":
    unittest.main()
