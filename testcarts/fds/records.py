# SPDX-License-Identifier: MPL-2.0
"""The registry of the FDS test disks and the layout of the result block each kind of disk leaves in system RAM `$0400-$07FF`.

One table, three consumers: `mkdisks.py` builds the disks from it, the boot check decodes the block into named fields with it, and the
`tags.inc` it writes gives the 6502 sources the same constants. A field is a name and a value: a check prints the name, never the value.

Block header (every disk): byte 0 stage (1 started, 3 finished; the generic emuboot probe reads the same), 1-2 NMI count (little endian), 3 records written,
4 tag of the case in progress (a hang is named by it), then `$0410`+ the records. A record is 16 bytes: the tag, then 15 bytes the kind below names.
The `handoff` kind is the older layout of `probe.s` (README).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import cases

BLOCK = 0x0400                     # system RAM address of the block; its size is 1 KiB
BLOCK_SIZE = 0x400
RECORDS = 0x10                     # offset of the first record
RECORD_LEN = 16
H_STAGE, H_TICK, H_COUNT, H_CURRENT = 0, 1, 3, 4
STAGE_DONE = 3
P_MASK = 0xCF                      # the break and unused bits of a pushed P are not state

# Fields of a record after the tag, by kind (15 names). `p` is masked with P_MASK; names ending `.lo`/`.hi` pair into a 16-bit value only for display.
RECORD_FIELDS: Dict[str, List[str]] = {
    "calls": ["a", "x", "y", "p", "s", "sum.lo", "sum.hi", "b0", "b1", "zp06", "zp09", "zp0e", "sel0101", "zp00", "zp01"],
    "fuzz": ["n", "regs.lo", "regs.hi", "zp.lo", "zp.hi", "ram.lo", "ram.hi", "vram.lo", "vram.hi", "fx.lo", "fx.hi", "sel0101", "x0", "x1", "x2"],
    "pads": ["digest.lo", "digest.hi", "f5", "f6", "f7", "f8", "zp00", "zp01", "a", "n", "x0", "x1", "x2", "x3", "x4"],
    "vectors": ["hit", "a", "x", "y", "p", "s", "st0", "st1", "st2", "st3", "main", "regs-kept", "flag-pending", "x0", "x1"],
    "cycles": ["t.lo", "t.hi", "x0", "x1", "x2", "x3", "x4", "x5", "x6", "x7", "x8", "x9", "x10", "x11", "x12"],
}

# handoff layout of probe.s (offsets from the block start)
HO = dict(stage=0, tick=1, A=4, X=5, Y=6, P=7, S=8, nmi=9, irq=10, bad=11, passes=12, zp=0x10, stack=0x110, sums=0x210, pal=0x23A,
          soft=0x25C)               # the soft-reset record (reset disks): A X Y P S, $0100-$0103, a copy of $00-$FF, sums of $0100, $0200, $0300
SUM_NAMES = ["ppu.oam"] + ["ppu.chr.%d" % i for i in range(8)] + ["ppu.nam.%d" % i for i in range(4)] + ["ram.0200", "ram.0300", "ram.prg"]
SOFT_LEN = 5 + 4 + 256 + 6


@dataclass
class DiskSpec:
    name: str
    kind: str                      # handoff | soft | calls | fuzz | pads | vectors | cycles (vectors disk leaves both vectors and cycles records)
    suite: str                     # label of the group the disk belongs to (a name only)
    program: str                   # probe | calls | helpers | pads | vectors
    defines: Dict[str, str] = field(default_factory=dict)
    labels: List[str] = field(default_factory=list)     # record names, in tag order (tag = index + 1)
    record_kinds: Optional[List[str]] = None            # per record, when a disk mixes kinds (the vectors disk)
    script: str = ""               # input script by name (pads, boot-errors)
    frames: int = 700              # frames to run before giving up
    note: str = ""
    skip_cores: Tuple[str, ...] = ()   # cores that cannot run this disk (it is skipped)


def _vector_labels() -> Tuple[List[str], List[str]]:
    """In the order vectors.s writes them: NMI selectors, cycle probes, IRQ selectors, the watchdog."""
    names, kinds = [], []
    for sel in ("00", "40", "80", "C0", "C1", "FF"):
        names.append("nmi.selector-%s" % sel); kinds.append("vectors")
    for t in ("nmi.selector-40", "nmi.selector-80", "nmi.selector-C0", "irq.selector-C0", "irq.selector-40", "Delay131", "Delayms-1", "Delayms-3", "VINTWait", "ReadPads",
              "SpriteDMA", "DisPFObj", "Random", "MemFill"):
        names.append("cycles.%s" % t); kinds.append("cycles")
    for sel in ("00", "01", "3F", "40", "80", "81", "C0", "FF"):
        names.append("irq.selector-%s" % sel); kinds.append("vectors")
    names.append("irq.watchdog-service"); kinds.append("vectors")
    return names, kinds


def registry() -> Dict[str, DiskSpec]:
    from cases import errors_table, helpers_table, info_table, load_table, write_table
    out: Dict[str, DiskSpec] = {}

    def add(s: DiskSpec) -> None:
        out[s.name] = s
    add(DiskSpec("handoff", "handoff", "handoff", "probe", frames=700))
    add(DiskSpec("fill-a5", "handoff", "handoff", "probe", {"FILL": "$A5"}, frames=700, note="RAM, PRG-RAM and VRAM filled with $A5, then reset through the BIOS"))
    add(DiskSpec("fill-5a", "handoff", "handoff", "probe", {"FILL": "$5A"}, frames=700, note="the same with $5A"))
    for name, flag, typ in (("reset-53", "$35", "$53"), ("reset-ac", "$35", "$AC"), ("reset-bad-flag", "$34", "$53"), ("reset-bad-type", "$35", "$11"),
                            ("reset-no-flag", "$00", "$53")):
        add(DiskSpec(name, "soft", "reset", "probe", {"SOFT": "1", "SOFT_FLAG": flag, "SOFT_TYPE": typ}, frames=900,
                     note="a game-requested soft reset with $0102=%s $0103=%s" % (flag, typ)))
    add(DiskSpec("calls-load", "calls", "load", "calls", labels=load_table().names(), frames=16000))
    add(DiskSpec("calls-info", "calls", "info", "calls", labels=info_table(cases.total_files(cases.INFO_FILES)).names(), frames=16000))
    add(DiskSpec("calls-write", "calls", "write", "calls", labels=write_table(cases.total_files(cases.WRITE_FILES)).names(), frames=4000))
    for fault in ERROR_FAULTS:
        add(DiskSpec("errors-" + fault, "calls", "errors", "calls", labels=errors_table().names(), frames=4000,
                     skip_cores=MESEN_STALLS.get(fault, ()), note="Mesen's strict drive stalls the BIOS at a case that reads the damaged file" if fault in MESEN_STALLS else ""))
    for fault in BOOT_FAULTS:
        add(DiskSpec("boot-" + fault, "handoff", "errors", "probe", script="boot-" + fault, frames=1500, note="the BIOS must wait, then recover when the disk is corrected"))
    _, names = helpers_table()
    add(DiskSpec("helpers", "fuzz", "helpers", "helpers", labels=names, frames=4000))
    add(DiskSpec("pads", "pads", "pads", "pads", labels=cases.PAD_VARIANTS, script="pads", frames=900))
    vn, vk = _vector_labels()
    add(DiskSpec("vectors", "vectors", "vectors", "vectors", labels=vn, record_kinds=vk, frames=1500))
    return out


MESEN_STALLS = {"truncated": ("mesen",), "count-too-high": ("mesen",)}
# faults after the boot files (the BIOS loads those fine; the call that reads the faulted file reports it)
ERROR_FAULTS = ["ok", "order-swapped", "missing-data", "truncated", "count-too-high", "count-low"]
# faults at power-on (the BIOS cannot boot the first side; the second is used)
BOOT_FAULTS = ["wrong-side", "no-disk", "damaged-info"]


def tags_inc() -> str:
    """The constants the 6502 sources share with this file."""
    lines = ["; SPDX-License-Identifier: MPL-2.0", "; generated by mkdisks.py from records.py and cases.py: do not edit", ""]
    consts = [("RES", BLOCK), ("REC0", BLOCK + RECORDS), ("DATA", cases.DATA), ("CASE_LEN", cases.CASE_LEN), ("PREFILL", cases.PREFILL), ("BUF_INFO", cases.BUF_INFO),
              ("PAD_WINDOW", cases.PAD_WINDOW)]
    lines += ["%-12s = $%04X" % (n, v) for n, v in consts]
    lines.append("")
    for i, n in enumerate(cases.CALL_ORDER):
        lines.append("CALL_%-16s = %d" % (n.upper(), i))
    lines.append("")
    lines.append("; call table: address (2 bytes), inline pointers (1 byte)")
    lines.append(".macro CALL_TABLE")
    for n in cases.CALL_ORDER:
        addr, inl = cases.CALLS[n]
        lines.append("        .word $%04X ; %s" % (addr, n))
    lines.append(".endmacro")
    lines.append(".macro CALL_INLINE")
    for n in cases.CALL_ORDER:
        lines.append("        .byte %d ; %s" % (cases.CALLS[n][1], n))
    lines.append(".endmacro")
    lines.append("")
    lines.append("; pad script: port 1 then port 2 per frame of a window")
    lines.append(".macro PAD_SCRIPT_DATA")
    for a, b in cases.PAD_SCRIPT:
        lines.append("        .byte $%02X, $%02X" % (a, b))
    lines.append(".endmacro")
    lines.append(".macro PAD_ADDRS")
    for n, a in zip(cases.PAD_VARIANTS, cases.PAD_ADDRS):
        lines.append("        .word $%04X ; %s" % (a, n))
    lines.append(".endmacro")
    return "\n".join(lines) + "\n"


# ---- decoding ----
def _u16(b: bytes, o: int) -> int:
    return b[o] | (b[o + 1] << 8)


def decode_handoff(block: bytes) -> Dict[str, int]:
    """Named fields of a `handoff` block: the entry registers, page zero, the stack page, the sums, the palette. Counters and the stage are not state."""
    f: Dict[str, int] = {}
    for n in ("A", "X", "Y", "P", "S"):
        v = block[HO[n]]
        f["cpu." + n] = v & P_MASK if n == "P" else v
    for i in range(256):
        f["zp.$%02X" % i] = block[HO["zp"] + i]
    for i in range(256):
        f["stack.$%04X" % (0x100 + i)] = block[HO["stack"] + i]
    for i, n in enumerate(SUM_NAMES):
        f[n] = _u16(block, HO["sums"] + 2 * i)
    for i in range(32):
        f["ppu.palette.%02d" % i] = block[HO["pal"] + i]
    f["irq.vectors-1-2-taken"] = block[HO["bad"]]
    return f


def decode_soft(block: bytes) -> Dict[str, int]:
    o = HO["soft"]
    f: Dict[str, int] = {"passes": block[HO["passes"]]}
    for i, n in enumerate(("A", "X", "Y", "P", "S")):
        v = block[o + i]
        f["cpu." + n] = v & P_MASK if n == "P" else v
    for i, n in enumerate(("nmi-selector", "irq-selector", "reset-flag", "reset-type")):
        f["var.$010%d.%s" % (i, n)] = block[o + 5 + i]
    for i in range(256):
        f["zp.$%02X" % i] = block[o + 9 + i]
    for i, n in enumerate(("stack-sum", "ram.0200", "ram.0300")):
        f[n] = _u16(block, o + 9 + 256 + 2 * i)
    return f


def decode_records(spec: DiskSpec, block: bytes) -> Dict[str, int]:
    """`<record name>.<field>` for every record the disk wrote. A record the disk did not reach is simply absent: it is reported as missing."""
    out: Dict[str, int] = {}
    count = min(block[H_COUNT], (BLOCK_SIZE - RECORDS) // RECORD_LEN)
    for i in range(count):
        base = RECORDS + i * RECORD_LEN
        tag = block[base]
        if not 1 <= tag <= len(spec.labels):
            out["record.%d.tag" % i] = tag
            continue
        kind = spec.record_kinds[tag - 1] if spec.record_kinds else spec.kind
        name = spec.labels[tag - 1]
        for j, fname in enumerate(RECORD_FIELDS[kind]):
            v = block[base + 1 + j]
            out["%s.%s" % (name, fname)] = v & P_MASK if (fname == "p" or (kind == "vectors" and fname == "st0")) else v
    return out


def decode(spec: DiskSpec, block: bytes) -> Dict[str, int]:
    if len(block) < BLOCK_SIZE:
        raise ValueError("result block is %d bytes, not %d" % (len(block), BLOCK_SIZE))
    if spec.kind == "handoff":
        return decode_handoff(block)
    if spec.kind == "soft":
        return decode_soft(block)
    return decode_records(spec, block)
