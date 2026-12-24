# SPDX-License-Identifier: MPL-2.0
"""Runs the checks of one cell (a core and a region) on real emulators.

The checks that start at hand-off share one boot: the state is saved when the probe starts and restored before every check, so no check sees another's
leftovers. The others boot from power on, one forked child each. A child reports check by check; if it dies (a core crash, or a check that hangs
the host), the check it was on fails and a new child takes the rest."""
from __future__ import annotations

import os
import pickle
import signal
from typing import Dict, List, Sequence

from . import framework as fw
from . import host

CHECK_SECONDS = 120         # wall clock: only a hung core gets near it
STARTS_AT_HANDOFF = ("disc", "fresh")     # disc: one boot shared, its state restored before each check; fresh: a boot for each check


def ready(m) -> None:
    """The state every check starts from: the program is running and has put the default interrupt exit hook back (B0:18h ResetEntryInt), as a
    program does before it turns interrupts on. An image may hand off with its own hook still installed."""
    m.boot()
    m.call(0xb0, 0x18)
    m.save()


def _child(bios: bytes, cell: fw.Cell, cases: Sequence[fw.Case], seed: int, fuzz: int, media: str, log: str, so: str) -> None:
    core, region = cell
    with open(log, "ab") as out, host.temp_dir() as tmp:
        def send(*item):
            pickle.dump(item, out)
            out.flush()
        try:
            m = host.open_machine(core, region, tmp, bios, host.probe_exe(), so, media=media)
            if media in STARTS_AT_HANDOFF:
                ready(m)
                note = "hand-off at frame %d (%.2f s)" % (m.handoff_frame, m.handoff_frame / (m.av_info()[0] or 60.0))
                send("note", note)
        except Exception as e:
            why = fw.NO_HANDOFF if isinstance(e, host.NoHandoff) else fw.DIED
            for c in cases:
                send("done", c.key, fw.Result([], why))
            return
        for c in cases:
            send("start", c.key)
            signal.alarm(CHECK_SECONDS)
            result = fw.run_case(m, c, cell, seed, fuzz)
            signal.alarm(0)
            send("done", c.key, result)


def _read(log: str):
    with open(log, "rb") as f:
        while True:
            try:
                yield pickle.load(f)
            except (EOFError, pickle.UnpicklingError):
                return


def _collect(bios, cell, cases: List[fw.Case], seed, fuzz, media, tmp, so, results: Dict[str, fw.Result]) -> None:
    pending = list(cases)
    round_ = 0
    while pending:
        log = os.path.join(tmp, "%s-%d-%s.log" % (media, round_, len(results)))
        round_ += 1
        pid = os.fork()
        if pid == 0:
            code = 70
            try:
                if os.environ.get("PS1RUN_TRACE") != "self-test":       # the cores print their own logs
                    null = os.open(os.devnull, os.O_WRONLY)
                    os.dup2(null, 1)
                    os.dup2(null, 2)
                _child(bios, cell, pending, seed, fuzz, media, log, so)
                code = 0
            finally:
                os._exit(code)
        os.waitpid(pid, 0)
        current, note = None, ""
        for item in _read(log) if os.path.exists(log) else []:
            if item[0] == "note":
                note = item[1]
            elif item[0] == "start":
                current = item[1]
            else:
                results[item[1]] = item[2]
                current = None
        if note and cases[0].key in results:
            results[cases[0].key].note = note
        left = [c for c in pending if c.key not in results]
        if left and len(left) == len(pending) or current:
            victim = current or left[0].key
            results[victim] = fw.Result([], fw.DIED)
            left = [c for c in left if c.key != victim]
        pending = left


def run_cell(bios: bytes, cell: fw.Cell, cases: Sequence[fw.Case], seed: int, fuzz: int) -> Dict[str, fw.Result]:
    so = host.core_path(cell[0])
    results: Dict[str, fw.Result] = {}
    cases = [c for c in cases if c.runs_on(cell)]
    with host.temp_dir() as tmp:
        shared = [c for c in cases if c.boot == "disc"]
        if shared:
            _collect(bios, cell, shared, seed, fuzz, "disc", tmp, so, results)
        for c in cases:
            if c.boot != "disc":
                _collect(bios, cell, [c], seed, fuzz, c.boot, tmp, so, results)
    return results
