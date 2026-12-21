#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
"""romfix: finish a BIOS image. Subcommands: pad, checksum, pin-check.

  romfix.py pad IMAGE --size N [--byte 0xFF] [-o OUT]
  romfix.py checksum IMAGE --algo none|bytesum|crc32 [--write OFFSET] [--verify HEX]
  romfix.py pin-check --pins pins.toml --elf X.elf --image X.bin [--prefix m68k-linux-gnu-]
"""
import argparse
import os
import struct
import subprocess
import sys
import tomllib
import zlib


def parse_int(s):
    return int(s, 0)


def pad(data, size, byte=0xFF):
    if len(data) > size:
        raise ValueError(f"image is {len(data)} bytes, larger than {size}")
    return data + bytes([byte]) * (size - len(data))


# Checksum plugins: name -> (function(bytes) -> int, width in bytes, byte order of the stored value).
def _none(data):
    return 0


def _bytesum(data):
    return sum(data) & 0xFFFFFFFF


def _crc32(data):
    return zlib.crc32(data) & 0xFFFFFFFF


CHECKSUMS = {"none": (_none, 0, "big"), "bytesum": (_bytesum, 4, "big"), "crc32": (_crc32, 4, "little")}


def checksum(data, algo, offset=None):
    """Value over `data` with the 4 bytes at `offset` (if given) treated as zero. Returns (value, width)."""
    fn, width, _ = CHECKSUMS[algo]
    if offset is not None and width:
        data = data[:offset] + bytes(width) + data[offset + width:]
    return fn(data), width


def write_checksum(data, algo, offset):
    value, width = checksum(data, algo, offset)
    if not width:
        return data
    if offset + width > len(data):
        raise ValueError("checksum offset is outside the image")
    order = CHECKSUMS[algo][2]
    return data[:offset] + value.to_bytes(width, order) + data[offset + width:]


def lbl_symbols(path):
    """Symbols of an ld65 label file (`-Ln`): lines like `al 00FC03 .sysirq` (the 6502 images have no ELF)."""
    syms = {}
    with open(path) as f:
        for line in f:
            parts = line.split()
            if len(parts) == 3 and parts[0] == "al":
                syms.setdefault(parts[2].lstrip("."), int(parts[1], 16))
    return syms


def noi_symbols(path):
    """Labels from a NoICE-format symbol file (`DEFINE <name> 0x<hex>`), which the Macroassembler AS writes for the 8048 (no ELF exists there)."""
    syms = {}
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            parts = line.split()
            if len(parts) == 3 and parts[0] == "DEFINE":
                syms.setdefault(parts[1], int(parts[2], 16))
    return syms


def elf_symbols(elf, prefix):
    if elf.endswith(".lbl"):
        return lbl_symbols(elf)
    if elf.endswith(".noi"):
        return noi_symbols(elf)
    out = subprocess.run([f"{prefix}nm", "--defined-only", elf], check=True, capture_output=True, text=True).stdout
    syms = {}
    for line in out.splitlines():
        parts = line.split()
        if len(parts) == 3:
            syms.setdefault(parts[2], int(parts[0], 16))
    return syms


# Call-table slot forms: name -> (struct format of opcode and target, slot size, opcode, mnemonic, opcode hex digits). Selected by `[image] jump` in pins.toml.
JUMP_FORMS = {
    "m68k-jmp": (">HI", 6, 0x4EF9, "jmp abs.l", 4),
    "z80-jp": ("<BH", 3, 0xC3, "jp nn", 2),
}


def pin_check(pins_path, elf, image, prefix):
    """Returns a list of failure strings (empty = ok)."""
    with open(pins_path, "rb") as f:
        cfg = tomllib.load(f)
    img_cfg = cfg.get("image", {})
    base = img_cfg.get("base", 0)
    form = img_cfg.get("jump", "m68k-jmp")
    if form not in JUMP_FORMS:
        return [f"unknown jump form {form!r} (known: {', '.join(sorted(JUMP_FORMS))})"]
    fmt, size, want_op, mnemonic, digits = JUMP_FORMS[form]
    with open(image, "rb") as f:
        data = f.read()
    syms = elf_symbols(elf, prefix)
    bad = []
    pins = cfg.get("pin", [])
    symbols = cfg.get("symbol", [])   # fixed-address entry points and data: [[symbol]] name, address (the symbol must sit exactly there)
    if not pins and not symbols:
        return ["no pins listed (an empty pin file would pass anything)"]
    for pin in pins:
        name, slot = pin["name"], pin["slot"]
        off = slot - base
        if name not in syms:
            bad.append(f"{name}: symbol missing from the ELF")
            continue
        if off < 0 or off + size > len(data):
            bad.append(f"{name}: slot ${slot:06X} is outside the image")
            continue
        op, target = struct.unpack(fmt, data[off:off + size])
        if op != want_op:
            bad.append(f"{name}: slot ${slot:06X} holds opcode ${op:0{digits}X}, not {mnemonic}")
        elif target != syms[name]:
            bad.append(f"{name}: slot ${slot:06X} jumps to ${target:06X}, but {name} is at ${syms[name]:06X}")
    for sym in symbols:
        name, address = sym["name"], sym["address"]
        if name not in syms:
            bad.append(f"{name}: symbol missing from the ELF")
        elif syms[name] != address:
            bad.append(f"{name}: expected at ${address:06X}, but it is at ${syms[name]:06X}")
    return bad


def main(argv=None):
    ap = argparse.ArgumentParser(prog="romfix")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pad")
    p.add_argument("image")
    p.add_argument("--size", type=parse_int, required=True)
    p.add_argument("--byte", type=parse_int, default=0xFF)
    p.add_argument("-o", "--out")
    c = sub.add_parser("checksum")
    c.add_argument("image")
    c.add_argument("--algo", choices=sorted(CHECKSUMS), required=True)
    c.add_argument("--write", type=parse_int, help="store the value at this offset (image is rewritten)")
    c.add_argument("--verify", help="expected value in hex; exit 1 on mismatch")
    k = sub.add_parser("pin-check")
    k.add_argument("--pins", required=True)
    k.add_argument("--elf", required=True, help="the ELF, or an ld65 label file (.lbl) for the 6502 images")
    k.add_argument("--image", required=True)
    k.add_argument("--prefix", default=os.environ.get("BINUTILS_PREFIX", ""))
    a = ap.parse_args(argv)
    if a.cmd == "pad":
        with open(a.image, "rb") as f:
            data = f.read()
        try:
            data = pad(data, a.size, a.byte)
        except ValueError as e:
            print(f"pad: {e}", file=sys.stderr)
            return 1
        with open(a.out or a.image, "wb") as f:
            f.write(data)
        return 0
    if a.cmd == "checksum":
        with open(a.image, "rb") as f:
            data = f.read()
        if a.write is not None:
            data = write_checksum(data, a.algo, a.write)
            with open(a.image, "wb") as f:
                f.write(data)
        value, width = checksum(data, a.algo, a.write)
        print(f"{value:0{max(width, 1) * 2}x}")
        if a.verify is not None and value != int(a.verify, 16):
            print(f"checksum mismatch: expected {a.verify}", file=sys.stderr)
            return 1
        return 0
    bad = pin_check(a.pins, a.elf, a.image, a.prefix)
    for b in bad:
        print(f"pin-check: {b}", file=sys.stderr)
    if not bad:
        print("pin-check: ok")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
