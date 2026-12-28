# SPDX-License-Identifier: MPL-2.0
"""16-bit samples into the chips' own sample formats. The encoders are ours; the formats are as the public hardware documents give them."""

SPU_FILTERS = ((0, 0), (60, 0), (115, -52), (98, -55), (122, -60))          # psx-spx, "SPU ADPCM Samples": /64, newest sample first
SPU_BLOCK = 28


def _block(samples, filt, shift, old, older):
    """(error, nibbles, old, older) of one block with this filter and shift, as the decoder will play it."""
    k0, k1 = SPU_FILTERS[filt]
    error, nibbles = 0, []
    step = 12 - shift
    for want in samples:
        base = (old * k0 + older * k1 + 32) // 64
        n = (want - base + ((1 << step) >> 1)) >> step
        n = -8 if n < -8 else 7 if n > 7 else n
        got = base + (n << step)
        got = -32768 if got < -32768 else 32767 if got > 32767 else got
        error += (got - want) * (got - want)
        nibbles.append(n & 15)
        old, older = got, old
    return error, nibbles, old, older


def spu_adpcm(samples):
    """PlayStation SPU ADPCM: 16-byte blocks of 28 samples, every flag byte 0 (no loop, no end)."""
    pcm = list(samples) + [0] * (-len(samples) % SPU_BLOCK)
    out, old, older = bytearray(), 0, 0
    for at in range(0, len(pcm), SPU_BLOCK):
        block = pcm[at:at + SPU_BLOCK]
        best = None
        for filt in range(len(SPU_FILTERS)):
            for shift in range(13):
                got = _block(block, filt, shift, old, older)
                if best is None or got[0] < best[0]:
                    best, header = got, shift | filt << 4
        _, nibbles, old, older = best
        out += bytes((header, 0))
        out += bytes(nibbles[i] | nibbles[i + 1] << 4 for i in range(0, SPU_BLOCK, 2))
    return bytes(out)
