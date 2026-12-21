#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
"""Intellicart `.rom` writer and parser: the cartridge format the FreeIntv core loads.

    byte 0      $A8
    byte 1      the number of segments
    byte 2      its complement
    per segment: the high byte of its first address, the high byte of its last address (whole 256-word pages), the words (2 bytes each, big-endian), a 2-byte CRC
    then (optional, ignored by the core) the enable tables

The CRC is CRC-16/ARC (polynomial $A001 reflected, initial value 0) over the segment's data bytes. The core ignores it; the algorithm is the one the format's public description
names, not checked against a second tool, and `parse(check_crc=False)` reads files whatever their CRC says. Words are 16 bits in the format; a test cart keeps every word to the 10 bits
a ROM decle holds (`pack(ten_bit=True)`).

    intvrom.py pack OUT.rom START:IMAGE [START:IMAGE ...]    IMAGE is a raw big-endian word image (p2bin output); START a word address (page aligned)
    intvrom.py info FILE.rom                                  the segment table
"""
from __future__ import annotations

import argparse
import struct
import sys
from typing import List, Sequence

MAGIC = 0xA8
PAGE = 256


class RomError(ValueError):
    pass


class Segment:
    """Words from `start` (a word address, page aligned), a whole number of 256-word pages."""

    def __init__(self, start: int, words: Sequence[int]) -> None:
        if start % PAGE or not 0 <= start <= 0xFF00:
            raise RomError("segment start $%04X is not a page boundary" % start)
        if not words or len(words) % PAGE:
            raise RomError("segment at $%04X is not a whole number of 256-word pages (%d words)" % (start, len(words)))
        if start + len(words) > 0x10000:
            raise RomError("segment at $%04X runs past $FFFF" % start)
        if any(w < 0 or w > 0xFFFF for w in words):
            raise RomError("segment at $%04X has a word over 16 bits" % start)
        self.start = start
        self.words = list(words)

    @property
    def end(self) -> int:
        return self.start + len(self.words) - 1


def crc16(data: bytes) -> int:
    crc = 0
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


def pack(segments: Sequence[Segment], ten_bit: bool = False) -> bytes:
    if not segments or len(segments) > 255:
        raise RomError("a cartridge file holds 1 to 255 segments")
    out = bytearray([MAGIC, len(segments), 0xFF - len(segments)])
    last_end = -1
    for s in segments:
        if s.start <= last_end:
            raise RomError("segments overlap or are out of order at $%04X" % s.start)
        last_end = s.end
        if ten_bit and any(w > 0x3FF for w in s.words):
            bad = next(i for i, w in enumerate(s.words) if w > 0x3FF)
            raise RomError("segment at $%04X: word at $%04X is over $03FF" % (s.start, s.start + bad))
        body = struct.pack(">%dH" % len(s.words), *s.words)
        out += bytes([s.start >> 8, s.end >> 8]) + body + struct.pack(">H", crc16(body))
    return bytes(out)


def parse(data: bytes, check_crc: bool = True) -> List[Segment]:
    if len(data) < 3 or data[0] != MAGIC or data[1] + data[2] != 0xFF or data[1] == 0:
        raise RomError("not an Intellicart .rom (bad magic, count or complement)")
    pos, out = 3, []
    for _ in range(data[1]):
        if pos + 2 > len(data):
            raise RomError("truncated segment table")
        lo, hi = data[pos], data[pos + 1]
        if hi < lo:
            raise RomError("segment ends before it starts")
        n = (hi - lo + 1) * PAGE
        body = data[pos + 2:pos + 2 + 2 * n]
        crc = data[pos + 2 + 2 * n:pos + 4 + 2 * n]
        if len(body) < 2 * n or len(crc) < 2:
            raise RomError("truncated segment at $%02X00" % lo)
        if check_crc and struct.unpack(">H", crc)[0] != crc16(body):
            raise RomError("bad CRC in the segment at $%02X00" % lo)
        out.append(Segment(lo << 8, struct.unpack(">%dH" % n, body)))
        pos += 4 + 2 * n
    return out


def segments_from_image(start: int, image: bytes, pad: bool = True) -> List[Segment]:
    """One segment from a raw big-endian word image (p2bin's output), padded with zero words to whole pages."""
    if len(image) % 2:
        raise RomError("a word image has an even number of bytes")
    words = list(struct.unpack(">%dH" % (len(image) // 2), image))
    if pad and len(words) % PAGE:
        words += [0] * (PAGE - len(words) % PAGE)
    return [Segment(start, words)]


def _locate(segments: Sequence[Segment], addr: int, n: int) -> Segment:
    for s in segments:
        if s.start <= addr and addr + n - 1 <= s.end:
            return s
    raise RomError("$%04X..$%04X is not inside one segment" % (addr, addr + n - 1))


def words_at(segments: Sequence[Segment], addr: int, n: int = 1) -> List[int]:
    s = _locate(segments, addr, n)
    return s.words[addr - s.start:addr - s.start + n]


def patch(segments: Sequence[Segment], addr: int, values: Sequence[int]) -> None:
    s = _locate(segments, addr, len(values))
    if any(v < 0 or v > 0xFFFF for v in values):
        raise RomError("a patch word is over 16 bits")
    s.words[addr - s.start:addr - s.start + len(values)] = list(values)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="intvrom", description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    pk = sub.add_parser("pack")
    pk.add_argument("out")
    pk.add_argument("parts", nargs="+", metavar="START:IMAGE")
    pk.add_argument("--ten-bit", action="store_true", help="refuse a word over $03FF (a test cart's ROM decles)")
    inf = sub.add_parser("info")
    inf.add_argument("file")
    a = p.parse_args(argv)
    try:
        if a.cmd == "pack":
            segs: List[Segment] = []
            for part in a.parts:
                start, _, path = part.partition(":")
                with open(path, "rb") as f:
                    segs += segments_from_image(int(start, 0), f.read())
            with open(a.out, "wb") as f:
                f.write(pack(segs, a.ten_bit))
        else:
            with open(a.file, "rb") as f:
                for s in parse(f.read()):
                    print("$%04X-$%04X  %d words" % (s.start, s.end, len(s.words)))
    except (RomError, OSError, ValueError) as e:
        print("intvrom: %s" % e, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
