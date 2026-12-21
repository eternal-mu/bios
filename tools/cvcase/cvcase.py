#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
"""cvcase: patch the case block of the ColecoVision call-test cartridge (testcarts/coleco/calltest.S), so one ROM runs one BIOS call.

  cvcase.py ROM --call NAME|0xADDR [--reg af=0x1234 ...] [--ctx 0|1] [--nmi VDP_REG1_VALUE] [--preset 0x7040=35,00] [-o OUT]
  cvcase.py ROM --all testcarts/coleco/cases.toml --outdir DIR      one patched ROM per [[case]] in the file

Names come from coleco/pins.toml (the jump-table slots). Case block layout: see the header comment of calltest.S.
"""
import argparse
import os
import struct
import sys
import tomllib

HERE = os.path.dirname(os.path.abspath(__file__))
PINS = os.path.join(HERE, "..", "..", "coleco", "pins.toml")
ROM_BASE = 0x8000
CASE = 0x9F00
ROM_SIZE = 0x2000
REGS = ("af", "bc", "de", "hl", "ix", "iy", "af2", "bc2", "de2", "hl2")   # order in the block, 2 bytes each
MAX_PRESETS = 8
MAX_PRESET_BYTES = 13


def slots(pins_path=PINS):
    """name -> slot address, from the jump-table pins (the first slot of a name if it repeats)."""
    with open(pins_path, "rb") as f:
        cfg = tomllib.load(f)
    out = {}
    for p in cfg.get("pin", []):
        out.setdefault(p["name"], p["slot"])
    return out


def resolve_call(call, table):
    if isinstance(call, int):
        return call
    if call in table:
        return table[call]
    try:
        return int(call, 0)
    except (TypeError, ValueError):
        raise ValueError(f"unknown call {call!r}: not a jump-table name or an address")


def case_block(address, regs=None, ctx=0, nmi=None, presets=()):
    """The 160 bytes at CASE. regs: dict of register name (REGS) -> int. presets: list of (address, bytes)."""
    if not 0 <= address <= 0xFFFF:
        raise ValueError("call address outside 16 bits")
    if ctx not in (0, 1):
        raise ValueError("ctx must be 0 (main) or 1 (NMI handler)")
    if len(presets) > MAX_PRESETS:
        raise ValueError(f"at most {MAX_PRESETS} presets")
    regs = regs or {}
    for k in regs:
        if k not in REGS:
            raise ValueError(f"unknown register {k!r} (known: {', '.join(REGS)})")
    flags = 0 if nmi is None else 1
    head = struct.pack("<HBBB", address, ctx, flags, (nmi or 0) & 0xFF)
    body = b"".join(struct.pack("<H", regs.get(r, 0) & 0xFFFF) for r in REGS)
    out = head + body + bytes([len(presets)]) + bytes(6)
    assert len(out) == 32
    for addr, data in presets:
        data = bytes(data)
        if len(data) > MAX_PRESET_BYTES:
            raise ValueError(f"a preset holds at most {MAX_PRESET_BYTES} bytes (got {len(data)}); use several")
        if not 0x7000 <= addr <= 0x73FF or addr + len(data) > 0x7400:
            raise ValueError(f"preset address ${addr:04X} is outside the console RAM ($7000-$73FF)")
        out += struct.pack("<HB", addr, len(data)) + data + bytes(MAX_PRESET_BYTES - len(data))
    return out + bytes(32 + MAX_PRESETS * 16 - len(out))


def patch(rom, block):
    if len(rom) != ROM_SIZE:
        raise ValueError(f"cartridge image is {len(rom)} bytes, expected {ROM_SIZE}")
    off = CASE - ROM_BASE
    return rom[:off] + block + rom[off + len(block):]


def enable_nmi(rom, vdp_reg1):
    """The ROM with its case block's flags set to write VDP register 1 first (vdp_reg1, with the NMI bit) so the cart's frame counter runs; the rest of the case stays."""
    if len(rom) != ROM_SIZE:
        raise ValueError(f"cartridge image is {len(rom)} bytes, expected {ROM_SIZE}")
    off = CASE - ROM_BASE
    out = bytearray(rom)
    out[off + 3] |= 1
    out[off + 4] = vdp_reg1 & 0xFF
    return bytes(out)


def parse_preset(text):
    addr, _, hexbytes = text.partition("=")
    data = bytes.fromhex(hexbytes.replace(",", "").replace(" ", ""))
    return int(addr, 0), data


def case_from_toml(entry, table):
    regs = {k: v for k, v in entry.get("regs", {}).items()}
    presets = [(p["addr"], bytes(p["bytes"])) for p in entry.get("presets", [])]
    return case_block(resolve_call(entry["call"], table), regs, entry.get("ctx", 0), entry.get("nmi"), presets)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="cvcase")
    ap.add_argument("rom")
    ap.add_argument("--call")
    ap.add_argument("--reg", action="append", default=[], help="name=value, e.g. hl=0x7040")
    ap.add_argument("--ctx", type=int, default=0)
    ap.add_argument("--nmi", type=lambda s: int(s, 0), help="write this value to VDP register 1 before the call (enables the NMI)")
    ap.add_argument("--preset", action="append", default=[], help="addr=hexbytes, e.g. 0x7040=35")
    ap.add_argument("--all", help="a cases TOML: write one ROM per case into --outdir")
    ap.add_argument("--outdir")
    ap.add_argument("-o", "--out")
    ap.add_argument("--pins", default=PINS)
    a = ap.parse_args(argv)
    with open(a.rom, "rb") as f:
        rom = f.read()
    table = slots(a.pins)
    try:
        if a.all:
            if not a.outdir:
                ap.error("--all needs --outdir")
            with open(a.all, "rb") as f:
                cases = tomllib.load(f).get("case", [])
            if not cases:
                print("cvcase: no [[case]] in the file", file=sys.stderr)
                return 1
            os.makedirs(a.outdir, exist_ok=True)
            for i, c in enumerate(cases):
                name = c.get("id") or f"{i:02d}-{c['call']}"
                with open(os.path.join(a.outdir, f"{name}.rom"), "wb") as f:
                    f.write(patch(rom, case_from_toml(c, table)))
            print(f"cvcase: wrote {len(cases)} ROMs to {a.outdir}")
            return 0
        if not a.call:
            ap.error("--call or --all is required")
        regs = {k: int(v, 0) for k, v in (r.split("=", 1) for r in a.reg)}
        block = case_block(resolve_call(a.call, table), regs, a.ctx, a.nmi, [parse_preset(p) for p in a.preset])
        out = patch(rom, block)
    except (ValueError, KeyError) as e:
        print(f"cvcase: {e}", file=sys.stderr)
        return 1
    with open(a.out or a.rom, "wb") as f:
        f.write(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
