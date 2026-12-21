#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
"""o2case: patch the case block of the Odyssey2 call-test cartridge (testcarts/odyssey2/calltest.a48), so one ROM runs one BIOS call.

  o2case.py ROM --call NAME|0xADDR [--jmp] [--a 0x12] [--reg r0=0x34 ...] [--ctx ei,tcnti,timer,c,f0,f1] [--timer 0x80]
                [--iram 0x20=01,02] [--xram 0x20=55] [-o OUT]
  o2case.py ROM --all testcarts/odyssey2/cases.toml --outdir DIR      one patched ROM per [[case]] in the file

Names come from odyssey2/pins.toml ([[symbol]] entries). `--jmp` patches a `jmp` instead of a `call` (for routines that do not return:
selectgame, the bank routines). The block layout and the stage cells are described in the header of calltest.a48.
"""
import argparse
import os
import sys
import tomllib

HERE = os.path.dirname(os.path.abspath(__file__))
PINS = os.path.join(HERE, "..", "..", "odyssey2", "pins.toml")
ROM_BASE = 0x400
ROM_SIZE = 0x400
DATA = 0x7C0
SLOT = 0x7F0
CTX_BITS = {"ei": 0, "tcnti": 1, "timer": 2, "c": 4, "f0": 5, "f1": 6}
REGS = tuple("r%d" % i for i in range(8))
MAX_PRESETS = 4
IRAM_RANGE = (0x20, 0x3F)
XRAM_RANGES = ((0x00, 0x0F), (0x14, 0x7C))   # $10-$13 are the cartridge's stage cells, above $7C the BIOS's register-copy table; $01/$02 are the BIOS's clock


def symbols(pins_path=PINS):
    """name -> address, from the [[symbol]] pins."""
    with open(pins_path, "rb") as f:
        cfg = tomllib.load(f)
    return {s["name"]: s["address"] for s in cfg.get("symbol", [])}


def resolve_call(call, table):
    if isinstance(call, int):
        return call
    if call in table:
        return table[call]
    try:
        return int(call, 0)
    except (TypeError, ValueError):
        raise ValueError("unknown call %r: not a pinned name or an address" % (call,))


def branch(address, jump=False):
    """The two bytes of CALL (14h) or JMP (04h) to a BIOS address (0..7FFh): opcode | A10..A8 << 5, then A7..A0."""
    if not 0 <= address <= 0x7FF:
        raise ValueError("branch target outside 11 bits")
    return bytes([(0x04 if jump else 0x14) | ((address >> 8) & 7) << 5, address & 0xFF])


def ctx_byte(flags):
    v = 0
    for f in flags:
        if f not in CTX_BITS:
            raise ValueError("unknown ctx flag %r (known: %s)" % (f, ", ".join(CTX_BITS)))
        v |= 1 << CTX_BITS[f]
    return v


def _pairs(presets, ranges, what):
    out = []
    for addr, data in presets:
        for i, b in enumerate(bytes(data)):
            if not any(lo <= addr + i <= hi for lo, hi in ranges):
                raise ValueError("%s preset address $%02X is outside %s" % (what, addr + i, ", ".join("$%02X-$%02X" % r for r in ranges)))
            out.append((addr + i, b))
    if len(out) > MAX_PRESETS:
        raise ValueError("at most %d %s preset bytes (got %d)" % (MAX_PRESETS, what, len(out)))
    return out


def case_block(a=0, regs=None, ctx=(), timer=0, iram=(), xram=()):
    """The 29 bytes at DATA. regs: dict r0..r7 -> int (register bank 1). iram/xram: lists of (address, bytes)."""
    regs = regs or {}
    for k in regs:
        if k not in REGS:
            raise ValueError("unknown register %r (known: %s)" % (k, ", ".join(REGS)))
    ip = _pairs(iram, (IRAM_RANGE,), "internal RAM")
    xp = _pairs(xram, XRAM_RANGES, "external RAM")
    out = bytearray([ctx_byte(ctx), a & 0xFF])
    out += bytes(regs.get(r, 0) & 0xFF for r in REGS)
    out.append(timer & 0xFF)
    out.append(len(ip))
    for p in range(MAX_PRESETS):
        out += bytes(ip[p]) if p < len(ip) else b"\0\0"
    out.append(len(xp))
    for p in range(MAX_PRESETS):
        out += bytes(xp[p]) if p < len(xp) else b"\0\0"
    assert len(out) == 29
    return bytes(out)


def patch(rom, block, address, jump=False):
    if len(rom) != ROM_SIZE:
        raise ValueError("cartridge image is %d bytes, expected %d" % (len(rom), ROM_SIZE))
    rom = bytearray(rom)
    d = DATA - ROM_BASE
    rom[d:d + len(block)] = block
    s = SLOT - ROM_BASE
    rom[s:s + 2] = branch(address, jump)
    return bytes(rom)


def _kv(text, sep="="):
    k, _, v = text.partition(sep)
    return k.strip(), v.strip()


def _bytes_arg(v):
    return bytes(int(x, 0) for x in v.split(",") if x.strip())


def build_case(case, table):
    """A [[case]] table (cases.toml) or the CLI's dict -> (address, jump, block)."""
    address = resolve_call(case["call"], table)
    regs = {k: int(v) if not isinstance(v, str) else int(v, 0) for k, v in case.get("regs", {}).items()}
    iram = [(int(k, 0), _bytes_arg(v) if isinstance(v, str) else bytes([v])) for k, v in case.get("iram", {}).items()]
    xram = [(int(k, 0), _bytes_arg(v) if isinstance(v, str) else bytes([v])) for k, v in case.get("xram", {}).items()]
    block = case_block(a=case.get("a", 0), regs=regs, ctx=case.get("ctx", ()), timer=case.get("timer", 0), iram=iram, xram=xram)
    return address, bool(case.get("jmp", False)), block


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("rom")
    ap.add_argument("--call")
    ap.add_argument("--jmp", action="store_true")
    ap.add_argument("--a", type=lambda s: int(s, 0), default=0)
    ap.add_argument("--reg", action="append", default=[])
    ap.add_argument("--ctx", default="")
    ap.add_argument("--timer", type=lambda s: int(s, 0), default=0)
    ap.add_argument("--iram", action="append", default=[])
    ap.add_argument("--xram", action="append", default=[])
    ap.add_argument("--all")
    ap.add_argument("--outdir")
    ap.add_argument("-o", "--out")
    ap.add_argument("--pins", default=PINS)
    args = ap.parse_args(argv)
    table = symbols(args.pins)
    with open(args.rom, "rb") as f:
        rom = f.read()
    if args.all:
        if not args.outdir:
            ap.error("--all needs --outdir")
        with open(args.all, "rb") as f:
            cases = tomllib.load(f).get("case", [])
        os.makedirs(args.outdir, exist_ok=True)
        for i, c in enumerate(cases):
            addr, jump, block = build_case(c, table)
            name = "%02d-%s.bin" % (i, str(c["call"]).replace("0x", "x"))
            with open(os.path.join(args.outdir, name), "wb") as f:
                f.write(patch(rom, block, addr, jump))
        print("%d cases in %s" % (len(cases), args.outdir))
        return 0
    if not args.call:
        ap.error("give --call or --all")
    case = {"call": args.call, "jmp": args.jmp, "a": args.a, "timer": args.timer,
            "ctx": [x for x in args.ctx.split(",") if x],
            "regs": dict(_kv(r) for r in args.reg),
            "iram": dict(_kv(r) for r in args.iram), "xram": dict(_kv(r) for r in args.xram)}
    addr, jump, block = build_case(case, table)
    out = patch(rom, block, addr, jump)
    if not args.out:
        ap.error("give -o OUT")
    with open(args.out, "wb") as f:
        f.write(out)
    print("%s: %s $%03X" % (args.out, "jmp" if jump else "call", addr))
    return 0


if __name__ == "__main__":
    sys.exit(main())
