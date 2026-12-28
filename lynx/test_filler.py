# SPDX-License-Identifier: MPL-2.0
"""No path through the built Lynx image reaches an undocumented 65C02 opcode: cores disagree on how long those are, so filler must never run."""
import os
import unittest

IMAGE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "prebuilt", "lynxboot.bin")
BASE = 0xFE00
CART_ENTRIES = (0xFE00, 0xFE4A)     # seek and the frame loader, which loaders on a cartridge call

# documented 65C02 opcodes by length in bytes (the Lynx's part has no bit instructions, WAI or STP)
LENGTHS = {
    1: "00 08 0a 18 1a 28 2a 38 3a 40 48 4a 58 5a 60 68 6a 78 7a 88 8a 98 9a a8 aa b8 ba c8 ca d8 da e8 ea f8 fa",
    2: "01 04 05 06 09 10 11 12 14 15 16 21 24 25 26 29 30 31 32 34 35 36 41 45 46 49 50 51 52 55 56 61 64 65 66 69 70 71 72 74 75 76 "
       "80 81 84 85 86 89 90 91 92 94 95 96 a0 a1 a2 a4 a5 a6 a9 b0 b1 b2 b4 b5 b6 c0 c1 c4 c5 c6 c9 d0 d1 d2 d5 d6 "
       "e0 e1 e4 e5 e6 e9 f0 f1 f2 f5 f6",
    3: "0c 0d 0e 19 1c 1d 1e 20 2c 2d 2e 39 3c 3d 3e 4c 4d 4e 59 5d 5e 6c 6d 6e 79 7c 7d 7e 8c 8d 8e 99 9c 9d 9e ac ad ae b9 bc bd be "
       "cc cd ce d9 dd de ec ed ee f9 fd fe",
}
LENGTH = {int(op, 16): n for n, ops in LENGTHS.items() for op in ops.split()}
BRANCHES = {0x10, 0x30, 0x50, 0x70, 0x90, 0xB0, 0xD0, 0xF0}
BRA, JSR, JMP = 0x80, 0x20, 0x4C
ENDS = {0x00, 0x40, 0x60, 0x6C, 0x7C}   # BRK, RTI, RTS and the indirect jumps


def walk(image, entries):
    """(addresses of the instructions reached, [(address, opcode)] that are not documented) from the entries, following both ways of every branch."""
    seen, bad, todo = set(), [], list(entries)
    while todo:
        pc = todo.pop()
        if pc in seen or not BASE <= pc < BASE + len(image):     # outside the image: the program the ROM hands over to
            continue
        seen.add(pc)
        op = image[pc - BASE]
        if op not in LENGTH:
            bad.append((pc, op))
            continue
        arg = image[pc - BASE + 1:pc - BASE + LENGTH[op]]
        following = pc + LENGTH[op]
        if op in BRANCHES or op == BRA:
            todo.append(following + arg[0] - (256 if arg[0] > 127 else 0))
        elif op in (JSR, JMP):
            todo.append(arg[0] | arg[1] << 8)
        if op not in ENDS and op not in (BRA, JMP):
            todo.append(following)
    return seen, bad


class FillerTest(unittest.TestCase):
    def test_the_walk_flags_an_undocumented_opcode_after_a_call(self):
        image = bytes([0x20, 0x04, 0xFE, 0xFF, 0x60])    # jsr $FE04, a filler byte, rts
        self.assertEqual(walk(image, [BASE])[1], [(0xFE03, 0xFF)])

    def test_no_path_runs_an_undocumented_opcode(self):
        with open(IMAGE, "rb") as f:
            image = f.read()
        vectors = [image[i] | image[i + 1] << 8 for i in (0x1FA, 0x1FC, 0x1FE)]
        seen, bad = walk(image, [*CART_ENTRIES, *(v for v in vectors if v != 0xFFFF)])
        self.assertEqual(["$%04X: $%02X" % b for b in bad], [])
        self.assertGreater(len(seen), 150)              # the walk really went through the ROM
