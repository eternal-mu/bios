# SPDX-License-Identifier: MPL-2.0
"""The boot jingle on the title screen: the sound writes are the exporter's, and the hand-off is the one of the same image built without the player
(build.sh with DEFS="--defsym NOJINGLE=1"): the same frame and cycle, the same registers, RAM, VRAM and R. Skipped without cvrun and the toolchain."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "branding", "jingles", "src"))
import cvmeasure  # noqa: E402
import export  # noqa: E402
import test_handoff  # noqa: E402

TOOLS = subprocess.run([os.path.join(ROOT, "build", "toolchains.sh"), "z80"], capture_output=True).returncode == 0


def probe(header=(0xAA, 0x55)):
    """test_handoff's cart, which first keeps R at $7042: a program may seed its random numbers from it."""
    cart = bytearray(test_handoff.probe_cart())
    cart[0], cart[1] = header
    code = bytes(cart[0x100:0x110])
    cart[0x100:0x115] = bytes([0xED, 0x5F, 0x32, 0x42, 0x70]) + code
    return bytes(cart)


def run(image, rom):
    with tempfile.TemporaryDirectory() as d:
        cart, out = os.path.join(d, "p.rom"), os.path.join(d, "p.json")
        with open(cart, "wb") as f:
            f.write(rom)
        subprocess.run([cvmeasure.CVRUN, "--bios", image, "--cart", cart, "--out", out, "--until", "0x10", "--max-frames", "3000"], check=True, capture_output=True)
        with open(out) as f:
            return json.load(f)


def writes(data, port="ff"):
    """The bytes written to the sound chip, and every other port access."""
    io = [data["io"][i:i + 5] for i in range(0, len(data["io"]), 5)]
    return [int(w[3:], 16) for w in io if w[:3] == "0" + port], [w for w in io if w[:3] != "0" + port]


def expected():
    """The stream bytes in the order the player writes them: a frame's two lines, then its late A."""
    out = []
    for order, voices in enumerate((("sq1", "sq2"), ("sq3",))):
        frame = 0
        for b in export.sn_stream(voices, export.COLECO_END)[:-1]:
            if 0x40 < b < 0x80:
                frame += b - 0x40
            else:
                out.append((frame, order, len(out), b))
    return [b for *_, b in sorted(out)]


@unittest.skipUnless(cvmeasure.available() and TOOLS, "cvrun or the z80 binutils are not installed")
class Jingle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.images = {}
        for name, defs in (("with", ""), ("without", "--defsym NOJINGLE=1")):
            out = os.path.join(cls.tmp.name, name)
            subprocess.run([os.path.join(HERE, "build.sh"), out], check=True, capture_output=True, env=dict(os.environ, DEFS=defs))
            cls.images[name] = os.path.join(out, "colecovision.bin")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def both(self, rom):
        return run(self.images["with"], rom), run(self.images["without"], rom)

    def assertSameHandOff(self, a, b):
        self.assertEqual((a["reached"], a["frame"] if "frame" in a else a["frames"]), (b["reached"], b["frame"] if "frame" in b else b["frames"]))
        self.assertEqual(a["tstates"], b["tstates"])
        x, y = a["events"][-1], b["events"][-1]
        self.assertEqual(x["regs"], y["regs"])
        self.assertEqual([i for i, (p, q) in enumerate(zip(bytes.fromhex(x["ram"]), bytes.fromhex(y["ram"]))) if p != q], [])
        self.assertEqual((x["frame"], x["vram"] == y["vram"], x["vdp"]), (y["frame"], True, y["vdp"]))

    def test_the_title_screen_plays_the_stream_and_hands_off_as_without_it(self):
        a, b = self.both(probe())
        played, other = writes(a)
        quiet, others = writes(b)
        n = next(i for i in range(len(quiet) + 1) if played[i:i + 1] != quiet[i:i + 1] or i == len(quiet))
        self.assertEqual(played, quiet[:n] + expected() + quiet[n:])
        self.assertEqual(other, others)
        self.assertSameHandOff(a, b)

    def test_a_cart_that_skips_the_title_screen_gets_no_sound_and_no_delay(self):
        a, b = self.both(probe((0x55, 0xAA)))
        self.assertEqual(writes(a), writes(b))
        self.assertSameHandOff(a, b)


if __name__ == "__main__":
    unittest.main()
