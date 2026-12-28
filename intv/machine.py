# SPDX-License-Identifier: MPL-2.0
"""The Executive run from reset with a made-up cartridge, for the unit tests: cp1610.py plus a frame interrupt every FRAME cycles. No STIC or PSG behaviour: their registers are memory.

`Machine.frames(n)` runs until n more interrupts were taken and returns the screen (BACKTAB) as it stood at each of them."""
from __future__ import annotations

import cp1610

FRAME = 14934           # CPU cycles in an NTSC frame
HDR = 0x5000
BACKTAB = 0x0200
CELLS = 240
GROM = 0x3000           # the graphics ROM, readable by the CPU
TITLE = 0x5030
START = 0x5080
PADS = (0x01FE, 0x01FF)
RELEASED = 0xFF


def decles(word):
    """A 16-bit header word as the cartridge stores it: low byte, then high byte."""
    return [word & 0xFF, word >> 8]


def cartridge(program=(0x00AF,), title="TEST", year=80, flags=0, mode=0, extra=None):
    """A cartridge image {address: word}: header, title and a program at START (default `jr r5`: back to the Executive's idle loop)."""
    mem = {HDR + i: 0 for i in range(0x40)}
    for offset, word in ((0x04, START), (0x0A, TITLE)):
        mem[HDR + offset], mem[HDR + offset + 1] = decles(word)
    mem[HDR + 0x0C] = flags
    mem[HDR + 0x0E] = mode
    for i, c in enumerate([year] + [ord(c) for c in title] + [0]):
        mem[TITLE + i] = c
    mem[TITLE + len(title) + 2] = 0x00AF        # the post-title code: `jr r5` (the title's return, unused unless flags bit 7)
    for i, w in enumerate(program):
        mem[START + i] = w
    mem.update(extra or {})
    return mem


class Machine:
    def __init__(self, image: bytes, cart=None, grom: bytes = b""):
        mem = {cp1610.EXEC_BASE + i: (image[2 * i] << 8) | image[2 * i + 1] for i in range(len(image) // 2)}
        mem.update({0x4800: 0xFFFF, 0x7000: 0xFFFF})      # empty windows: no early bypass
        mem.update({GROM + i: b for i, b in enumerate(grom)})
        mem.update(cart or cartridge())
        for pad in PADS:
            mem[pad] = RELEASED
        self.cpu = cp1610.CPU(mem)
        self.cpu.r[7] = cp1610.EXEC_BASE
        self.mem = mem
        self.next_frame = FRAME
        self.count = 0

    def screen(self):
        return tuple(self.mem.get(BACKTAB + i, 0) for i in range(CELLS))

    def run_to_frame(self):
        """Run until the next interrupt is taken."""
        cpu = self.cpu
        while True:
            cpu.step()
            if cpu.cycles >= self.next_frame and cpu.ie and cpu.interruptible:
                self.next_frame += FRAME
                self.count += 1
                cpu.interrupt()
                return

    def frames(self, n):
        out = []
        for _ in range(n):
            self.run_to_frame()
            out.append(self.screen())
        return out
