# SPDX-License-Identifier: MPL-2.0
"""The boot jingle on the TIA (jingle.s), the whole boot on drivesim.py's 6502 with a 7800 bus: the BIOS ROM, RAM, a cart's footer behind the control
register and the vertical-blank flag on a fixed frame grid. The hand-off is compared with the same image whose player goes straight to the frame wait."""
import math
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path[:0] = [os.path.join(ROOT, "fds"), os.path.join(ROOT, "branding", "jingles", "src")]
import drivesim  # noqa: E402
import export    # noqa: E402

FRAME, VBLANK = 29_868, 2_600                   # 262 lines of 114 cycles; MSTAT bit 7 for the last of them
GAME, CTL_CART = 0x4000, 0x16
FRAMES_SHOWN = 0x40
TIA_AUDIO = range(0x15, 0x1B)                   # AUDC0 AUDC1 AUDF0 AUDF1 AUDV0 AUDV1
IMAGES, LABELS = {}, {}


def setUpModule():
    with tempfile.TemporaryDirectory() as out:
        subprocess.run([os.path.join(ROOT, "a7800", "build.sh"), out], check=True, stdout=subprocess.DEVNULL, env={**os.environ, "KEEP_ELF": out})
        for region in ("ntsc", "pal"):
            with open(os.path.join(out, "a7800-%s.bin" % region), "rb") as f:
                IMAGES[region] = f.read()
            with open(os.path.join(out, "a7800-%s.lbl" % region)) as f:
                LABELS[region] = {n.lstrip("."): int(a, 16) for _, a, n in (line.split() for line in f if line.strip())}


class Console(drivesim.Machine):
    def __init__(self, image, seven8):
        super().__init__(bytes(0x2000), [])
        self.image, self.ram = image, bytearray(0x4000)
        self.base = 0x10000 - len(image)
        self.cart = bytearray(8)                                # $FFF8-$FFFF of the cartridge
        self.cart[0:2] = (0xFF, 0x43) if seven8 else (0, 0)
        self.cart[4:6] = (GAME & 0xFF, GAME >> 8)
        self.control, self.tia = 0, []                          # (cycle, frames shown, register, value)
        self.drawn = []                                         # the cycle each frame goes on from its wait

    def read(self, at):
        if at == 0x28:
            return 0x80 if self.cycle % FRAME >= FRAME - VBLANK else 0
        if at >= 0xFFF8 and (self.control == CTL_CART or 0x480 <= self.pc < 0x500):     # the 2600 jump reads the cart's vector
            return self.cart[at - 0xFFF8]
        if at >= self.base:
            return self.image[at - self.base]
        return self.ram[at] if at < 0x4000 else 0

    def write(self, at, value):
        if at < 0x20:
            self.control = value
        if at in TIA_AUDIO:
            self.tia.append((self.cycle, self.ram[FRAMES_SHOWN], at, value))
        if at < 0x4000:
            self.ram[at] = value


def boot(region="ntsc", muted=False, seven8=True):
    image = bytearray(IMAGES[region])
    after = None                                                    # the instruction behind the frame's call
    if region == "ntsc":
        call = bytes((0x20,)) + LABELS[region]["JingleTick"].to_bytes(2, "little")
        after = 0x10000 - len(image) + image.index(call) + 3
    if muted and region == "ntsc":                                  # the frame's call goes straight to the wait again, as it did before the jingle
        call = bytes((0x20,)) + LABELS[region]["JingleTick"].to_bytes(2, "little")
        assert image.count(call) == 1
        at = image.index(call)
        image[at:at + 3] = bytes((0x20,)) + LABELS[region]["vwait"].to_bytes(2, "little")
    m = Console(bytes(image), seven8)
    m.pc = m.word(0xFFFC)
    for _ in range(4_000_000):
        if m.pc == GAME:
            return m
        if m.pc == after:
            m.drawn.append(m.cycle)
        m.step()
    raise AssertionError("the boot did not hand off")


def registers(m):
    last = {r: 0 for r in TIA_AUDIO}
    for _, _, reg, value in m.tia:
        last[reg] = value
    return last


class Jingle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.real, cls.muted = boot(), boot(muted=True)

    def strikes(self, channel):
        """(frame, frequency) each time the channel starts to sound a new tone."""
        audc, audf, audv = 0x15 + channel, 0x17 + channel, 0x19 + channel
        now, out, last = {audc: 0, audf: 0, audv: 0}, [], None
        frames = {}
        for _, frame, reg, value in self.real.tia:
            if reg in now:
                now[reg] = value
                frames[frame] = dict(now)
        for frame, v in sorted(frames.items()):
            tone = (v[audc], v[audf])
            if v[audv] and tone != last:
                out.append((frame, export.TIA_CLK / ((v[audf] + 1) * {4: 2, 12: 6, 6: 31}[v[audc]])))
                last = tone
        return out

    def test_both_lines_strike_in_tune_on_the_animation_beats(self):
        for channel, line in ((0, "B5 A5 F#5 E5 D5"), (1, "E3 F#3 A3 B3 D4")):
            got = self.strikes(channel)
            self.assertEqual([f for f, _ in got], [0, 5, 10, 14, 36])
            for (_, hz), pitch in zip(got, line.split()):
                self.assertLess(abs(1200 * math.log2(hz / export.hz(pitch))), 30, pitch)

    def test_the_sound_fades_out_inside_the_picture(self):
        self.assertEqual(self.real.ram[FRAMES_SHOWN], 0, "the hand-off zeroed it")
        last = max(f for _, f, r, v in self.real.tia if r in (0x19, 0x1A) and v)
        self.assertTrue(75 <= last < export.A7800_END - 1, last)
        self.assertEqual(registers(self.real), {r: 0 for r in TIA_AUDIO})

    def test_the_hand_off_state_is_the_same_as_without_the_jingle(self):
        for seven8 in (True, False):
            a, b = (self.real, self.muted) if seven8 else (boot(seven8=False), boot(muted=True, seven8=False))
            self.assertTrue(a.tia != b.tia, "the muted image must differ, or this compares nothing")
            self.assertEqual(a.cycle, b.cycle, "cycle")
            self.assertEqual((a.a, a.x, a.y, a.s, a.p), (b.a, b.x, b.y, b.s, b.p), "registers")
            self.assertEqual([hex(i) for i in range(0x4000) if a.ram[i] != b.ram[i]], [], "RAM and chip registers")
            self.assertEqual(registers(a), registers(b), "sound registers")

    def test_every_frame_goes_on_from_its_wait_on_the_cycle_it_would_without_the_jingle(self):
        """The wait has to swallow the player whole: a hand-off that matches at the end alone could match by luck."""
        self.assertEqual(len(self.real.drawn), export.A7800_END)
        self.assertEqual([(n, x - y) for n, (x, y) in enumerate(zip(self.real.drawn, self.muted.drawn)) if x != y], [])

    def test_the_pal_image_shows_no_picture_and_makes_no_sound(self):
        self.assertTrue(self.strikes(0), "the NTSC image sounds")
        self.assertEqual({v for _, _, _, v in boot("pal").tia}, {0})


if __name__ == "__main__":
    unittest.main()
