#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
"""ps1run: the public runner of the PlayStation BIOS harness, over two libretro cores (Beetle PSX and PCSX-ReARMed).

  ps1run.py self-test --bios <image> [choice]                           the image alone, against what the documents promise
  ps1run.py run --bios <image> [--core C --region R] [--disc none]      one boot: the hand-off frame and time, or the BIOS's own screen
choice: --core beetle|rearmed|rearmed-drc|all  --region na|eu|jp|all  --suite a,b|all  --only <part of a check name>  --seed S  --fuzz N  --jobs N
Environment: PS1RUN_BEETLE, PS1RUN_REARMED, PS1RUN_REARMED_DRC (core libraries), RELIABIOS_EMU_CACHE.
Output is a verdict: check, PASS or FAIL, and the cells, counts and input numbers that are wrong or differ; never a value read from an image.
"""
from __future__ import annotations

import argparse
import os
import sys

if __package__ in (None, ""):
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
    __package__ = "ps1run"

from . import framework as fw  # noqa: E402
from . import host, suites  # noqa: E402

CORES = tuple(host.CORES)
REGIONS = ("na", "eu", "jp")


def cells(core: str, region: str):
    return [(c, r) for c in (CORES if core == "all" else (core,)) for r in (REGIONS if region == "all" else (region,))]


def chosen(spec: str):
    if spec == "all":
        return list(suites.SUITES)
    names = spec.split(",")
    bad = [n for n in names if n not in suites.SUITES]
    if bad:
        raise SystemExit("unknown suite %s (known: %s)" % (", ".join(bad), ", ".join(suites.SUITES)))
    return names


def image(path: str) -> bytes:
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        raise SystemExit("ps1run: an image cannot be read")           # the path may be somebody's private one
    if len(data) != host.BIOS_SIZE:
        raise SystemExit("ps1run: a PlayStation BIOS image is %d bytes" % host.BIOS_SIZE)
    return data


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="ps1run", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter, allow_abbrev=False)
    sub = p.add_subparsers(dest="cmd")
    s = sub.add_parser("self-test", allow_abbrev=False)
    s.add_argument("--bios", required=True)
    s.add_argument("--core", default="all", choices=CORES + ("all",))
    s.add_argument("--region", default="all", choices=REGIONS + ("all",))
    s.add_argument("--suite", default="all")
    s.add_argument("--only", default="")
    s.add_argument("--seed", type=int, default=1)
    s.add_argument("--fuzz", type=int, default=8)
    s.add_argument("--jobs", type=int, default=0)
    r = sub.add_parser("run", allow_abbrev=False)
    r.add_argument("--bios", required=True)
    r.add_argument("--core", default="beetle", choices=CORES)
    r.add_argument("--region", default="na", choices=REGIONS)
    r.add_argument("--disc", default="test", choices=("test", "none"))
    r.add_argument("--frames", type=int, default=host.BOOT_LIMIT)
    return p


def run_once(args) -> int:
    bios = image(args.bios)
    with host.temp_dir() as tmp:
        m = host.open_machine(args.core, args.region, tmp, bios, host.probe_exe(), media="tray" if args.disc == "none" else "disc")
        if args.disc == "none":
            first = None
            for _ in range(args.frames):
                m.run(1)
                px = m.picture()[2]
                if first is None and len(px) >= 8 and px != px[:4] * (len(px) // 4):
                    first = m.frame
            sys.stderr.flush()
            print("no disc: ran %d frames, first picture at frame %s, %d distinct frames" % (m.frame, first, len(set(m.hashes))))
            return 0 if first is not None else 1
        try:
            m.boot(args.frames)
        except host.NoHandoff as e:
            print(e)
            return 1
        print("hand-off at frame %d (%.2f s)" % (m.handoff_frame, m.handoff_frame / (m.av_info()[0] or 60.0)))
        return 0


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if args.cmd is None:
        build_parser().print_help()
        return 2
    try:
        if args.cmd == "run":
            return run_once(args)
        todo = cells(args.core, args.region)
        cases = suites.select(chosen(args.suite), args.only)
        if not cases:
            raise SystemExit("ps1run: no check matches")
        for core in sorted({c for c, _ in todo}):
            host.core_path(core)                                         # build a missing core once, before the children
        report = fw.self_test(image(args.bios), todo, cases, args.seed, args.fuzz, jobs=args.jobs)
    except host.HostError as e:
        print("ps1run: %s" % e, file=sys.stderr)
        return 2
    print(fw.format_report(report))
    return 1 if report.failed else 0


if __name__ == "__main__":
    sys.exit(main())
