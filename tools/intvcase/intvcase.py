#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
"""intvcase: patch one case into the Intellivision calltest cartridge (`testcarts/intv/calltest.s`.

A case names an Executive address, how to reach it (a `jsr r5` call or a `j` jump), R0-R4 (R5 is the link register: a call overwrites it, a jump case gets the cart's return label),
the S Z O C flags, the interrupt state, RAM presets in the cart's own scratch RAM, the inline data a routine such as `print_inline` reads after the call, and the frames the
host runs afterwards. Everything is written into the cartridge's case block and its call stub; no instruction is encoded except the one three-word `jsr`/`j`. The cart's addresses
come from `testcarts/intv/layout.inc`, the one file the cart's source and this tool both read.

    intvcase.py CART.rom --call clear_mem --reg r0=4 --reg r4=0x0C00 [--flags 5] [--ei|--no-ei] [--preset 0x0C00=1,2,3] [--inline 7,8,0] -o OUT.rom
    intvcase.py CART.rom --all testcarts/intv/cases.toml --outdir DIR       one patched cart per case, named after the case
"""
from __future__ import annotations

import argparse
import os
import re
import sys
import tomllib
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

if __package__ in (None, ""):   # run as a script: put tools/ on the path
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from intvrom import intvrom as R  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
LAYOUT = os.path.join(ROOT, "testcarts", "intv", "layout.inc")
PINS = os.path.join(ROOT, "intv", "pins.toml")
REGS = ("r0", "r1", "r2", "r3", "r4")


class CaseError(ValueError):
    pass


def parse_inc(text: str) -> Dict[str, int]:
    """`NAME equ <expression>` lines: numbers, `$hex`, names defined above, + and -. Comments start at `;`."""
    out: Dict[str, int] = {}
    for line in text.splitlines():
        m = re.match(r"^([A-Za-z_]\w*)\s+equ\s+([^;]+)", line)
        if not m:
            continue
        total, sign = 0, 1
        for tok in re.findall(r"[A-Za-z_]\w*|\$[0-9A-Fa-f]+|0[xX][0-9A-Fa-f]+|\d+|[+-]", m.group(2)):
            if tok == "+":
                sign = 1
            elif tok == "-":
                sign = -1
            else:
                if tok[0] == "$":
                    v = int(tok[1:], 16)
                elif tok[0].isdigit():
                    v = int(tok, 0)
                elif tok in out:
                    v = out[tok]
                else:
                    raise CaseError("layout.inc: %s uses %s before it is defined" % (m.group(1), tok))
                total += sign * v
                sign = 1
        out[m.group(1)] = total
    return out


_LAY: Optional[Dict[str, int]] = None


def layout(path: Optional[str] = None) -> Dict[str, int]:
    global _LAY
    if path is None and _LAY is not None:
        return _LAY
    with open(path or LAYOUT) as f:
        lay = parse_inc(f.read())
    if path is None:
        _LAY = lay
    return lay


def encode_branch(addr: int, kind: str = "call") -> List[int]:
    """`jsr r5, addr` (kind "call") or `j addr` (kind "jump") as three 10-bit decles."""
    if not 0 <= addr <= 0xFFFF:
        raise CaseError("address $%X is not a 16-bit address" % addr)
    rr = 1 if kind == "call" else 3
    return [0x0004, (rr << 8) | (((addr >> 10) & 0x3F) << 2), addr & 0x3FF]


@dataclass
class Case:
    name: str
    addr: int
    kind: str = "call"
    regs: Dict[str, int] = field(default_factory=lambda: {r: 0 for r in REGS})
    flags: int = 0
    ei: bool = True
    frames: int = 60
    presets: List[Tuple[int, List[int]]] = field(default_factory=list)
    inline: List[int] = field(default_factory=list)
    push_ret: bool = False  # a call whose return address is also on the stack first: the sound entries end by popping their return

    def __post_init__(self) -> None:
        self.regs = {**{r: 0 for r in REGS}, **self.regs}

    def validate(self, lay: Optional[Dict[str, int]] = None) -> None:
        lay = lay or layout()
        if not 0 <= self.addr <= 0xFFFF:
            raise CaseError("%s: address $%X is not 16 bits" % (self.name, self.addr))
        if self.kind not in ("call", "jump"):
            raise CaseError("%s: kind is call or jump" % self.name)
        for r, v in self.regs.items():
            if r not in REGS:
                raise CaseError("%s: register %s is not an input (R0-R4; R5 is the link)" % (self.name, r))
            if not 0 <= v <= 0xFFFF:
                raise CaseError("%s: %s is not a 16-bit value" % (self.name, r))
        if not 0 <= self.flags <= 15:
            raise CaseError("%s: flags are four bits (S Z O C)" % self.name)
        if not 0 <= self.frames <= 255:
            raise CaseError("%s: frames is 0..255" % self.name)
        if self.push_ret and self.kind != "call":
            raise CaseError("%s: push_ret goes with a call" % self.name)
        if self.inline and self.kind != "call":
            raise CaseError("%s: inline data follows a call, not a jump" % self.name)
        if len(self.inline) > lay["STUB_INLINE_LEN"] or any(not 0 <= w <= 0x3FF for w in self.inline):
            raise CaseError("%s: inline data is at most %d decles of 10 bits" % (self.name, lay["STUB_INLINE_LEN"]))
        ranges = [(0x0100, 0x01EF), (0x0200, 0x02EF), (lay["SCRATCH"], lay["SCRATCH"] + lay["SCRATCH_LEN"] - 1), (lay["RNG_SEED"], lay["RNG_SEED"])]
        used = 0
        for addr, words in self.presets:
            if not words or len(words) > 255 or any(not 0 <= w <= 0xFFFF for w in words):
                raise CaseError("%s: a preset holds 1 to 255 16-bit words" % self.name)
            if not any(lo <= addr and addr + len(words) - 1 <= hi for lo, hi in ranges):
                raise CaseError("%s: preset at $%04X is outside the free RAM ($0100-$01EF, $0200-$02EF, the scratch block, the random seed)" % (self.name, addr))
            used += 3 + 2 * len(words)
        if used > lay["CASE_STREAM_LEN"]:
            raise CaseError("%s: the presets take %d words, the case block holds %d" % (self.name, used, lay["CASE_STREAM_LEN"]))


def case_patches(case: Case, lay: Optional[Dict[str, int]] = None) -> List[Tuple[int, List[int]]]:
    """[(address, words)] to write into the cartridge for this case."""
    lay = lay or layout()
    case.validate(lay)
    regs: List[int] = []
    for r in REGS:
        regs += [case.regs[r] & 0xFF, case.regs[r] >> 8]
    stream: List[int] = []
    for addr, words in case.presets:
        stream += [addr & 0xFF, addr >> 8, len(words)]
        for w in words:
            stream += [w & 0xFF, w >> 8]
    patches = [
        (lay["CASE"], [1 if case.kind == "jump" else 2 if case.push_ret else 0]),
        (lay["CASE_REGS"], regs),
        (lay["CASE_FLAGS"], [case.flags << 4, 1 if case.ei else 0, case.frames, len(case.presets)]),
        (lay["STUB"], encode_branch(case.addr, case.kind)),
    ]
    if stream:
        patches.append((lay["CASE_STREAM"], stream))
    if case.inline:
        patches.append((lay["STUB_INLINE"], list(case.inline)))
    return patches


def patch_rom(rom: bytes, case: Case, lay: Optional[Dict[str, int]] = None) -> bytes:
    lay = lay or layout()
    try:
        segs = R.parse(rom)
        for addr, words in case_patches(case, lay):
            R.patch(segs, addr, words)
        return R.pack(segs, ten_bit=True)
    except R.RomError as e:
        raise CaseError("%s: %s" % (case.name, e)) from e


def read_pins(path: str = PINS) -> Dict[str, int]:
    with open(path, "rb") as f:
        return {s["name"]: s["address"] for s in tomllib.load(f).get("symbol", [])}


def _address(value, pins: Dict[str, int], where: str) -> int:
    if isinstance(value, int):
        return value
    if value in pins:
        return pins[value]
    raise CaseError("%s: %r is not a pinned name or an address" % (where, value))


def load_cases(path: str, pins: Optional[Dict[str, int]] = None) -> List[Case]:
    pins = read_pins() if pins is None else pins
    with open(path, "rb") as f:
        data = tomllib.load(f)
    out = []
    for i, c in enumerate(data.get("case", [])):
        where = c.get("name", "case %d" % i)
        if "name" not in c:
            raise CaseError("%s: a case needs a name" % where)
        if ("call" in c) == ("jump" in c):
            raise CaseError("%s: give exactly one of call and jump" % where)
        kind = "call" if "call" in c else "jump"
        out.append(Case(name=c["name"], addr=_address(c[kind], pins, where), kind=kind, regs=dict(c.get("regs", {})), flags=c.get("flags", 0), ei=c.get("ei", True),
                        frames=c.get("frames", 60), presets=[(int(a), list(w)) for a, w in c.get("presets", [])], inline=list(c.get("inline", [])), push_ret=bool(c.get("push_ret", False))))
    return out


@dataclass
class Result:
    """What the cart left in the result block."""
    stage: int
    ticks: int
    regs: Dict[str, int]
    flags: int
    stack: List[int]


def decode_result(mem: Sequence[int], lay: Optional[Dict[str, int]] = None) -> Result:
    lay = lay or layout()
    base = lay["R_AFTER"]
    names = ("r0", "r1", "r2", "r3", "r4", "r5")
    regs = {n: mem[base + i] for i, n in enumerate(names)}
    regs["sp"] = mem[base + 7]
    return Result(mem[lay["R_STAGE"]], mem[lay["R_TICKS"]], regs, (mem[base + 6] >> 4) & 0xF, list(mem[lay["R_STACK"]:lay["R_STACK"] + lay["R_STACK_LEN"]]))


def _parse_reg(items: Sequence[str]) -> Dict[str, int]:
    out = {}
    for it in items or []:
        k, _, v = it.partition("=")
        out[k.lower()] = int(v, 0)
    return out


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(prog="intvcase", description=__doc__.split("\n")[0])
    p.add_argument("rom")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--call")
    g.add_argument("--jump")
    g.add_argument("--all", metavar="CASES.TOML")
    p.add_argument("--reg", action="append")
    p.add_argument("--flags", type=lambda s: int(s, 0), default=0)
    p.add_argument("--no-ei", action="store_true")
    p.add_argument("--frames", type=int, default=60)
    p.add_argument("--preset", action="append", metavar="ADDR=W,W,...")
    p.add_argument("--inline", metavar="W,W,...")
    p.add_argument("--push-ret", action="store_true")
    p.add_argument("-o", "--out")
    p.add_argument("--outdir")
    a = p.parse_args(argv)
    try:
        with open(a.rom, "rb") as f:
            rom = f.read()
        pins = read_pins()
        if a.all:
            if not a.outdir:
                p.error("--all needs --outdir")
            os.makedirs(a.outdir, exist_ok=True)
            for c in load_cases(a.all, pins):
                with open(os.path.join(a.outdir, c.name + ".rom"), "wb") as f:
                    f.write(patch_rom(rom, c))
            return 0
        if not a.out:
            p.error("--out is required")
        kind, target = ("call", a.call) if a.call else ("jump", a.jump)
        addr = _address(int(target, 0) if re.match(r"^(0x|\$)?[0-9A-Fa-f]+$", target) and target not in pins else target, pins, "case")
        presets = []
        for pr in a.preset or []:
            ad, _, ws = pr.partition("=")
            presets.append((int(ad, 0), [int(w, 0) for w in ws.split(",")]))
        case = Case(name="cli", addr=addr, kind=kind, regs=_parse_reg(a.reg), flags=a.flags, ei=not a.no_ei, frames=a.frames, presets=presets,
                    inline=[int(w, 0) for w in a.inline.split(",")] if a.inline else [], push_ret=a.push_ret)
        with open(a.out, "wb") as f:
            f.write(patch_rom(rom, case))
    except (CaseError, R.RomError, OSError, ValueError) as e:
        print("intvcase: %s" % e, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
