#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
"""Packs a Neo Geo P ROM binary (big-endian 68k order, as the assembler writes it) into a .neo cartridge file.

The .neo layout is the one Geolith's loader reads (TerraOnion's format): "NEO" 1, six u32le ROM sizes (P, S, M, V1, V2, C), year, genre,
screenshot, NGH (u32le), name (33 bytes at 44), manufacturer (17 bytes at 77), zero padding to 4096, then the ROMs. The P ROM is stored
byte-swapped by words (like the MAME ROM files). The S, M, V and C ROMs here are blank or a two-instruction Z80 stub: this cartridge shows
nothing and plays nothing, it only runs 68k test code.

Usage: make_neo.py <p.bin> <out.neo>
"""
import struct
import sys

def build(p: bytes) -> bytes:
    p = p.ljust(0x10000, b"\0")   # the header says 0x10000
    assert len(p) == 0x10000
    p_sw = bytearray(p)
    p_sw[0::2], p_sw[1::2] = p[1::2], p[0::2]
    s = bytes(0x20000)
    m = bytearray(0x20000)
    m[0:2] = b"\xf3\x76"          # di; halt
    m[0x66:0x68] = b"\xed\x45"    # NMI: retn
    v = bytes(0x20000)
    c = bytes(0x40000)
    hdr = bytearray(4096)
    hdr[0:4] = b"NEO\x01"
    struct.pack_into("<6I", hdr, 4, len(p), len(s), len(m), len(v), 0, len(c))
    struct.pack_into("<4I", hdr, 28, 2026, 0, 0, 0x0999)
    hdr[44:44 + 33] = b"reliaBIOS Neo Geo test cartridge".ljust(33, b"\0")
    hdr[77:77 + 17] = b"reliaBIOS".ljust(17, b"\0")
    return bytes(hdr) + bytes(p_sw) + s + bytes(m) + v + c

if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    open(sys.argv[2], "wb").write(build(open(sys.argv[1], "rb").read()))
