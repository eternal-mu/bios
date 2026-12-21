# SPDX-License-Identifier: MPL-2.0
import importlib.util
import os
import shutil
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("romfix_mod", os.path.join(HERE, "..", "romfix.py"))
romfix = importlib.util.module_from_spec(spec)
spec.loader.exec_module(romfix)
TOOLCHAIN = os.path.join(HERE, "..", "..", "..", "build", "toolchains.sh")


def m68k_prefix():
    r = subprocess.run([TOOLCHAIN, "m68k"], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else None


class PadTest(unittest.TestCase):
    def test_fills_with_byte(self):
        self.assertEqual(romfix.pad(b"\x01\x02", 5, 0xFF), b"\x01\x02\xff\xff\xff")

    def test_exact_size_unchanged(self):
        self.assertEqual(romfix.pad(b"abc", 3), b"abc")

    def test_too_large_fails(self):
        with self.assertRaises(ValueError):
            romfix.pad(b"abcd", 3)


class ChecksumTest(unittest.TestCase):
    def test_none_is_zero_width(self):
        self.assertEqual(romfix.checksum(b"abc", "none"), (0, 0))
        self.assertEqual(romfix.write_checksum(b"abc", "none", 0), b"abc")

    def test_bytesum(self):
        self.assertEqual(romfix.checksum(bytes([1, 2, 3, 250]), "bytesum"), (256, 4))

    def test_crc32_known_value(self):
        self.assertEqual(romfix.checksum(b"123456789", "crc32"), (0xCBF43926, 4))

    def test_write_then_verify_ignores_the_field(self):
        data = b"hello world!" + bytes(4)
        for algo in ("bytesum", "crc32"):
            out = romfix.write_checksum(data, algo, 12)
            self.assertEqual(len(out), len(data))
            value, width = romfix.checksum(out, algo, 12)
            self.assertEqual(int.from_bytes(out[12:16], romfix.CHECKSUMS[algo][2]), value)

    def test_write_outside_image_fails(self):
        with self.assertRaises(ValueError):
            romfix.write_checksum(b"abcdef", "bytesum", 4)


@unittest.skipIf(m68k_prefix() is None, "no m68k cross binutils")
class PinCheckTest(unittest.TestCase):
    SRC = """
	.section .calltable,"a"
	.word 0x4EF9
	.long target_a
	.word 0x4EF9
	.long target_b
	.text
target_a: rts
target_b: rts
"""
    LD = """OUTPUT_FORMAT(binary)
SECTIONS { .calltable 0x1000 : { *(.calltable) } .text 0x2000 : { *(.text) } }
"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.prefix = m68k_prefix()

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def build(self, src):
        p = lambda n: os.path.join(self.tmp, n)
        open(p("t.S"), "w").write(src)
        open(p("t.ld"), "w").write(self.LD)
        subprocess.run([self.prefix + "as", "-m68000", "-o", p("t.o"), p("t.S")], check=True)
        subprocess.run([self.prefix + "ld", "-T", p("t.ld"), "--oformat", "elf32-m68k", "-o", p("t.elf"), p("t.o")], check=True)
        subprocess.run([self.prefix + "objcopy", "-O", "binary", p("t.elf"), p("t.bin")], check=True)
        return p("t.elf"), p("t.bin")

    def pins(self, slot_a, slot_b):
        path = os.path.join(self.tmp, "pins.toml")
        open(path, "w").write(f"[image]\nbase = 0x1000\n[[pin]]\nname = 'target_a'\nslot = {slot_a}\n[[pin]]\nname = 'target_b'\nslot = {slot_b}\n")
        return path

    def test_passes_when_pinned(self):
        elf, img = self.build(self.SRC)
        self.assertEqual(romfix.pin_check(self.pins(0x1000, 0x1006), elf, img, self.prefix), [])

    def test_fails_when_slot_moved(self):
        elf, img = self.build(self.SRC)
        bad = romfix.pin_check(self.pins(0x1006, 0x1000), elf, img, self.prefix)
        self.assertEqual(len(bad), 2)
        self.assertIn("target_a", bad[0])

    def test_fails_when_symbol_moved(self):
        # Code grows ahead of target_a, so the slot follows it: still consistent. Swapping the table order is the break.
        swapped = self.SRC.replace(".long target_a", ".long TMP").replace(".long target_b", ".long target_a").replace(".long TMP", ".long target_b")
        elf, img = self.build(swapped)
        bad = romfix.pin_check(self.pins(0x1000, 0x1006), elf, img, self.prefix)
        self.assertEqual(len(bad), 2)
        self.assertIn("jumps to", bad[0])

    def test_missing_symbol_fails(self):
        elf, img = self.build(self.SRC)
        path = os.path.join(self.tmp, "p.toml")
        open(path, "w").write("[image]\nbase = 0x1000\n[[pin]]\nname = 'nope'\nslot = 0x1000\n")
        self.assertIn("missing", romfix.pin_check(path, elf, img, self.prefix)[0])

    def test_empty_pin_file_fails(self):
        elf, img = self.build(self.SRC)
        path = os.path.join(self.tmp, "empty.toml")
        open(path, "w").write("[image]\nbase = 0x1000\n")
        self.assertTrue(romfix.pin_check(path, elf, img, self.prefix))


def z80_prefix():
    r = subprocess.run([TOOLCHAIN, "z80"], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else None


@unittest.skipIf(z80_prefix() is None, "no z80 binutils")
class PinCheckZ80Test(unittest.TestCase):
    SRC = """
	.section .ctab,"ax"
	jp target_a
	jp target_b
	.text
target_a: ret
target_b: ret
"""
    LD = """OUTPUT_FORMAT(binary)
SECTIONS { .ctab 0x1F61 : { *(.ctab) } .text 0x0100 : { *(.text) } }
"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.prefix = z80_prefix()

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def build(self, src):
        p = lambda n: os.path.join(self.tmp, n)
        open(p("t.S"), "w").write(src)
        open(p("t.ld"), "w").write(self.LD)
        subprocess.run([self.prefix + "as", "-march=z80", "-o", p("t.o"), p("t.S")], check=True)
        subprocess.run([self.prefix + "ld", "-nostdlib", "-T", p("t.ld"), "--oformat", "coff-z80", "-o", p("t.elf"), p("t.o")], check=True)
        subprocess.run([self.prefix + "objcopy", "-O", "binary", p("t.elf"), p("t.bin")], check=True)
        return p("t.elf"), p("t.bin")

    def pins(self, slot_a, slot_b, jump="z80-jp"):
        path = os.path.join(self.tmp, "pins.toml")
        open(path, "w").write(f"[image]\nbase = 0x0100\njump = '{jump}'\n[[pin]]\nname = 'target_a'\nslot = {slot_a}\n[[pin]]\nname = 'target_b'\nslot = {slot_b}\n")
        return path

    def test_passes_with_three_byte_slots(self):
        elf, img = self.build(self.SRC)
        self.assertEqual(romfix.pin_check(self.pins(0x1F61, 0x1F64), elf, img, self.prefix), [])

    def test_fails_when_slots_swapped(self):
        elf, img = self.build(self.SRC)
        bad = romfix.pin_check(self.pins(0x1F64, 0x1F61), elf, img, self.prefix)
        self.assertEqual(len(bad), 2)
        self.assertIn("jumps to", bad[0])

    def test_fails_when_slot_is_not_a_jp(self):
        elf, img = self.build(self.SRC.replace("jp target_b", "call target_b"))
        bad = romfix.pin_check(self.pins(0x1F61, 0x1F64), elf, img, self.prefix)
        self.assertEqual(len(bad), 1)
        self.assertIn("not jp nn", bad[0])

    def test_fails_when_slot_outside_image(self):
        elf, img = self.build(self.SRC)
        self.assertIn("outside", romfix.pin_check(self.pins(0x1F61, 0x9000), elf, img, self.prefix)[0])

    def test_unknown_jump_form_fails(self):
        elf, img = self.build(self.SRC)
        self.assertIn("unknown jump form", romfix.pin_check(self.pins(0x1F61, 0x1F64, "bogus"), elf, img, self.prefix)[0])

    def symbols(self, a_addr, b_addr):
        path = os.path.join(self.tmp, "sym.toml")
        open(path, "w").write(f"[image]\nbase = 0x0100\njump = 'z80-jp'\n[[symbol]]\nname = 'target_a'\naddress = {a_addr}\n[[symbol]]\nname = 'target_b'\naddress = {b_addr}\n")
        return path

    def test_symbols_alone_pass_at_their_addresses(self):
        elf, img = self.build(self.SRC)
        self.assertEqual(romfix.pin_check(self.symbols(0x0100, 0x0101), elf, img, self.prefix), [])

    def test_symbol_at_the_wrong_address_fails(self):
        elf, img = self.build(self.SRC)
        bad = romfix.pin_check(self.symbols(0x0100, 0x0200), elf, img, self.prefix)
        self.assertEqual(len(bad), 1)
        self.assertIn("expected at $000200", bad[0])

    def test_missing_symbol_entry_fails(self):
        elf, img = self.build(self.SRC)
        path = os.path.join(self.tmp, "m.toml")
        open(path, "w").write("[image]\nbase = 0x0100\njump = 'z80-jp'\n[[symbol]]\nname = 'nope'\naddress = 0\n")
        self.assertIn("missing", romfix.pin_check(path, elf, img, self.prefix)[0])


class LabelFilePinCheck(unittest.TestCase):
    """6502 images have no ELF: pin-check reads the ld65 label file (`-Ln`) and checks [[symbol]] addresses."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.lbl = os.path.join(self.tmp, "t.lbl")
        with open(self.lbl, "w") as f:
            f.write("al 00FC03 .sysirq\nal 00FCB2 .xitvbl\nal 000010 .local\n")
        self.img = os.path.join(self.tmp, "t.bin")
        open(self.img, "wb").write(bytes(0x800))

    def pins(self, body):
        path = os.path.join(self.tmp, "pins.toml")
        open(path, "w").write("[image]\nbase = 0xF800\n" + body)
        return path

    def test_symbols_at_their_addresses_pass(self):
        pins = self.pins("[[symbol]]\nname = 'sysirq'\naddress = 0xFC03\n[[symbol]]\nname = 'xitvbl'\naddress = 0xFCB2\n")
        self.assertEqual(romfix.pin_check(pins, self.lbl, self.img, ""), [])

    def test_symbol_at_the_wrong_address_fails(self):
        bad = romfix.pin_check(self.pins("[[symbol]]\nname = 'xitvbl'\naddress = 0xFCB3\n"), self.lbl, self.img, "")
        self.assertEqual(len(bad), 1)
        self.assertIn("expected at $00FCB3", bad[0])

    def test_missing_label_fails(self):
        self.assertIn("missing", romfix.pin_check(self.pins("[[symbol]]\nname = 'nope'\naddress = 0\n"), self.lbl, self.img, "")[0])

    def test_empty_pin_file_fails(self):
        self.assertTrue(romfix.pin_check(self.pins(""), self.lbl, self.img, ""))

    def test_label_parser_strips_the_dot_and_ignores_other_lines(self):
        open(self.lbl, "a").write("junk line\nal 0000FF .x\n")
        syms = romfix.lbl_symbols(self.lbl)
        self.assertEqual(syms["x"], 0xFF)
        self.assertNotIn("junk", syms)


class PinCheckNoiTest(unittest.TestCase):
    """The 8048 has no ELF: the Macroassembler AS writes a NoICE symbol file, and the pins are all [[symbol]] entries."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(lambda: shutil.rmtree(self.tmp))
        self.noi = os.path.join(self.tmp, "x.noi")
        open(self.noi, "w").write("CASE 1\nDEFINE SelectGame 0x2C3\nDEFINE Init 0xF1\nFILE x.a48 0x0\nLINE 3 0x0\nENDFILE 0x2C3\n")

    def pins(self, a, b):
        path = os.path.join(self.tmp, "p.toml")
        open(path, "w").write(f"[[symbol]]\nname = 'SelectGame'\naddress = {a}\n[[symbol]]\nname = 'Init'\naddress = {b}\n")
        return path

    def test_reads_define_lines_only(self):
        self.assertEqual(romfix.noi_symbols(self.noi), {"SelectGame": 0x2C3, "Init": 0xF1})

    def test_symbols_at_their_addresses_pass(self):
        self.assertEqual(romfix.pin_check(self.pins(0x2C3, 0xF1), self.noi, "/dev/null", ""), [])

    def test_symbol_at_the_wrong_address_fails(self):
        bad = romfix.pin_check(self.pins(0x2C3, 0xF2), self.noi, "/dev/null", "")
        self.assertEqual(len(bad), 1)
        self.assertIn("Init: expected at $0000F2", bad[0])

    def test_names_are_case_sensitive(self):
        path = os.path.join(self.tmp, "c.toml")
        open(path, "w").write("[[symbol]]\nname = 'selectgame'\naddress = 0x2C3\n")
        self.assertIn("missing", romfix.pin_check(path, self.noi, "/dev/null", "")[0])


if __name__ == "__main__":
    unittest.main()
