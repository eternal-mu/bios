# SPDX-License-Identifier: MPL-2.0
"""The boot jingle on the 2A03 (jingle.s), on drivesim.py with the disk load stubbed out and the vertical blank NMI given on a fixed frame grid.

The hand-off state is compared with the same image whose player returns at once: cycle, registers, RAM, PRG-RAM and the last value of every sound
register. The notes are checked from the register writes here and from the emulator's recording by tools/emuboot/jingle.py."""
import os
import subprocess
import sys
import tempfile
import unittest

import drivesim

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "branding", "jingles", "src"))
import export  # noqa: E402

GAME, FRAME = 0x6000, 29_781
CLC_RTS, LDA0_RTS, RTS = b"\x18\x60", b"\xA9\x00\x60", b"\x60"
APU = range(0x4000, 0x4014)
A_FRAME = 0x10
IMAGE, LABELS = b"", {}


def setUpModule():
    global IMAGE, LABELS
    with tempfile.TemporaryDirectory() as out:
        subprocess.run([os.path.join(HERE, "build.sh"), out], check=True, stdout=subprocess.DEVNULL, env={**os.environ, "KEEP_ELF": out, "DEFS": "-g"})
        with open(os.path.join(out, "disksys.bin"), "rb") as f:
            IMAGE = f.read()
        with open(os.path.join(out, "disksys.lbl")) as f:
            LABELS = {name.lstrip("."): int(at, 16) for _, at, name in (line.split() for line in f if line.strip())}


class Screen(drivesim.Machine):
    def __init__(self, image):
        super().__init__(image, [])
        self.apu = []           # (cycle, animation frame, register, value)
        self.drawn = []         # the cycle each frame's drawing starts on, behind the wait

    def read(self, at):
        return 0x80 if at == 0x2002 else super().read(at)

    def write(self, at, value):
        if 0x4000 <= at <= 0x4017 and at != 0x4014:
            self.apu.append((self.cycle, self.ram[A_FRAME], at, value))
        super().write(at, value)


def boot(muted=False, soft=False, eject_at=None):
    image = bytearray(IMAGE)
    stubs = {"BootLoadFiles": LDA0_RTS}
    if muted:                                                       # the frame's call goes straight to the wait again, and nothing silences anything
        stubs["JingleOff"] = RTS
        call = bytes((0x20,)) + LABELS["JingleFrame"].to_bytes(2, "little")
        assert image.count(call) == 1
        at = image.index(call)
        image[at:at + 3] = bytes((0x20,)) + LABELS["WaitVBlank"].to_bytes(2, "little")
    for name, code in stubs.items():
        at = LABELS[name] - 0xE000
        image[at:at + len(code)] = code
    m = Screen(bytes(image))
    m.write(0xDFFC, GAME & 0xFF)
    m.write(0xDFFD, GAME >> 8)
    if soft:
        m.ram[0x102], m.ram[0x103] = 0x35, 0x53
    m.apu = []
    m.pc = m.word(0xFFFC)
    ejected = None
    for _ in range(3_000_000):
        if m.pc == GAME:
            return m, ejected
        if eject_at is not None and ejected is None and m.ram[A_FRAME] == eject_at and m.apu:
            m.inserted, ejected = False, m.cycle
        if m.pc == LABELS["DrawMarks"]:
            m.drawn.append(m.cycle)
        if m.pc == LABELS["BootLoadFiles"]:
            m.load_at = m.cycle
        if m.pc == LABELS["ShowMsg"]:                             # the prompt after a disk taken out
            return m, ejected
        if m.read(m.pc) == 0xD0 and m.read((m.pc + 1) & 0xFFFF) == 0xFE and not m.p & 2:       # VINTWait's loop: the next vertical blank's NMI
            edge = (m.cycle // FRAME + 1) * FRAME
            m.cycle += -(-(edge - m.cycle) // 3) * 3 + 7                       # taken between two turns of the 3-cycle loop: its phase carries over
            m.push(m.pc >> 8)
            m.push(m.pc & 0xFF)
            m.push(m.p)
            m.pc = m.word(0xFFFA)
            continue
        m.step()
    raise AssertionError("the boot did not hand off")


def registers(m):
    last = {r: 0 for r in APU}                      # the power-on value of a register nothing wrote
    for _, _, reg, value in m.apu:
        last[reg] = value
    return {r: last[r] for r in APU}


class Jingle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.real = boot()[0]
        cls.muted = boot(muted=True)[0]

    def onsets(self, lo):
        """(animation frame, period) of every note started on the channel at registers lo and lo+1."""
        period, out = 0, []
        for _, frame, reg, value in self.real.apu:
            if reg == lo:
                period = value
            if reg == lo + 1 and value & 0xF8:
                out.append((frame, period | (value & 7) << 8))
        return out

    def test_the_notes_strike_on_the_animation_beats(self):
        tones = export.tones("2a03", export.load("converge"), 85)
        for voice, lo in (("sq1", 0x4002), ("sq2", 0x4006)):
            want = [(t.frame, t.regs["period"]) for t in tones if t.voice == voice]
            self.assertEqual(self.onsets(lo), want, voice)
        self.assertEqual([r for _, _, r, v in self.real.apu if 0x4008 <= r <= 0x400F and v], [], "no third line and no noise: no room")

    def test_every_channel_is_silenced_before_the_hand_off(self):
        self.assertTrue(self.onsets(0x4002), "nothing sounded")
        self.assertEqual(registers(self.real), {r: 0 for r in APU})
        self.assertEqual([v for _, _, r, v in self.real.apu if r == 0x4015][-2:], [0, 0x0F], "length counters cleared, channels enabled as the reset left them")

    def test_the_picture_takes_the_frames_the_exporter_fades_in(self):
        self.assertEqual(self.real.ram[A_FRAME], export.FDS_END)

    def test_the_hand_off_state_is_the_same_as_without_the_jingle(self):
        a, b = self.real, self.muted
        self.assertTrue(a.apu != b.apu, "the muted image must differ, or this compares nothing")
        self.assertEqual(a.cycle, b.cycle, "cycle")
        self.assertEqual((a.a, a.x, a.y, a.s, a.p), (b.a, b.x, b.y, b.s, b.p), "registers")
        self.assertEqual([i for i in range(0x800) if a.ram[i] != b.ram[i]], [], "RAM")
        self.assertEqual(bytes(a.prg), bytes(b.prg), "PRG-RAM")
        self.assertEqual(registers(a), registers(b), "sound registers")

    def test_every_frame_is_drawn_on_the_cycle_it_would_be_without_the_jingle(self):
        """The wait has to swallow the player whole: a hand-off that matches at the end alone could match by luck."""
        a, b = boot()[0], boot(muted=True)[0]
        self.assertEqual(len(a.drawn), export.FDS_END)
        self.assertEqual([(n, x - y) for n, (x, y) in enumerate(zip(a.drawn, b.drawn)) if x != y], [])

    def test_the_load_starts_on_the_same_cycle_as_without_the_jingle(self):
        """The player works only ahead of a vertical blank wait, so nothing after the picture's last wait moves: the disk load's phase, and with it
        what the interrupts leave on the stack, is the same."""
        self.assertEqual(self.real.load_at, self.muted.load_at)

    def test_a_soft_reset_has_no_sound(self):
        self.assertTrue(self.onsets(0x4002), "a first start sounds")
        self.assertEqual(boot(soft=True)[0].apu, boot(muted=True, soft=True)[0].apu)

    def test_taking_the_disk_out_stops_the_sound_at_once(self):
        m, ejected = boot(eject_at=8)
        self.assertIsNotNone(ejected)
        self.assertEqual(registers(m), {r: 0 for r in APU})
        silenced = next(c for c, _, r, v in m.apu if r == 0x4015 and v == 0 and c > ejected)
        self.assertLess(silenced - ejected, 2 * FRAME)


if __name__ == "__main__":
    unittest.main()
