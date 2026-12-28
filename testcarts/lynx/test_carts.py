# SPDX-License-Identifier: MPL-2.0
"""The committed Lynx test carts (prebuilt/) are what the sources make, checked without any signing key: a signed block decrypts with the public modulus
the BIOS itself carries. And the signer: it reads a key file only from $LYNX_KEYS, else it says the cart cannot be signed."""
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
PREBUILT = os.path.join(HERE, "prebuilt")
sys.path.insert(0, HERE)
import build_carts  # noqa: E402
import lynxcart as L  # noqa: E402


def made_up_keys(path):
    """A key file of the right shape whose numbers are obviously nobody's."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        for name, value in (("lynx_public_mod", "0x11"), ("lynx_private_exp", "0x22")):
            f.write("const unsigned char %s[%d] = {%s};\n" % (name, L.ENC, ", ".join([value] * L.ENC)))
    return path


class Signer(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        made_up_keys(os.path.join(self.tmp, ".cache", "reliabios", "lynx", "keys.h"))   # where an earlier signer kept a copy: not looked at
        env = mock.patch.dict(os.environ, {"HOME": self.tmp})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("LYNX_KEYS", None)

    def refusal(self):
        with self.assertRaises(SystemExit) as caught:
            L.load_keys()
        line = str(caught.exception.code)
        self.assertIn("cannot be signed", line)
        self.assertIn("LYNX_KEYS", line)

    def test_without_the_variable_a_cart_cannot_be_signed(self):
        self.refusal()

    def test_a_variable_that_names_no_file_is_the_same(self):
        os.environ["LYNX_KEYS"] = os.path.join(self.tmp, "nowhere")
        self.refusal()

    def test_the_file_the_variable_names_is_read(self):
        os.environ["LYNX_KEYS"] = made_up_keys(os.path.join(self.tmp, "mine.h"))
        self.assertEqual(L.load_keys(), (int("11" * L.ENC, 16), int("22" * L.ENC, 16)))

    def test_the_cart_builder_stops_before_writing_anything(self):
        out = os.path.join(self.tmp, "out")
        r = subprocess.run([sys.executable, "-I", os.path.join(HERE, "build_carts.py"), out, "unused-"], capture_output=True, text=True, env=dict(os.environ))
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("cannot be signed", r.stderr)
        self.assertFalse(os.path.exists(out))

    def test_nothing_here_can_reach_the_network(self):
        with open(os.path.join(HERE, "lynxcart.py"), encoding="utf-8") as f:
            source = f.read()
        self.assertNotRegex(source, r"urllib|socket|https?:")


def public_modulus():
    """N from the BIOS source: the .byte lines under `modn:`, least significant byte first."""
    with open(os.path.join(ROOT, "lynx", "boot.s"), encoding="utf-8") as f:
        table = f.read().split("\nmodn:\n", 1)[1]
    data = []
    for line in table.splitlines():
        if not line.strip().startswith(".byte"):
            break
        data += [int(x, 16) for x in re.findall(r"\$([0-9A-Fa-f]{2})\b", line)]
    assert len(data) == L.ENC
    return int.from_bytes(bytes(data), "little")


class Committed(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        prefix = subprocess.run([os.path.join(ROOT, "build", "toolchains.sh"), "6502"], capture_output=True, text=True, check=True).stdout.strip()
        with tempfile.TemporaryDirectory() as tmp:
            code = {name: build_carts.assemble(prefix, name, tmp) for name in [*build_carts.PROBES, build_carts.ENTRY]}
        cls.signed = {}   # the stand-in for a frame's signed blocks -> its plaintext

        def stand_in(plain, n, d):
            blocks = len(plain) // L.PLAIN
            body = (hashlib.sha256(plain).digest() * (blocks * L.ENC // 32 + 1))[:blocks * L.ENC]
            cls.signed[body] = plain
            return bytes([256 - blocks]) + body

        with mock.patch.object(L, "encrypt_frame", stand_in):
            cls.expected = build_carts.carts(code, None, None)

    def test_the_directory_holds_exactly_the_carts_and_their_list(self):
        self.assertEqual(sorted(os.listdir(PREBUILT)), sorted([name + ".bin" for name in self.expected] + ["carts.json"]))
        with open(os.path.join(PREBUILT, "carts.json")) as f:
            self.assertEqual(json.load(f), {name: note for name, (_, note) in self.expected.items()})

    def test_every_cart_is_the_sources_with_its_frames_signed(self):
        n = public_modulus()
        frames = 0
        for name, (image, _) in self.expected.items():
            with self.subTest(name):
                with open(os.path.join(PREBUILT, name + ".bin"), "rb") as f:
                    got = bytearray(f.read())
                want = bytearray(image)
                for body, plain in self.signed.items():
                    at = want.find(body)
                    while at >= 0:
                        count = bytes([256 - len(plain) // L.PLAIN])   # the cart's own count byte may be a wrong one on purpose: compared below
                        self.assertEqual(L.decrypt_frame(count + bytes(got[at:at + len(body)]), n)[0], plain)
                        got[at:at + len(body)] = want[at:at + len(body)] = bytes(len(body))
                        frames += 1
                        at = want.find(body)
                self.assertTrue(bytes(got) == bytes(want), "bytes outside the signed blocks differ")
        self.assertGreater(frames, len(self.expected) // 2)   # the stand-ins were found


if __name__ == "__main__":
    unittest.main()
