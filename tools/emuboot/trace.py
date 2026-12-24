# SPDX-License-Identifier: MPL-2.0
"""The emulator-independent core of the boot check: what an emulator run records (a Trace) and how it is judged (judge -> Outcome).

An emulator adapter runs a job and returns a Trace: a list of Snaps (the test cart's result block at some frames, and a digest of the screen at the
key frames), how many machine resets the emulator itself reported, and a crash note. judge() turns that into the checks below. Nothing here knows
which emulator or which system produced the trace, so the outcome logic is tested with a fake emulator (tests/).

Checks: boot (the run completed, no crash), handoff (the cart's result block shows the BIOS handed control to it, by a frame), pass (the cart's own
pass marker), alive (the cart's tick counter is still moving at the end), stable (no reset loop: the hand-off never disappears, the tick counter
never goes backwards, the emulator reported no reset), frame <n> (the screen digest at a key frame equals the golden).
"""
from __future__ import annotations

import hashlib
import json
import struct
import zlib
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple


@dataclass
class Snap:
    frame: int
    result: bytes = b""            # the cart's result block bytes at this frame (empty: not readable)
    digest: Optional[str] = None   # screen digest at this frame, only at key frames


@dataclass
class Trace:
    emu: str
    snaps: List[Snap] = field(default_factory=list)
    frames_run: int = 0
    resets: int = 0                 # machine resets the emulator itself reported (0 when it cannot report them)
    crashed: Optional[str] = None   # why the run did not complete (never emulator log text: logs can carry real BIOS checksums)
    notes: List[str] = field(default_factory=list)
    shots: Dict[int, Tuple[int, int, bytes]] = field(default_factory=dict)   # key frame -> (width, height, 4-byte pixels) for failure artifacts
    checks: Optional[List[Check]] = None   # a run that judged itself (saturn.py: a test suite): judge() passes these through


@dataclass
class Probe:
    """How to read the cart's result block: the three facts the checks need."""
    size: int                              # bytes of the block to snapshot
    handed_off: Callable[[bytes], bool]    # the BIOS reached the cart
    passed: Callable[[bytes], bool]        # the cart's own pass marker
    ticks: Callable[[bytes], int]          # a counter the cart advances every frame once it runs


@dataclass
class Spec:
    frames: int
    handoff_by: int
    window: int = 10                       # frames the tick counter must have moved in at the end
    golden: Optional[Dict[int, str]] = None  # key frame -> expected digest; None: do not compare


@dataclass
class Check:
    id: str
    ok: bool
    detail: str = ""
    na: str = ""          # why this emulator cannot judge it: neither a pass nor a failure


@dataclass
class Outcome:
    emu: str
    checks: List[Check]
    digests: Dict[int, str] = field(default_factory=dict)  # every key-frame digest seen (to record goldens)

    @property
    def ok(self) -> bool:
        judged = [c for c in self.checks if not c.na]
        return bool(judged) and all(c.ok for c in judged)

    def to_dict(self) -> dict:
        return {"emu": self.emu, "ok": self.ok, "checks": [{"id": c.id, "ok": c.ok, "detail": c.detail, **({"na": c.na} if c.na else {})} for c in self.checks],
                "digests": {str(k): v for k, v in sorted(self.digests.items())}}

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True)


def judge(trace: Trace, probe: Optional[Probe], spec: Spec) -> Outcome:
    if probe is None:   # a self-judging run: its own checks, or why it did not complete
        broke = [] if trace.crashed is None else [Check("boot", False, trace.crashed)]
        return Outcome(trace.emu, broke + list(trace.checks or []))
    checks: List[Check] = []
    snaps = sorted((s for s in trace.snaps if s.result), key=lambda s: s.frame)
    complete = trace.crashed is None and trace.frames_run >= spec.frames
    checks.append(Check("boot", complete, "ran %d of %d frames%s" % (trace.frames_run, spec.frames, "" if trace.crashed is None else ": " + trace.crashed)))
    first = next((s for s in snaps if probe.handed_off(s.result)), None)
    checks.append(Check("handoff", first is not None and first.frame <= spec.handoff_by,
                        "no hand-off to the cart" if first is None else "frame %d (limit %d)" % (first.frame, spec.handoff_by)))
    mark = next((s for s in snaps if probe.passed(s.result)), None)
    checks.append(Check("pass", mark is not None, "pass marker never written" if mark is None else "frame %d" % mark.frame))
    ticks = [(s.frame, probe.ticks(s.result)) for s in snaps if probe.handed_off(s.result)]
    end = snaps[-1].frame if snaps else 0
    older = [t for f, t in ticks if f <= end - spec.window]
    alive = bool(ticks) and bool(older) and ticks[-1][1] > older[-1]
    checks.append(Check("alive", alive, "cart ticks %s" % (ticks[-1][1] if ticks else "none")))
    problems = []
    seen = False
    for s in snaps:
        h = probe.handed_off(s.result)
        if seen and not h:
            problems.append("hand-off lost at frame %d" % s.frame)
            break
        seen = seen or h
    for (_, a), (f, b) in zip(ticks, ticks[1:]):
        if b < a:
            problems.append("tick counter went backwards at frame %d" % f)
            break
    if trace.resets:
        problems.append("the emulator reported %d machine reset(s)" % trace.resets)
    checks.append(Check("stable", not problems, "; ".join(problems) or "no reset seen"))
    digests = {s.frame: s.digest for s in trace.snaps if s.digest}
    if spec.golden is not None:
        for f in sorted(spec.golden):
            got = digests.get(f)
            checks.append(Check("frame %d" % f, got == spec.golden[f], "matches the golden" if got == spec.golden[f] else
                                "golden %s, got %s" % (spec.golden[f][:12], (got or "no frame")[:12])))
    return Outcome(trace.emu, checks, digests)


def frame_digest(width: int, height: int, bgra: bytes) -> str:
    """Digest of one frame buffer (4 bytes a pixel, the fourth ignored): 16 hex digits of a sha256 over the size and the colour bytes."""
    h = hashlib.sha256(struct.pack("<HH", width, height))
    h.update(b"".join(bgra[i:i + 3] for i in range(0, len(bgra) - 3, 4)) if len(bgra) % 4 == 0 else bgra)
    return h.hexdigest()[:16]


def write_png(path: str, width: int, height: int, bgra: bytes) -> None:
    """A small RGB PNG of a frame (failure artifacts)."""
    rows = bytearray()
    stride = width * 4
    for y in range(height):
        rows.append(0)
        line = bgra[y * stride:(y + 1) * stride]
        rows += b"".join(bytes((line[i + 2], line[i + 1], line[i])) for i in range(0, stride, 4))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(bytes(rows), 6)) + chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(png)
