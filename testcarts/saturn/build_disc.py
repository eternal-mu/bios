#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
"""Assemble the Saturn test disc from the two linked binaries: patch the first-read program's length and word sum, pad the initial program to the
system area, write `saturn-test`, `saturn-play` and `saturn-back` (.iso and .cue) into <outdir>. `--security-blob FILE` fills the licence area (0xD00 bytes at 0x100)."""
from __future__ import annotations

import argparse
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import iso9660  # noqa: E402
import layout  # noqa: E402

DEVICE_OFFSET = 0x38          # the header's device information, "CD-n/m"


def cue(iso: str) -> str:
    return 'FILE "%s" BINARY\n  TRACK 01 MODE1/2048\n    INDEX 01 00:00:00\n' % iso


AUDIO_RATE, AUDIO_SECTOR = 44100, 2352


def tone(hertz: int, seconds: int) -> bytes:
    """A square wave as CD audio (16-bit little-endian stereo), a whole number of sectors."""
    n = AUDIO_RATE * seconds
    return b"".join(struct.pack("<hh", *(2 * (16000 if i * hertz * 2 // AUDIO_RATE % 2 == 0 else -16000,))) for i in range(n))


def audio_disc(outdir: str, name: str, tones, seconds: int, data: str = "") -> str:
    """A music disc: one audio track per tone and, with `data` (an ISO image), a data track after them. Each track is its own file: the second core
    misplaces the third track of a single one. Returns the cue's path."""
    lines = []
    for n, hertz in enumerate(tones, 1):
        with open(os.path.join(outdir, "%s-%02d.bin" % (name, n)), "wb") as f:
            f.write(tone(hertz, seconds))
        lines += ['FILE "%s-%02d.bin" BINARY' % (name, n), "  TRACK %02d AUDIO" % n, "    INDEX 01 00:00:00"]
    if data:
        with open(data, "rb") as src, open(os.path.join(outdir, name + "-data.iso"), "wb") as dst:
            dst.write(src.read())
        lines += ['FILE "%s-data.iso" BINARY' % name, "  TRACK %02d MODE1/2048" % (len(tones) + 1), "    PREGAP 00:02:00",
                  "    INDEX 01 00:00:00"]
    path = os.path.join(outdir, name + ".cue")
    with open(path, "w") as f:
        f.write("\n".join(lines) + "\n")
    return path


def patch_first_read(fr: bytes) -> bytes:
    """Fill +4 (length) and +8 (sum of big-endian words, the sum field counted as zero) of the first-read program."""
    if len(fr) % 4:
        fr += b"\0" * (-len(fr) % 4)
    body = bytearray(fr)
    struct.pack_into(">I", body, 4, len(body))
    struct.pack_into(">I", body, 8, 0)
    total = sum(struct.unpack(">%dI" % (len(body) // 4), bytes(body))) & 0xFFFFFFFF
    struct.pack_into(">I", body, 8, total)
    return bytes(body)


def system_area(ip: bytes, security: bytes = b"") -> bytes:
    if len(ip) > layout.IP_SIZE:
        raise ValueError("the initial program is %d bytes, over the %d the header declares" % (len(ip), layout.IP_SIZE))
    area = bytearray(ip.ljust(iso9660.SYSTEM_SECTORS * iso9660.SECTOR, b"\0"))
    if security:
        if len(security) != layout.SECURITY_SIZE:
            raise ValueError("the licence area is %d bytes, not %d" % (len(security), layout.SECURITY_SIZE))
        area[layout.SECURITY_OFFSET:layout.SECURITY_OFFSET + layout.SECURITY_SIZE] = security
    return bytes(area)


def data_file(disc: int) -> bytes:
    """DATA.BIN of the play disc: each word is the disc number in the top byte and the word's index."""
    return b"".join(struct.pack(">I", disc << 24 | i) for i in range(layout.DATA_SECTORS * iso9660.SECTOR // 4))


def build_image(ip: bytes, firstread: bytes, security: bytes = b"", files=()) -> bytes:
    fr = patch_first_read(firstread).ljust(layout.FIRST_READ_SIZE, b"\0")
    return iso9660.build(system_area(ip, security), [("1ST_READ.BIN", fr)] + list(files))


def play_image(ip: bytes, program: bytes, security: bytes = b"", disc: int = 1) -> bytes:
    """One disc of the two-disc play set: the header's device field says which, and DATA.BIN is that disc's."""
    ip = bytearray(ip)
    ip[DEVICE_OFFSET:DEVICE_OFFSET + 8] = b"CD-%d/2  " % disc
    return build_image(bytes(ip), program, security, [("DATA.BIN", data_file(disc))])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("outdir")
    ap.add_argument("--ip", required=True, help="the linked initial program")
    ap.add_argument("--first-read", required=True, help="the linked first-read program")
    ap.add_argument("--play", required=True, help="the linked play program, for the two-disc set's first disc")
    ap.add_argument("--security-blob", help="the licence area bytes for a console that checks it (user supplied, never committed)")
    ap.add_argument("--back", required=True, help="the linked return program: it calls the BIOS's screen and is started again from it")
    a = ap.parse_args(argv)
    rd = lambda p: open(p, "rb").read()
    sec = open(a.security_blob, "rb").read() if a.security_blob else b""
    img = build_image(rd(a.ip), rd(a.first_read), sec)
    for name, data in (("saturn-test", img), ("saturn-play", play_image(rd(a.ip), rd(a.play), sec)),
                      ("saturn-back", build_image(rd(a.ip), rd(a.back), sec))):
        with open(os.path.join(a.outdir, name + ".iso"), "wb") as f:
            f.write(data)
        with open(os.path.join(a.outdir, name + ".cue"), "w") as f:
            f.write(cue(name + ".iso"))
        print("%s.iso: %d sectors" % (name, len(data) // iso9660.SECTOR))
    return 0


if __name__ == "__main__":
    sys.exit(main())
