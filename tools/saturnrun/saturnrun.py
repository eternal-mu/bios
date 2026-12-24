#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
"""saturnrun: the runner of the Sega Saturn BIOS tests, over Beetle Saturn's libretro API.

  saturnrun.py self-test --bios <image> [--fuzz N --seed S --calls all|none|a,b]   the image alone: boots the test disc and no disc, judges what it left
  saturnrun.py play --bios <image>                                                  the play disc (runs, resets, changes discs) and the return disc
                                                                                    (calls the BIOS's screen, started again from it)
  saturnrun.py run --bios <image> [--disc <cue>|none] [--frames N]                 one boot: hand-off frame and time, picture, nothing judged
Environment: SATURN_CORE (core library), SATURN_DISC_DIR (the built test disc).
Output is a report: check, PASS/FAIL, and the names or counts that differ.
"""
from __future__ import annotations

import argparse
import dataclasses
import os
import sys

if __package__ in (None, ""):
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
    __package__ = "saturnrun"

from . import cores, host, model, suites  # noqa: E402
from .layout import L  # noqa: E402


def _read(path: str) -> bytes:
    with open(path, "rb") as f:
        return f.read()


def _calls(spec):
    if spec in (None, "all"):
        return None
    if spec == "none":
        return ()
    names = spec.split(",")
    bad = [n for n in names if n not in L.FUNCS]
    if bad:
        raise SystemExit("unknown call %s (known: %s)" % (", ".join(bad), ", ".join(L.FUNCS)))
    return names


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="saturnrun", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--core", help="beetle, yaba, both, or a core .so (default $SATURN_CORE; else both for self-test and play, beetle for diff and run)")
    sub = p.add_subparsers(dest="cmd")
    t = sub.add_parser("self-test")
    t.add_argument("--bios", required=True)
    t.add_argument("--fuzz", type=int, default=20)
    t.add_argument("--seed", type=int, default=1)
    t.add_argument("--calls", help="all, none or a comma list of call names (%s)" % ", ".join(L.FUNCS))
    y = sub.add_parser("play")
    y.add_argument("--bios", required=True)
    r = sub.add_parser("run")
    r.add_argument("--bios", required=True)
    r.add_argument("--disc", help="a .cue (default the built test disc), or none for the BIOS's own screen")
    r.add_argument("--frames", type=int, default=suites.MAX_BOOT_FRAMES)
    return p


def _checks(args, core):
    """The report of one suite on one core."""
    if args.cmd == "self-test":
        return suites.self_test(_read(args.bios), args.fuzz, args.seed, _calls(args.calls), core)
    return suites.play_suite(_read(args.bios), core)


def _run(args, core) -> int:
    bios = _read(args.bios)
    if args.disc == "none":
        n = suites.boot_nodisc(bios, args.frames, core)
        print("no disc: %s, frames %d, first picture at frame %s, %d distinct frames" % (n.crashed or "ran", n.frames, n.first_picture, n.distinct))
        return 0 if not n.crashed else 1
    r = suites.boot_disc(bios, core=core, max_frames=args.frames)
    print("entry after frame %s (%s), first read after %s, ready after %s (%s), frames run %d%s" % (
        r.entry_frame, suites._seconds(r, r.entry_frame), r.first_read_frame, r.ready_frame, suites._seconds(r, r.ready_frame), r.frames,
        ", stopped: " + r.crashed if r.crashed else ""))
    return 0 if r.ready_frame is not None else 1


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if args.cmd is None:
        build_parser().print_help()
        return 2
    # the suites that judge one image run on both cores; a named core (--core or SATURN_CORE) narrows that, and run takes one
    both = args.core == "both" or (args.core is None and args.cmd in ("self-test", "play") and not os.environ.get("SATURN_CORE"))
    names = list(cores.CORES) if both else [args.core]
    try:
        if args.cmd == "run":
            return max([_run(args, core) for core in names])
        checks = []
        for core in names:
            found = _checks(args, core)
            checks += [dataclasses.replace(c, name="[%s] %s" % (core, c.name)) for c in found] if both else found
    except host.HostError as e:
        print("saturnrun: %s" % e, file=sys.stderr)
        return 2
    print(suites.format_results(checks))
    judged = suites.judged(checks)
    return 0 if judged and all(c.ok for c in judged) else 1


if __name__ == "__main__":
    sys.exit(main())
