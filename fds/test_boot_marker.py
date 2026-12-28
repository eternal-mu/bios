# SPDX-License-Identifier: MPL-2.0
"""The warm-restart marker ($0102 = $35, $0103 = $AC) is written at the hand-off: until then a reset starts the boot again.

The first boot runs here on drivesim.py with the title, the load and the hold stubbed out (they need interrupts and a picture)."""
import os
import subprocess
import tempfile
import unittest

import drivesim

GAME = 0x6000
FRAME = 29_781
TAIL = 48_604               # from the hold's return to the program's first instruction: the hand-off's place in the frame hangs on it
CLC_RTS, LDA0_RTS, RTS = b"\x18\x60", b"\xA9\x00\x60", b"\x60"
STUBS = {"BootTitle": CLC_RTS, "BootLoadFiles": LDA0_RTS, "BootHold": RTS}
IMAGE, LABELS = b"", {}


def setUpModule():
    global IMAGE, LABELS
    here = os.path.dirname(os.path.abspath(__file__))
    with tempfile.TemporaryDirectory() as out:
        subprocess.run([os.path.join(here, "build.sh"), out], check=True, stdout=subprocess.DEVNULL, env={**os.environ, "KEEP_ELF": out, "DEFS": "-g"})    # -g: every label, not only the exported ones
        with open(os.path.join(out, "disksys.bin"), "rb") as f:
            IMAGE = f.read()
        with open(os.path.join(out, "disksys.lbl")) as f:
            LABELS = {name.lstrip("."): int(at, 16) for _, at, name in (line.split() for line in f if line.strip())}


class Screen(drivesim.Machine):
    def read(self, at):
        return 0x80 if at == 0x2002 else super().read(at)       # a vertical blank at every poll


class MarkerTest(unittest.TestCase):
    def boot(self):
        image = bytearray(IMAGE)
        for name, code in STUBS.items():
            at = LABELS[name] - 0xE000
            image[at:at + len(code)] = code
        m = Screen(bytes(image), [])
        m.write(0xDFFC, GAME & 0xFF)
        m.write(0xDFFD, GAME >> 8)
        m.pc = m.word(0xFFFC)
        seen, written, level, held = {}, None, None, None
        for _ in range(1_000_000):
            if m.pc == GAME:
                break
            for name in STUBS:
                if m.pc == LABELS[name]:
                    seen[name] = (m.ram[0x102], m.ram[0x103])
                    if name == "BootHold":
                        level = (m.s + 2) & 0xFF                # the stack once it has returned
            if held is None and level is not None and m.s == level:
                held = m.cycle
            m.step()
            if written is None and (m.ram[0x102], m.ram[0x103]) == (0x35, 0xAC):
                written = m.cycle
        self.assertEqual(m.pc, GAME, "the boot did not hand off")
        return m, seen, written, held

    def test_the_marker_is_not_there_while_the_boot_runs(self):
        _, seen, _, _ = self.boot()
        self.assertEqual(sorted(seen), sorted(STUBS))
        for name, marker in seen.items():
            with self.subTest(at=name):
                self.assertNotEqual(marker[0], 0x35)
                self.assertNotEqual(marker[1], 0xAC)

    def test_the_marker_is_there_at_the_hand_off_and_written_in_the_last_frame(self):
        m, _, written, _ = self.boot()
        self.assertEqual((m.ram[0x102], m.ram[0x103]), (0x35, 0xAC))
        self.assertLess(m.cycle - written, FRAME)

    def test_the_hand_off_keeps_its_place(self):
        m, _, _, held = self.boot()
        self.assertEqual(m.cycle - held, TAIL)


if __name__ == "__main__":
    unittest.main()
