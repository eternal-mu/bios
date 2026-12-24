# SPDX-License-Identifier: MPL-2.0
"""A minimal ISO 9660 writer (level 1, one directory, a few files) and a parser, enough for the Saturn test disc.

The 16 sectors before the volume descriptors are the system area the Saturn boots from; the caller supplies them. Files are laid out one
after another from sector 21, each starting on a sector boundary. Everything is deterministic: fixed dates, no host data.
"""
from __future__ import annotations

import struct
from typing import Dict, List, Tuple

SECTOR = 2048
SYSTEM_SECTORS = 16
EPOCH = (2026, 12, 20, 0, 0, 0)   # fixed so the image is reproducible


def _both16(v: int) -> bytes:
    return struct.pack("<H", v) + struct.pack(">H", v)


def _both32(v: int) -> bytes:
    return struct.pack("<I", v) + struct.pack(">I", v)


def _dir_time() -> bytes:
    y, mo, d, h, mi, s = EPOCH
    return bytes((y - 1900, mo, d, h, mi, s, 0))


def _dir_record(name: bytes, extent: int, size: int, is_dir: bool) -> bytes:
    n = len(name)
    length = 33 + n + (1 if n % 2 == 0 else 0)
    rec = bytes([length, 0]) + _both32(extent) + _both32(size) + _dir_time() + bytes([2 if is_dir else 0, 0, 0]) + _both16(1) + bytes([n]) + name
    return rec + b"\0" * (length - len(rec))


def _dec(d: Tuple[int, ...]) -> bytes:
    y, mo, dd, h, mi, s = d
    return ("%04d%02d%02d%02d%02d%02d00" % (y, mo, dd, h, mi, s)).encode() + b"\0"


def build(system_area: bytes, files: List[Tuple[str, bytes]], volume: str = "RELIABIOS_TEST") -> bytes:
    if len(system_area) != SYSTEM_SECTORS * SECTOR:
        raise ValueError("the system area is %d bytes, not %d" % (len(system_area), SYSTEM_SECTORS * SECTOR))
    root_sector, first_file = 20, 21
    extents: List[Tuple[str, int, int]] = []
    nxt = first_file
    for name, data in files:
        extents.append((name, nxt, len(data)))
        nxt += (len(data) + SECTOR - 1) // SECTOR
    total = nxt
    root = _dir_record(b"\0", root_sector, SECTOR, True) + _dir_record(b"\1", root_sector, SECTOR, True)
    for name, ext, size in extents:
        root += _dir_record((name + ";1").encode(), ext, size, False)
    if len(root) > SECTOR:
        raise ValueError("too many files for the one-sector root directory")
    path_l = bytes([1, 0]) + struct.pack("<I", root_sector) + struct.pack("<H", 1) + b"\0\0"
    path_m = bytes([1, 0]) + struct.pack(">I", root_sector) + struct.pack(">H", 1) + b"\0\0"
    vol = volume.encode().ljust(32, b" ")
    pvd = (b"\1CD001\1\0" + b" " * 32 + vol + b"\0" * 8 + _both32(total) + b"\0" * 32 + _both16(1) + _both16(1) + _both16(SECTOR)
           + _both32(len(path_l)) + struct.pack("<I", 18) + struct.pack("<I", 0) + struct.pack(">I", 19) + struct.pack(">I", 0)
           + _dir_record(b"\0", root_sector, SECTOR, True)[:34] + b" " * 128 * 4 + b" " * 37 * 3
           + _dec(EPOCH) + _dec(EPOCH) + b"0000000000000000\0" + _dec(EPOCH) + b"\1" + b"\0" + b"\0" * 512 + b"\0" * 653)
    pvd = pvd.ljust(SECTOR, b"\0")
    term = (b"\xffCD001\1").ljust(SECTOR, b"\0")
    out = bytearray(system_area)
    out += pvd + term + path_l.ljust(SECTOR, b"\0") + path_m.ljust(SECTOR, b"\0") + root.ljust(SECTOR, b"\0")
    for _, data in files:
        out += data + b"\0" * (-len(data) % SECTOR)
    return bytes(out)


def read(image: bytes) -> Dict[str, bytes]:
    """Every file of the root directory by name (version suffix dropped); raises ValueError on a malformed image."""
    pvd = image[16 * SECTOR:17 * SECTOR]
    if pvd[1:6] != b"CD001" or pvd[0] != 1:
        raise ValueError("no primary volume descriptor")
    root_ext = struct.unpack("<I", pvd[156 + 2:156 + 6])[0]
    root = image[root_ext * SECTOR:(root_ext + 1) * SECTOR]
    files: Dict[str, bytes] = {}
    i = 0
    while i < len(root) and root[i]:
        length = root[i]
        ext, size = struct.unpack("<I", root[i + 2:i + 6])[0], struct.unpack("<I", root[i + 10:i + 14])[0]
        n = root[i + 32]
        name = root[i + 33:i + 33 + n]
        if name not in (b"\0", b"\1"):
            files[name.decode().split(";")[0]] = image[ext * SECTOR:ext * SECTOR + size]
        i += length
    return files
