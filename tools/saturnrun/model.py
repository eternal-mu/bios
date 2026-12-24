# SPDX-License-Identifier: MPL-2.0
"""What the test disc leaves in its result block and how the runner judges it: no emulator in here, so every rule is unit-tested.

`parse_block` reads the block into a `Block`; `state_checks` are the known-value checks on what the BIOS left at hand-off; `gen_calls` builds the
system-call inputs (deterministic from a seed, boundary values first, only inputs inside the documented domains); `Model` is the oracle
behaviour of the calls, from their documented meaning (a handler set can be read back, a stored mask follows `(old & and) | or`)."""
from __future__ import annotations

import random
import struct
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from emuboot import report

from .layout import L

BAD_SLOT = 0xBAD50001                      # the disc's marker for a function slot that does not point at code
Entry = Tuple[int, int, int, int]          # fn, a0, a1, a2
Result = Tuple[int, int, int, int]         # ret, x0, x1, x2
FN_NAME = {v: k for k, v in L.FUNCS.items()}
CALLS = tuple(k for k in L.FUNCS if k != "clock_set")   # the ones the fuzz runs; clock_set runs once, last, in the state checks
JUDGED = tuple(k for k in CALLS if k != "pri_table_set")   # the priority-table call has no documented outcome to judge


@dataclass
class Check(report.Check):
    na: str = ""          # why this core cannot judge it (cores.py): neither a pass nor a failure


@dataclass
class Block:
    magic: int
    stage: int
    sum_ok: int
    sum_seen: int
    entry: Dict[str, int]
    vec: List[int]
    snap: Dict[str, int]

    @property
    def ready(self) -> bool:
        return self.magic == L.MAGIC and self.stage >= L.STAGE_READY


def words(buf: bytes, n: Optional[int] = None) -> List[int]:
    n = len(buf) // 4 if n is None else n
    return list(struct.unpack(">%dI" % n, buf[:n * 4]))


def parse_block(buf: bytes) -> Block:
    """The first `snap_end` bytes of the result block as read from RES."""
    need = L.O_SNAP + 4 * len(L.SNAPSHOT)
    if len(buf) < need:
        raise ValueError("the result block is %d bytes, %d needed" % (len(buf), need))
    w = lambda off: struct.unpack(">I", buf[off:off + 4])[0]
    entry = dict(zip(L.ENTRY_NAMES, words(buf[L.O_ENTRY:L.O_ENTRY + 4 * len(L.ENTRY_NAMES)])))
    snap = dict(zip((s.name for s in L.SNAPSHOT), words(buf[L.O_SNAP:], len(L.SNAPSHOT))))
    return Block(w(L.O_MAGIC), w(L.O_STAGE), w(L.O_SUM_OK), w(L.O_SUM_SEEN), entry, words(buf[L.O_VEC:], L.VEC_WORDS), snap)


def valid_code(p: int) -> bool:
    """A pointer a BIOS slot may hold: even, in the BIOS ROM or in high work RAM (the same rule the disc applies before it calls)."""
    return p % 2 == 0 and (0x100 <= p < 0x00100000 or 0x06000000 <= p < 0x06100000)


_EMPTY = Block(0, 0, 0, 0, {}, [0] * L.VEC_WORDS, {s.name: 0 for s in L.SNAPSHOT})


def state_checks(b: Optional[Block], slots: Dict[str, int]) -> List[Check]:
    """Known values of what a BIOS leaves at the hand-off. `slots` maps each BIOS function slot name to the word at its address after the disc ran.
    With no block (no hand-off) every check is there and failed, so the total never depends on how far a BIOS got."""
    out: List[Check] = []
    missing = b is None
    if b is None:
        b = _EMPTY

    def add(name, ok, detail=""):
        ok = bool(ok) and not missing
        out.append(Check(name, ok, "" if ok else ("no hand-off" if missing else detail)))

    add("handoff: first-read program loaded whole", b.sum_ok == 1, "word sum %08X does not match the disc's" % b.sum_seen)
    sp = b.entry.get("r15", 0)
    add("handoff: SP is the header's Stack-M", sp == L.MASTER_STACK, "r15 %08X, header %08X" % (sp, L.MASTER_STACK))
    add("handoff: VBR is the work-RAM vector table", b.entry.get("vbr") == L.VECTOR_BASE, "vbr %08X" % b.entry.get("vbr", 0))
    low = [b.vec[i] for i in (4, 6, 9, 10)]
    add("vectors: error vectors point at code", all(valid_code(v) for v in low), "%s" % ", ".join("%08X" % v for v in low))
    bad = [i for i in range(0x40, 0x80) if not valid_code(b.vec[i])]
    add("vectors: 0x40-0x7F point at code", not bad, "%d of 64 do not (first 0x%02X)" % (len(bad), bad[0]) if bad else "")
    for name, addr in sorted(L.SLOTS.items()):
        add("slot %s points at code" % name, valid_code(slots.get(name, 0)), "%08X" % slots.get(name, 0))
    add("smpc: command register idle", b.snap["smpc_sf"] & 1 == 0, "SF %02X" % b.snap["smpc_sf"])
    return out


class Model:
    """The documented behaviour of the calls, applied over a sequence: what a result must be given the inputs and the calls before it."""

    def __init__(self) -> None:
        self.scu: Dict[int, int] = {}
        self.cpu: Dict[int, int] = {}

    def judge(self, e: Entry, r: Result) -> Optional[bool]:
        """True or False for a call with a documented outcome; None for a call whose outcome is not documented (not judged)."""
        fn, a0, a1, _ = e
        ret, x0, x1, x2 = r
        name = FN_NAME.get(fn, "?")
        if ret == BAD_SLOT:
            return False
        if name == "scu_ihr_set":
            self.scu[a0] = x0 if a1 == 0 else a1       # a null handler clears the vector back to the BIOS's default handler
            return x0 == a1 if a1 else valid_code(x0)
        if name == "scu_ihr_get":
            return ret == self.scu[a0] if a0 in self.scu else None
        if name == "cpu_ihr_set":
            self.cpu[a0] = x0 if a1 == 0 else a1
            return (x0 == a1 and x1 == a1) if a1 else (valid_code(x0) and x1 == x0)
        if name == "cpu_ihr_get":
            return ret == self.cpu[a0] if a0 in self.cpu else None
        if name == "mask_set":
            return x0 == a0
        if name == "mask_chg":
            return x0 == ((x2 & a0) | a1) & 0xFFFFFFFF
        if name == "clock_set":
            return x0 == a0
        return None


def gen_calls(n: int, seed: int) -> Tuple[List[Entry], List[Tuple[int, bytes]]]:
    """`n` entries per fuzzed call in one deterministic sequence, plus the (address, bytes) tables the priority-table entries point at.

    Boundary values come first (zero, all ones, alternating bits, the ends of each documented domain), then seeded random values inside the domains.
    The calls are interleaved so a set is followed by gets of the same vectors."""
    rng = random.Random(seed)
    word = lambda: rng.choice((0, 0xFFFFFFFE, 0x06004000, 0x06000000 + rng.randrange(0, 0x100000, 2), rng.randrange(0, 1 << 32) & ~1))
    ents: List[Entry] = []
    tables: List[Tuple[int, bytes]] = []
    for i in range(n):
        v = L.SCU_VECTORS[i % len(L.SCU_VECTORS)] if i < len(L.SCU_VECTORS) else rng.choice(L.SCU_VECTORS)
        c = L.CPU_VECTORS[i % len(L.CPU_VECTORS)] if i < len(L.CPU_VECTORS) else rng.choice(L.CPU_VECTORS)
        ents.append((L.FUNCS["scu_ihr_set"], v, word(), 0))
        ents.append((L.FUNCS["scu_ihr_get"], v, 0, 0))
        ents.append((L.FUNCS["cpu_ihr_set"], c, word(), 0))
        ents.append((L.FUNCS["cpu_ihr_get"], c, 0, 0))
        m = (0, 0xFFFF, 0x5555, 0xAAAA)[i] if i < 4 else rng.randrange(0x10000)
        ents.append((L.FUNCS["mask_set"], m, 0, 0))
        a, o = ((0xFFFF, 0), (0, 0xFFFF), (0xFFFF, 0xFFFF), (0, 0))[i] if i < 4 else (rng.randrange(0x10000), rng.randrange(0x10000))
        ents.append((L.FUNCS["mask_chg"], a, o, 0))
        addr = L.RES + L.O_TABLE + len(tables) * L.TABLE_BYTES
        tab = struct.pack(">%dI" % L.TABLE_WORDS, *[(rng.choice((0, 0xF0, 0xF, rng.randrange(256)) ) << 16) | rng.randrange(0x10000) for _ in range(L.TABLE_WORDS)])
        tables.append((addr, tab))
        ents.append((L.FUNCS["pri_table_set"], addr | L.UNCACHED, 0, 0))
    return ents, tables


def encode_entries(ents: List[Entry]) -> bytes:
    return b"".join(struct.pack(">8I", *e, 0, 0, 0, 0) for e in ents)


def decode_results(buf: bytes, n: int) -> List[Result]:
    return [tuple(struct.unpack(">4I", buf[i * L.ENT_SIZE + 16:i * L.ENT_SIZE + 32])) for i in range(n)]


def judge_all(ents: List[Entry], res: List[Result]) -> Dict[str, Tuple[int, int, List[int]]]:
    """Per call name: (inputs judged, inputs that held, indexes that did not). Calls with no documented outcome are not counted."""
    m = Model()
    out: Dict[str, List] = {}
    for i, (e, r) in enumerate(zip(ents, res)):
        ok = m.judge(e, r)
        if ok is None:
            continue
        t = out.setdefault(FN_NAME[e[0]], [0, 0, []])
        t[0] += 1
        t[1] += 1 if ok else 0
        if not ok:
            t[2].append(i)
    return {k: (v[0], v[1], v[2]) for k, v in out.items()}


def own_defaults(ents: List[Entry], res: List[Result]) -> List[tuple]:
    """The results with each image's own default handler written as "default". A null handler puts the BIOS's default back, whose address is the image's
    own; what counts is that it is code, that both slots of a CPU vector hold it and that a get returns it until another handler is set."""
    left: Dict[Tuple[str, int], int] = {}
    out: List[tuple] = []
    for (fn, a0, a1, _), r in zip(ents, res):
        name, ret = FN_NAME.get(fn, "?"), r[0]
        key = (name[:3], a0)
        if name in ("scu_ihr_set", "cpu_ihr_set"):
            left.pop(key, None)
            cpu = name == "cpu_ihr_set"
            if a1 == 0 and ret != BAD_SLOT and valid_code(r[1]) and (not cpu or r[2] == r[1]):
                left[key] = r[1]
                r = (ret, "default", "default" if cpu else r[2], r[3])
        elif name in ("scu_ihr_get", "cpu_ihr_get") and key in left and ret == left[key]:
            r = ("default",) + tuple(r[1:])
        out.append(tuple(r))
    return out
