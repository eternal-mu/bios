# SPDX-License-Identifier: MPL-2.0
"""The idle loop as programs see it, on the committed image (or the one INTV_EXEC names) run from reset by machine.py."""
import os
import unittest

import machine

HERE = os.path.dirname(os.path.abspath(__file__))
with open(os.environ.get("INTV_EXEC") or os.path.join(HERE, "prebuilt", "exec.bin"), "rb") as _f:
    IMAGE = _f.read()

LOOP, PASS_END = 0x108F, 0x10A9
MARK = 0x0230


class IdleLoop(unittest.TestCase):
    def started(self, program):
        """A machine run from reset through the title's press to the program's first instruction."""
        m = machine.Machine(IMAGE, machine.cartridge(program=program))
        m.frames(10)                            # the boot clears $01FE and $01FF with the RAM: they are ports on the machine
        for pad in machine.PADS:
            m.mem[pad] = machine.RELEASED
        m.frames(120)
        m.mem[machine.PADS[1]] = 0x5F           # the top button ends the title
        m.frames(3)
        m.mem[machine.PADS[1]] = machine.RELEASED
        m.frames(3)
        return m

    def test_10a9_goes_back_to_the_idle_loop(self):
        # mvi MARK,r0; incr r0; mvo r0,MARK; j $10A9: the program runs once and then the loop idles
        m = self.started((0x280, MARK, 0x008, 0x240, MARK, 0x004, 0x310, 0x0A9))
        m.frames(20)
        self.assertEqual(m.mem.get(MARK), 1)

    def test_10a0_runs_the_loop_on_from_the_scan(self):
        # mvi MARK,r0; incr r0; mvo r0,MARK; j $10A0
        m = self.started((0x280, MARK, 0x008, 0x240, MARK, 0x004, 0x310, 0x0A0))
        m.frames(20)
        m.mem[machine.PADS[1]] = 0x5F           # the loop still scans: the left pad's top button is latched
        m.frames(20)
        self.assertEqual((m.mem.get(MARK), m.mem.get(0x0121)), (1, 1))

    def test_the_registers_the_loop_waits_with(self):
        m = self.started((0x00AF,))
        m.frames(20)
        for _ in range(20000):
            m.cpu.step()
            if m.cpu.r[7] == LOOP:
                break
        self.assertEqual((m.cpu.r[1], m.cpu.r[4], m.cpu.r[5]), (0x0120, 0, PASS_END))


if __name__ == "__main__":
    unittest.main()
