# SPDX-License-Identifier: MPL-2.0
"""bench: a model of the Neo Geo sound board around the Z80 core in tools/z80sim, for tests of sm1.

It models only what the public documents give: static code at $0000-$7FFF, work RAM at
$F800-$FFFF, the command latch and NMI (ports $00, $08, $18), the reply latch (port $0C), and a YM2610 that tracks whether anything
is audible and whether the Z80 respected the chip's busy flag. It never reads a real image: it runs whatever file it is given.
Timing is in T-states at 4 MHz (4,000,000 per second; a frame is about 66,667).
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "tools", "z80sim"))
from z80 import CPU  # noqa: E402

CLOCK = 4_000_000
FRAME_T = CLOCK // 60
RAM_BASE = 0xF800
BUSY_T = 96          # T-states the chip stays busy after a data write: longer than the datasheet's, so a polling driver is proven safe
ADDR_GAP_T = 8       # minimum T-states between an address write and its data write
PORTS_WRITTEN = {0x00, 0x04, 0x05, 0x06, 0x07, 0x08, 0x0C, 0x18}
TIMER_A_T = 72       # T-states a count of timer A: 18 us (144 clocks of the chip's 8 MHz)


class YM2610:
    """Tracks what makes sound. Registers are from the YM2610 register map (public wiki, W7)."""

    def __init__(self):
        self.ssg = [0] * 16
        self.fm_on = {1: 0, 2: 0, 5: 0, 6: 0}        # channel -> operator key mask
        self.fm_tl = {}                              # (chip port, register) -> value for $40-$4F
        self.fm_rr = {}                              # (chip port, register) -> value for $80-$8F
        self.adpcm_a_on = [False] * 6
        self.adpcm_a_pan = [0] * 6
        self.adpcm_b_start = False
        self.adpcm_b_lr = 0
        self.adpcm_b_vol = 0
        self.timer_ctl = 0

    def load_noise(self):
        """A chip left in a worst-case state by whatever ran before: everything sounding."""
        self.ssg = [0] * 7 + [0x00] + [0x1F, 0x1F, 0x1F] + [0] * 5
        self.fm_on = {1: 0xF, 2: 0xF, 5: 0xF, 6: 0xF}
        self.adpcm_a_on = [True] * 6
        self.adpcm_a_pan = [0xDF] * 6
        self.adpcm_b_start, self.adpcm_b_lr, self.adpcm_b_vol = True, 0xC0, 0xFF
        self.timer_ctl = 0x0F

    def write(self, chip_port, reg, val):
        if chip_port == 0:
            if reg < 0x10:
                self.ssg[reg] = val
            elif reg == 0x10:
                self.adpcm_b_start = bool(val & 0x80) and not val & 0x01
            elif reg == 0x11:
                self.adpcm_b_lr = val
            elif reg == 0x1B:
                self.adpcm_b_vol = val
            elif reg == 0x27:
                self.timer_ctl = val
            elif reg == 0x28:
                ch = val & 7
                if ch in self.fm_on:
                    self.fm_on[ch] = val >> 4
        elif reg == 0x00:
            for i in range(6):
                if val >> i & 1:
                    self.adpcm_a_on[i] = not val & 0x80
        elif 0x08 <= reg <= 0x0D:
            self.adpcm_a_pan[reg - 8] = val
        if 0x40 <= reg <= 0x4F:
            self.fm_tl[(chip_port, reg)] = val
        elif 0x80 <= reg <= 0x8F:
            self.fm_rr[(chip_port, reg)] = val

    def audible(self):
        """What is still sounding, as a list of reasons (empty = silent)."""
        out = []
        for c in range(3):
            vol = self.ssg[8 + c]
            if (vol & 0x1F) and not (self.ssg[7] >> c & 1 and self.ssg[7] >> (c + 3) & 1):
                out.append(f"ssg{c}")
        out += [f"fm{ch}" for ch, m in self.fm_on.items() if m]
        out += [f"adpcm-a{i}" for i, on in enumerate(self.adpcm_a_on) if on and self.adpcm_a_pan[i] & 0xC0]
        if self.adpcm_b_start and self.adpcm_b_vol and self.adpcm_b_lr & 0xC0:
            out.append("adpcm-b")
        if self.timer_ctl & 0x03:
            out.append("timer-running")
        return out


class Board:
    def __init__(self, image, noisy=True):
        assert len(image) == 131072, "sm1 is 131072 bytes"
        self.rom = bytes(image)
        self.ram = bytearray(0x800)
        self.t = 0
        self.cpu = CPU(self)
        self.ym = YM2610()
        if noisy:
            self.ym.load_noise()
        self.latch = 0
        self.latch_pending = False
        self.nmi_enabled = False
        self.reply = 0
        self.reply_log = []         # (t, value) for every write to port $0C
        self.ym_log = []            # (t, chip port, register, value)
        self.violations = []        # chip protocol breaks: write while busy, data too soon after the address
        self.stray_ports = []       # (t, port, 'r'|'w') for ports the model does not use
        self.stray_writes = []      # (t, address) writes outside work RAM
        self.rom_reads_high = 0     # reads of $8000-$F7FF (the banked windows)
        self.min_sp = 0xFFFF
        self.rom_steps = 0
        self.ram_steps = 0
        self._busy_until = 0
        self._ta = [0, 0]            # registers $24 (the top eight bits of timer A) and $25 (the low two)
        self._ta_ctl = 0
        self._ta_next = None        # T-state of the next overflow while the timer is loaded
        self.timer_a_flag = False
        self._addr = {0: None, 1: None}
        self._addr_t = {0: -999, 1: -999}

    # --- bus for the CPU ---------------------------------------------------------------------------------------------------
    def read(self, addr):
        if addr < 0x8000:
            return self.rom[addr]
        if addr >= RAM_BASE:
            return self.ram[addr - RAM_BASE]
        self.rom_reads_high += 1
        return 0xFF

    def write(self, addr, val):
        if addr >= RAM_BASE:
            self.ram[addr - RAM_BASE] = val
        else:
            self.stray_writes.append((self.t, addr))

    def port_in(self, port, high=0):
        if port == 0x00:
            self.latch_pending = False
            return self.latch
        if port == 0x04:
            self._timer()
            return (0x80 if self.t < self._busy_until else 0x00) | (0x01 if self.timer_a_flag else 0x00)
        if port in (0x05, 0x06):
            return 0x00
        self.stray_ports.append((self.t, port, "r"))
        return 0xFF

    def port_out(self, port, val, high=0):
        if port == 0x00:
            self.latch = 0
            self.latch_pending = False
        elif 0x04 <= port <= 0x07:
            self._ym_write(port, val)
        elif port == 0x08:
            self.nmi_enabled = True
            if self.latch_pending:
                self.cpu.nmi()
        elif port == 0x18:
            self.nmi_enabled = False
        elif port == 0x0C:
            self.reply = val
            self.reply_log.append((self.t, val))
        else:
            self.stray_ports.append((self.t, port, "w"))

    def _ym_write(self, port, val):
        chip = 1 if port >= 6 else 0
        if self.t < self._busy_until:
            self.violations.append((self.t, port, "write while busy"))
        if port in (0x04, 0x06):
            self._addr[chip], self._addr_t[chip] = val, self.t
            return
        if self._addr[chip] is None or self.t - self._addr_t[chip] < ADDR_GAP_T:
            self.violations.append((self.t, port, "data write too soon after the address"))
        self.ym_log.append((self.t, chip, self._addr[chip], val))
        self.ym.write(chip, self._addr[chip], val)
        if chip == 0:
            self._timer_write(self._addr[chip], val)
        self._busy_until = self.t + BUSY_T

    # --- timer A (status bit 0; the model raises no interrupt for it) ------------------------------------------------------
    def _period(self):
        return TIMER_A_T * (1024 - (self._ta[0] << 2 | self._ta[1] & 3))

    def _timer(self):
        while self._ta_next is not None and self.t >= self._ta_next:
            self.timer_a_flag |= bool(self._ta_ctl & 0x04)
            self._ta_next += self._period()

    def _timer_write(self, reg, val):
        self._timer()
        if reg in (0x24, 0x25):
            self._ta[reg - 0x24] = val
        elif reg == 0x27:
            if not val & 0x01:
                self._ta_next = None
            elif not self._ta_ctl & 0x01:          # the counter starts on the load bit's rising edge
                self._ta_next = self.t + self._period()
            if val & 0x10:
                self.timer_a_flag = False
            self._ta_ctl = val

    # --- the 68000 side ----------------------------------------------------------------------------------------------------
    def send(self, value):
        """The 68000 writes a command: latched, and an NMI if the Z80 has enabled it."""
        self.latch, self.latch_pending = value, True
        if self.nmi_enabled:
            self.cpu.nmi()

    # --- running -----------------------------------------------------------------------------------------------------------
    def step(self):
        pc = self.cpu.pc
        if pc >= RAM_BASE:
            self.ram_steps += 1
        else:
            self.rom_steps += 1
        self.cpu.step()
        self.min_sp = min(self.min_sp, self.cpu.sp)

    def run(self, ticks):
        """Runs for `ticks` T-states. A halted CPU with nothing pending skips ahead."""
        end = self.t + ticks
        while self.t < end:
            if self.cpu.halted and not self.cpu.nmi_pending and not (self.cpu.irq_line and self.cpu.iff1):
                self.t = end
                break
            self.step()

    def run_until(self, cond, limit):
        """Runs until cond() or `limit` T-states pass; returns the T-states used, or None when the limit is reached."""
        start = self.t
        while not cond():
            if self.t - start >= limit:
                return None
            if self.cpu.halted and not self.cpu.nmi_pending:
                self.t = start + limit
                continue
            self.step()
        return self.t - start

    def reset(self):
        """A hardware reset of the Z80: PC to 0, NMI disabled, the board's latches untouched (the 68000 side owns the command latch)."""
        self.cpu.reset()
        self.nmi_enabled = False
