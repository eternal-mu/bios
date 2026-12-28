# SPDX-License-Identifier: MPL-2.0
"""The boot screen of the committed images (or INTV_EXEC / INTV_GROM) frame by frame, run from reset by machine.py with its graphics ROM, against the still picture gen_boot.py makes."""
import os
import unittest

import gen_boot as gb
import machine

HERE = os.path.dirname(os.path.abspath(__file__))


def _read(env, name):
    with open(os.environ.get(env) or os.path.join(HERE, "prebuilt", name), "rb") as f:
        return f.read()


IMAGE = _read("INTV_EXEC", "exec.bin")
GROM = _read("INTV_GROM", "grom.bin")


def shown(screen):
    """A BACKTAB of graphics ROM cards as {cell: (eight pattern rows, foreground colour)}, blank cards left out."""
    out = {}
    for cell, word in enumerate(screen):
        card = word >> 3 & 0xFF
        rows = tuple(GROM[card * 8:card * 8 + 8])
        if any(rows):
            out[cell] = (rows, word & 7)
    return out


def brand(state):
    return {c: (tuple(p), gb.PALETTE[ci]) for c, (p, ci) in state.items() if any(p)}


FIRST = 12          # the first frame with a picture
SHOWN = 88          # frames the picture is up: the brand Grow's motion and its half-second hold
HANDOFF = 0x106C    # the continue point, which the post-title path goes through
PHASE = (100, 8385)  # interrupts taken and cycles since the last, when a press-less boot of 0.4.0 got there; good to about 100
BACKTAB_END = machine.BACKTAB + machine.CELLS
PLAY = (range(0x14CA, 0x14F1), range(0x1107, 0x1112))   # where the startup picture's code sits (exec_title.s)


class BootScreen(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pictures = [shown(s) for s in machine.Machine(IMAGE, grom=GROM).frames(140)]

    def test_nothing_before_the_picture(self):
        self.assertEqual(self.pictures[:FIRST], [{}] * FIRST)

    def test_a_still_picture_of_the_brands_last_frame_from_the_first_frame_to_the_title(self):
        still = brand(gb.picture())
        self.assertEqual(self.pictures[FIRST:FIRST + SHOWN], [still] * SHOWN)

    def test_the_title_comes_after_the_brands_whole_length(self):
        self.assertEqual(SHOWN, gb.SHOWN)
        self.assertNotEqual(self.pictures[FIRST + SHOWN], brand(gb.picture()))

    def test_the_title_code_is_reached_in_the_same_frame_and_within_50_cycles_of_the_animations(self):
        """The press-less hand-off follows it without waiting for a frame: a program sees this phase."""
        m = machine.Machine(IMAGE, machine.cartridge(flags=0x80, extra={machine.TITLE + 6: 0x2B7}), grom=GROM)      # `pulr r7`: straight on
        while m.count < 200 and m.cpu.r[7] != HANDOFF:
            cpu = m.cpu
            cpu.step()
            if cpu.cycles >= m.next_frame and cpu.ie and cpu.interruptible:
                m.next_frame += machine.FRAME
                m.count += 1
                cpu.interrupt()
        self.assertEqual(m.count, PHASE[0])
        self.assertLessEqual(abs(m.cpu.cycles - (m.next_frame - machine.FRAME) - PHASE[1]), 50)

    def test_a_foreign_graphics_rom_cannot_make_the_picture_write_past_the_screen(self):
        """The picture's bytes are read from the graphics ROM: with another one in its place the draw stops at the screen's end."""
        for fill in (0x00, 0x01, 0x5E, 0x5F, 0xFF):
            with self.subTest(byte=fill):
                m = machine.Machine(IMAGE, grom=bytes([fill]) * 2048)
                stray, drawn = [], []

                def write(address, value, cpu=m.cpu, inner=m.cpu.write):
                    if any(cpu.r[7] in piece for piece in PLAY):
                        if machine.BACKTAB <= address < BACKTAB_END:
                            drawn.append(address)
                        elif not 0x02F0 <= address < 0x0300:    # (the stack: its own call)
                            stray.append((cpu.r[7], address))
                    inner(address, value)
                m.cpu.write = write
                m.frames(130)
                self.assertEqual(stray, [])
                self.assertGreater(len(drawn) + (fill < 0x5F), 0)


if __name__ == "__main__":
    unittest.main()
