# SPDX-License-Identifier: MPL-2.0
"""Neo Geo sprite zoom table 000-lo.lo, generated from its documented behaviour.

Usage: gen.py OUT   writes the 131072-byte file (one 64 KiB half, twice).
"""
import sys

ROW = 256
HALF = ROW * ROW


def rev8(v):
    return int(f"{v:08b}"[::-1], 2)


def rank():
    """P[k]: 8-bit reversal of k with bits 0 and 4 inverted. A permutation of 0..255."""
    return [rev8(k ^ 0x11) for k in range(256)]


def half():
    p = rank()
    out = bytearray()
    for s in range(256):
        lines = sorted(p[: s + 1])
        out += bytes(lines) + b"\xff" * (ROW - len(lines))
    assert len(out) == HALF
    return bytes(out)


def table():
    h = half()
    return h + h


def main(argv):
    if len(argv) != 2:
        sys.exit("usage: gen.py OUT")
    with open(argv[1], "wb") as f:
        f.write(table())


if __name__ == "__main__":
    main(sys.argv)
