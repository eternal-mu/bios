# SPDX-License-Identifier: MPL-2.0
"""Checks, how they are run and how they are reported.

A check is one function over a machine. It records inputs: whether the image did what the documents promise (`ok`), and the part of the answer that any
correct image would give too (`value`), so it can be recorded. A value that is the image's own (an address, a handler) never goes into `value`.

The total is fixed by the selection of checks and cells (core x region), never by what the image does. Output carries check names, counts and input
numbers only: no value, no address, no exception text."""
from __future__ import annotations

import os
import pickle
import random
import tempfile
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Sequence, Tuple

Cell = Tuple[str, str]          # core, region

DID_NOT_RETURN = "did not come back"
NO_HANDOFF = "no hand-off"
DIED = "the emulator stopped"
BROKE = "the check could not be carried out"


class Stuck(Exception):
    """A call did not come back in its frame limit (or the machine went somewhere else)."""


class NoHandoff(Exception):
    pass


@dataclass
class Case:
    suite: str
    name: str
    fn: Callable
    covers: Sequence[Tuple[int, int]] = ()      # (table, number) entries of the documented call list
    record_only: bool = False                   # nothing is documented about it: not judged
    boot: str = "disc"                          # disc: from the state at hand-off; fresh: a boot of its own; tray, bad: from power on
    unjudged: str = ""                          # why it can judge no image: listed, neither run nor counted
    core: str = ""                              # the only core that can run it (the other refuses the disc, or does not keep what it reads)
    not_in: Sequence[Cell] = ()                 # cells it is not judged in: neither run nor counted there
    drc: bool = False                           # also run on the recompiler cell (host.DRC), which runs nothing else

    def runs_on(self, cell: Cell) -> bool:
        if cell in self.not_in:
            return False
        if cell[0] == "rearmed-drc":
            return self.drc
        return self.core in ("", cell[0])

    @property
    def key(self) -> str:
        return "%s: %s" % (self.suite, self.name)


def ours_only(fn):
    """A check of reliaBIOS's own choice, which no program can depend on: only an image whose header names reliaBIOS is judged."""
    def run(c):
        if c.m.image[0x108:0x10c] != b"reli":
            c.note = "not judged: a choice of reliaBIOS's own"
            c.expect(True)
            return
        fn(c)
    return run


def collector():
    """(cases, case): the list a module fills and the decorator that fills it: @case(suite, name, *covered entries)."""
    cases: List[Case] = []

    def case(suite: str, name: str, *covers: Tuple[int, int], record_only: bool = False, boot: str = "disc", unjudged: str = "", core: str = "",
             not_in: Sequence[Cell] = (), drc: bool = False):
        def add(fn):
            cases.append(Case(suite, name, fn, covers, record_only, boot, unjudged, core, not_in, drc))
            return fn
        return add
    return cases, case


@dataclass
class Result:
    records: List[Tuple[bool, object]] = field(default_factory=list)
    stopped: str = ""
    note: str = ""


class Ctx:
    def __init__(self, machine, cell: Cell, rng: random.Random, fuzz: int):
        self.m, self.cell, self.rng, self.fuzz = machine, cell, rng, fuzz
        self.core, self.region = cell
        self.records: List[Tuple[bool, object]] = []
        self.note = ""

    def expect(self, ok, value=None) -> None:
        """One input: did it do what is documented, and what of its answer is the same in every correct image (default: just that)."""
        self.records.append((bool(ok), bool(ok) if value is None else value))


def run_case(machine, case: Case, cell: Cell, seed: int, fuzz: int) -> Result:
    ctx = Ctx(machine, cell, random.Random("%d:%s" % (seed, case.key)), fuzz)    # the same inputs for every image, core and region
    stopped = ""
    try:
        machine.restore()
        case.fn(ctx)
    except Stuck:
        stopped = DID_NOT_RETURN
    except NoHandoff:
        stopped = NO_HANDOFF
    except Exception:                                                            # its text could carry an address the image made
        stopped = BROKE
        if os.environ.get("PS1RUN_TRACE") == "self-test":
            raise
    return Result(ctx.records, stopped, ctx.note)


@dataclass
class Row:
    key: str
    ok: bool
    lines: List[str]
    cells: int
    failed: int
    note: str = ""


@dataclass
class Report:
    rows: List[Row]
    skipped: Sequence["Case"] = ()

    @property
    def total(self) -> int:
        return sum(r.cells for r in self.rows)

    @property
    def failed(self) -> int:
        return sum(r.failed for r in self.rows)


def _numbers(ns: List[int]) -> str:
    return "input " + ", ".join(str(n) for n in ns[:8]) + (" and %d more" % (len(ns) - 8) if len(ns) > 8 else "")


def _each(cells: Sequence[Cell], fn: Callable[[Cell], Dict[str, Result]], jobs: int) -> Dict[Cell, Dict[str, Result]]:
    """fn(cell) for every cell, `jobs` forked children at a time (the cores keep global state)."""
    out: Dict[Cell, Dict[str, Result]] = {}
    with tempfile.TemporaryDirectory(prefix="ps1run-") as tmp:
        running, todo = {}, list(enumerate(cells))
        while todo or running:
            while todo and len(running) < max(1, jobs):
                i, cell = todo.pop(0)
                path = os.path.join(tmp, "%d.pickle" % i)
                pid = os.fork()
                if pid == 0:
                    code = 70
                    try:
                        with open(path, "wb") as f:
                            pickle.dump(fn(cell), f)
                        code = 0
                    finally:
                        os._exit(code)
                running[pid] = (cell, path)
            pid, status = os.wait()
            if pid not in running:
                continue
            cell, path = running.pop(pid)
            out[cell] = {}
            if status == 0:
                with open(path, "rb") as f:
                    out[cell] = pickle.load(f)
    return out


def _default_execute(*args):
    from . import session
    return session.run_cell(*args)


def _run(bios: bytes, cells, cases, seed, fuzz, execute, jobs):
    execute = execute or _default_execute
    return _each(cells, lambda cell: execute(bios, cell, cases, seed, fuzz), jobs or os.cpu_count() or 1)


def self_test(bios: bytes, cells: Sequence[Cell], cases: Sequence[Case], seed: int = 1, fuzz: int = 8, execute=None, jobs: int = 0) -> Report:
    skipped = [c for c in cases if c.unjudged]
    cases = [c for c in cases if not c.record_only and not c.unjudged]
    got = _run(bios, cells, cases, seed, fuzz, execute, jobs)
    rows = []
    for c in cases:
        lines, failed, note = [], 0, []
        ran = [cell for cell in cells if c.runs_on(cell)]
        for cell in ran:
            r = got[cell].get(c.key, Result([], DIED))
            bad = [i + 1 for i, (ok, _) in enumerate(r.records) if not ok]
            if r.note:
                note.append("%s/%s %s" % (cell + (r.note,)))
            if not (r.stopped or bad or not r.records):
                continue
            failed += 1
            why = []
            if bad:
                why.append("%d of %d wrong, %s" % (len(bad), len(r.records), _numbers(bad)))
            if r.stopped:
                why.append("%s after input %d" % (r.stopped, len(r.records)))
            lines.append("%s/%s: %s" % (cell + ("; ".join(why) or "no input ran",)))
        rows.append(Row(c.key, not failed, lines, len(ran), failed, "; ".join(note)))
    return Report(rows, skipped)


def format_report(report: Report) -> str:
    out = []
    suites: Dict[str, List[int]] = {}
    for r in report.rows:
        out.append("%s %s" % ("PASS" if r.ok else "FAIL", r.key))
        if r.note:
            out.append("    note: " + r.note)
        out += ["    " + line for line in r.lines]
        s = suites.setdefault(r.key.split(":", 1)[0], [0, 0])
        s[0] += r.cells
        s[1] += r.failed
    out += ["SKIP %s (not judging: %s)" % (c.key, c.unjudged) for c in report.skipped]
    out += ["%s: %d of %d passed" % (name, total - failed, total) for name, (total, failed) in suites.items()]
    out.append("%d checks, %d failed" % (report.total, report.failed))
    return "\n".join(out)
