# SPDX-License-Identifier: MPL-2.0
"""The chips' sample formats (encode.py), each decoded again here by the chip's own rule."""
import math
import unittest

import encode

SPU_FILTERS = ((0, 0), (60, 0), (115, -52), (98, -55), (122, -60))


def spu_decode(data):
    out, old, older = [], 0, 0
    for at in range(0, len(data), 16):
        shift, k = data[at] & 15, SPU_FILTERS[data[at] >> 4]
        for byte in data[at + 2:at + 16]:
            for nibble in (byte & 15, byte >> 4):
                s = ((nibble - 16 if nibble > 7 else nibble) << 12) >> shift
                s += (old * k[0] + older * k[1] + 32) // 64
                s = max(-32768, min(32767, s))
                out.append(s)
                old, older = s, old
    return out


class Spu(unittest.TestCase):
    def test_blocks_decode_back_to_the_samples(self):
        pcm = [int(14000 * math.sin(i / 3.1) * math.exp(-i / 900)) for i in range(28 * 40 + 5)]
        data = encode.spu_adpcm(pcm)
        self.assertEqual(len(data), 16 * 41)
        self.assertEqual({data[at + 1] for at in range(0, len(data), 16)}, {0}, "no loop flag: the voice's end flag must stay as it was")
        got = spu_decode(data)
        noise = sum((a - b) ** 2 for a, b in zip(pcm, got))
        signal = sum(a * a for a in pcm)
        self.assertGreater(10 * math.log10(signal / noise), 30, "signal to noise in dB")


if __name__ == "__main__":
    unittest.main()
