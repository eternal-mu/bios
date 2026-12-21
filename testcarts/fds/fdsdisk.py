# SPDX-License-Identifier: MPL-2.0
"""Builds FDS disk images (`.fds`) for the BIOS test disks: the disk info block, the file amount block and one header and data block per file,
exactly as the FDS disk format page lays them out, without CRCs or gaps (the `.fds` container leaves them out).

Stdlib only. A side is always 65,500 bytes (zero padded); an image is the optional 16-byte header plus its sides.
Test-disk knobs: `count` (the file-amount block may claim more files than exist, which makes the BIOS keep reading after the last file: the
documented way to stall the initial load until a boot file's NMI arrives), `side` / `disk_number` / `string` (error-path disks), `boot_code`.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Sequence

SIDE_BYTES = 65500
HEADER = b"FDS\x1a"
DISK_STRING = b"*NINTENDO-HVC*"   # a field of the disk format that disk programs and images carry
INFO_LEN = 0x38                   # block 1 without its CRC
PRG, CHR, NAM = 0, 1, 2           # file types (the BIOS treats every type above 1 as a PPU load: 3 is allowed for the tests)


class DiskError(ValueError):
    pass


@dataclass(frozen=True)
class File:
    id: int
    name: str
    addr: int
    data: bytes
    type: int = PRG
    number: Optional[int] = None      # default: its position on the side
    fault: str = ""                   # error-path disks: "nodata" leaves the data block out, "swap" puts the data block before the header block


def info_block(boot_code: int, *, game: bytes = b"RLB", licensee: int = 0x00, game_type: int = 0x20, version: int = 0,
               side: int = 0, disk_number: int = 0, disk_type: int = 0, string: bytes = DISK_STRING) -> bytes:
    if len(game) != 3 or len(string) != 14:
        raise DiskError("game name is 3 bytes, the disk string is 14")
    for n, v in (("boot_code", boot_code), ("licensee", licensee), ("game_type", game_type), ("version", version),
                 ("side", side), ("disk_number", disk_number), ("disk_type", disk_type)):
        if not 0 <= v <= 0xFF:
            raise DiskError("%s out of range: %r" % (n, v))
    b = bytearray(INFO_LEN)
    b[0x00] = 0x01
    b[0x01:0x0F] = string
    b[0x0F] = licensee
    b[0x10:0x13] = game
    b[0x13] = game_type
    b[0x14] = version
    b[0x15] = side
    b[0x16] = disk_number
    b[0x17] = disk_type
    b[0x19] = boot_code
    b[0x1A:0x1F] = b"\xff" * 5
    b[0x25:0x27] = b"\x00\x02"
    b[0x30] = 0x80
    b[0x33] = 0x07
    b[0x35] = side
    return bytes(b)


def file_amount_block(count: int) -> bytes:
    if not 0 <= count <= 0xFF:
        raise DiskError("file count out of range: %r" % count)
    return bytes([0x02, count])


def file_blocks(f: File, number: int) -> bytes:
    if not 0 <= f.id <= 0xFE:
        raise DiskError("file id %r (0xFF ends a file list)" % f.id)
    if len(f.name.encode("ascii")) > 8:
        raise DiskError("file name over 8 bytes: %r" % f.name)
    if not 0 <= f.addr <= 0xFFFF or len(f.data) > 0xFFFF or f.type not in (PRG, CHR, NAM, 3):
        raise DiskError("bad address, size or type for %r" % f.name)
    name = f.name.encode("ascii").ljust(8, b" ")
    head = bytes([0x03, number, f.id]) + name + f.addr.to_bytes(2, "little") + len(f.data).to_bytes(2, "little") + bytes([f.type])
    data = bytes([0x04]) + f.data
    if f.fault == "nodata":
        return head
    if f.fault == "swap":
        return data + head
    if f.fault:
        raise DiskError("unknown file fault %r" % f.fault)
    return head + data


def side(files: Sequence[File], boot_code: int, *, count: Optional[int] = None, trunc_at: Optional[int] = None, **info) -> bytes:
    """One disk side. `count` overrides the file-amount block (default: the number of files); `trunc_at` zeroes everything from that offset on
    (a side that ends in the middle of a file)."""
    out = bytearray(info_block(boot_code, **info))
    out += file_amount_block(len(files) if count is None else count)
    for i, f in enumerate(files):
        out += file_blocks(f, i if f.number is None else f.number)
    if len(out) > SIDE_BYTES:
        raise DiskError("side is %d bytes, over %d" % (len(out), SIDE_BYTES))
    out = bytes(out) + bytes(SIDE_BYTES - len(out))
    if trunc_at is not None:
        if not 0 <= trunc_at <= SIDE_BYTES:
            raise DiskError("trunc_at out of range: %r" % trunc_at)
        out = out[:trunc_at] + bytes(SIDE_BYTES - trunc_at)
    return out


def image(sides: Sequence[bytes], header: bool = True) -> bytes:
    if not sides or any(len(s) != SIDE_BYTES for s in sides):
        raise DiskError("an image is one or more sides of %d bytes" % SIDE_BYTES)
    head = HEADER + bytes([len(sides)]) + bytes(11) if header else b""
    return head + b"".join(sides)


def parse_side(data: bytes) -> List[dict]:
    """The files of a side as the BIOS's file-amount block describes them (used by the tests and by anyone checking a built disk)."""
    if len(data) < INFO_LEN + 2 or data[0] != 0x01 or data[1:15] != DISK_STRING or data[INFO_LEN] != 0x02:
        raise DiskError("not a disk side")
    pos = INFO_LEN + 2
    files = []
    for _ in range(data[INFO_LEN + 1]):
        if data[pos] != 0x03:
            raise DiskError("file header block expected at %d" % pos)
        size = int.from_bytes(data[pos + 0x0D:pos + 0x0F], "little")
        if data[pos + 0x10] != 0x04:
            raise DiskError("file data block expected at %d" % (pos + 0x10))
        files.append({"number": data[pos + 1], "id": data[pos + 2], "name": data[pos + 3:pos + 11].decode("ascii").rstrip(),
                      "addr": int.from_bytes(data[pos + 0x0B:pos + 0x0D], "little"), "size": size, "type": data[pos + 0x0F],
                      "data": data[pos + 0x11:pos + 0x11 + size]})
        pos += 0x11 + size
    return files


def sides_of(data: bytes) -> List[bytes]:
    """The sides of an image, with or without the 16-byte header."""
    body = data[16:] if data[:4] == HEADER else data
    if not body or len(body) % SIDE_BYTES:
        raise DiskError("image is %d bytes: not a whole number of %d-byte sides" % (len(body), SIDE_BYTES))
    return [body[i:i + SIDE_BYTES] for i in range(0, len(body), SIDE_BYTES)]


def file_offset(side_data: bytes, name: str) -> int:
    """Offset of the first data byte of the file called `name` on a side (found by walking the blocks, as parse_side does)."""
    pos = INFO_LEN + 2
    for _ in range(side_data[INFO_LEN + 1]):
        size = int.from_bytes(side_data[pos + 0x0D:pos + 0x0F], "little")
        if side_data[pos + 3:pos + 11].decode("ascii").rstrip() == name:
            return pos + 0x11
        pos += 0x11 + size
    raise DiskError("no file called %r" % name)


def patch_file(data: bytes, name: str, payload: bytes, side_index: int = 0) -> bytes:
    """A copy of an image with the data of file `name` (side `side_index`) replaced by `payload`, which must have the file's size: how the boot check
    sets the seed, the case count and the call mask of a fuzz disk (testcarts/fds/README.md, PARAMS)."""
    head = 16 if data[:4] == HEADER else 0
    sd = sides_of(data)[side_index]
    off = file_offset(sd, name)
    size = int.from_bytes(sd[off - 0x11 + 0x0D:off - 0x11 + 0x0F], "little")
    if len(payload) != size:
        raise DiskError("file %r is %d bytes, not %d" % (name, size, len(payload)))
    at = head + side_index * SIDE_BYTES + off
    return data[:at] + payload + data[at + size:]
