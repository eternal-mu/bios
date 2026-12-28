# SPDX-License-Identifier: MPL-2.0
"""emuboot: boot a BIOS's own test carts on pinned headless emulators and judge the result.

  emuboot.py matrix <bios> [--emu geolith|mame] [--image F] [--case plain|eyecatch] [--prebuilt] [--record-goldens] [--artifacts DIR] [--summary FILE] [--json]
  emuboot.py dropin [--dist DIR | --preview] [--emu ...] [--artifacts DIR] [--summary FILE]
  emuboot.py fetch <bios|emulator>      build or install the pinned emulators into the cache and print where they are
  emuboot.py pin-key <bios>             the cache key for that BIOS's emulator builds (changes when a pin does)

Exit 0: every run passed (or the whole system is skipped, with a notice), 1: a check failed, 2: the emulator or inputs could not be set up.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from typing import List

from . import jingle, provision, runner, saturn, sound


def emit_summary(path: str, text: str) -> None:
    sys.stdout.write(text)
    target = path or os.environ.get("GITHUB_STEP_SUMMARY")
    if target:
        with open(target, "a") as f:
            f.write(text)


def finish(title: str, items, results, notes: List[str], args) -> int:
    emit_summary(getattr(args, "summary", None) or "", runner.summary_markdown(title, results, notes))
    for n in notes:
        if n.startswith("SKIPPED") and os.environ.get("GITHUB_ACTIONS"):
            print("::notice title=%s::%s" % (title, n))
    if getattr(args, "json", False):
        print(json.dumps([dict(r.outcome.to_dict(), run=r.item.label, seconds=round(r.seconds, 1)) for r in results], sort_keys=True))
    return 0 if all(r.outcome.ok for r in results) else 1


def cmd_matrix(args) -> int:
    root = runner.root_dir()
    notes: List[str] = []
    with tempfile.TemporaryDirectory(prefix="emuboot-in-") as tmp:
        if args.bios == "neogeo":
            emus = ("geolith", "mame") if args.emu == "all" else (args.emu,)
            items = runner.neogeo_items(root, tmp, emus, args.image, args.case, args.prebuilt)
        elif args.bios == "saturn":
            items, notes = saturn.items(root)
        elif args.bios in sound.SYSTEMS:
            items, notes = sound.items(root, args.bios)
        elif args.bios in runner.GENERIC:
            items, notes = runner.generic_items(root, args.bios)
        elif args.bios == "saturn":
            items, notes = saturn.items(root)
        elif os.path.isfile(os.path.join(root, args.bios, "bios.toml")):
            return finish("emu boot: " + args.bios, [], [], ["SKIPPED: no emulator boot check is defined for %s yet" % args.bios], args)
        else:
            print("emuboot: %s is not a BIOS dir" % args.bios, file=sys.stderr)
            return 2
        if not items:
            return finish("emu boot: " + args.bios, items, [], notes or ["nothing to run"], args) if notes else 2
        golden = runner.load_golden(root)
        results = runner.execute(items, golden, args.record_goldens, args.artifacts)
        if args.record_goldens:
            if all(r.outcome.ok for r in results):
                runner.save_golden(root, golden)
                notes.append("goldens recorded in %s" % runner.neogeo.GOLDEN)
            else:
                notes.append("goldens NOT recorded: a run failed its boot checks")
    return finish("emu boot: " + args.bios, items, results, notes, args)


def cmd_dropin(args) -> int:
    root = runner.root_dir()
    with tempfile.TemporaryDirectory(prefix="emuboot-in-") as tmp:
        dist = args.dist
        if args.preview:
            dist = os.path.join(tmp, "dist")
            r = subprocess.run([sys.executable, "-I", os.path.join(root, "tools", "release", "release.py"), "dist", "0.0.0", "--out", dist, "--root", root,
                                "--include-unreleased"], stdout=subprocess.DEVNULL)
            if r.returncode != 0:
                print("emuboot: the preview release did not build", file=sys.stderr)
                return 2
        emus = ("geolith", "mame") if args.emu == "all" else (args.emu,)
        items, notes = runner.dropin_items(root, dist, tmp, emus)
        title = "emu boot: drop-in containers" + (" (preview with unreleased companions)" if args.preview else "")
        if not items:
            return finish(title, items, [], notes, args)
        results = runner.execute(items, {}, False, args.artifacts)
        return finish(title, items, results, notes, args)


def cmd_jingle(args) -> int:
    """Records one startup on each of its cores and judges the recording; --wav keeps the first core's."""
    root = runner.root_dir()
    if args.bios == "neogeo":
        return jingle_neogeo(root, args)
    plans, why = runner.generic.plan_for(root, args.bios, runner.GENERIC[args.bios]["cart"], runner.GENERIC[args.bios]["cores"], runner.GENERIC[args.bios].get("options"))
    if why or args.bios not in jingle.SYSTEMS:
        print("emuboot: %s" % (why or "no jingle check for %s" % args.bios), file=sys.stderr)
        return 2
    ok = True
    for i, p in enumerate(x for x in jingle.plans(plans, args.bios) if args.core in (None, x.core)):
        with tempfile.TemporaryDirectory(prefix="emuboot-jingle-") as tmp:
            trace = jingle.run(args.bios, p, tmp, args.wav if i == 0 else None)
        ok = report_jingle(p.core, trace) == 0 and ok
    return 0 if ok else 1


def jingle_neogeo(root: str, args) -> int:
    """The Neo Geo has one recording: the MVS image on Geolith, built fresh."""
    with tempfile.TemporaryDirectory(prefix="emuboot-jingle-") as tmp:
        entries, images, comps, swap = runner.neogeo_inputs(root, tmp, False)
        with open(os.path.join(root, runner.neogeo.CART), "rb") as f:
            cart = f.read()
        entry = next(e for e in entries if e["file"] == "mvs.bin")
        trace = runner.neogeo_jingle(tmp, entry, images, comps, swap, cart, args.wav)
    return report_jingle("geolith", trace)


def report_jingle(core: str, trace) -> int:
    if trace.crashed:
        print("%s: %s" % (core, trace.crashed))
    for c in trace.checks or []:
        print("%s %s: %s %s" % (core, c.id, "ok  " if c.ok else "FAIL", c.detail))
    return 1 if trace.crashed or not all(c.ok for c in trace.checks or []) else 0


def cmd_fetch(args) -> int:
    if args.emu not in runner.EMUS_FOR and args.emu not in provision.pins():
        print("SKIPPED: no emulator boot check is defined for %s yet" % args.emu)   # a planned BIOS with no adapter: nothing to fetch (check.sh --emu then skips its matrix too)
        return 0
    if os.path.isfile(os.path.join(runner.root_dir(), args.emu, "bios.toml")) and runner.generic.is_planned(runner.root_dir(), args.emu):
        print("SKIPPED: %s is planned (no image yet): nothing to fetch" % args.emu)   # its emulators are built when its first image is committed
        return 0
    names = runner.EMUS_FOR.get(args.emu, [args.emu])
    try:
        for n in names:
            print(provision.ensure_mame()[0] if n == "mame" else provision.ensure_core(n))
    except (provision.ProvisionError, KeyError) as e:
        print("emuboot: %s" % e, file=sys.stderr)
        return 2
    return 0


def cmd_pin_key(args) -> int:
    print(runner.pin_key(args.bios))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="emuboot", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("matrix")
    m.add_argument("bios")
    m.add_argument("--emu", default="all", choices=["all", "geolith", "mame"])
    m.add_argument("--image")
    m.add_argument("--case", choices=["plain", "eyecatch"])
    m.add_argument("--prebuilt", action="store_true", help="use <bios>/prebuilt instead of building the images fresh")
    m.add_argument("--record-goldens", action="store_true")
    m.add_argument("--artifacts")
    m.add_argument("--summary")
    m.add_argument("--json", action="store_true")
    m.set_defaults(fn=cmd_matrix)
    d = sub.add_parser("dropin")
    d.add_argument("--dist", default="dist")
    d.add_argument("--preview", action="store_true", help="build a preview release that includes the unreleased companions, and boot that")
    d.add_argument("--emu", default="all", choices=["all", "geolith", "mame"])
    d.add_argument("--artifacts")
    d.add_argument("--summary")
    d.add_argument("--json", action="store_true")
    d.set_defaults(fn=cmd_dropin)
    j = sub.add_parser("jingle")
    j.add_argument("bios")
    j.add_argument("--wav")
    j.add_argument("--core")
    j.set_defaults(fn=cmd_jingle)
    f = sub.add_parser("fetch")
    f.add_argument("emu", help="a BIOS dir (all its emulators) or one emulator name")
    f.set_defaults(fn=cmd_fetch)
    k = sub.add_parser("pin-key")
    k.add_argument("bios")
    k.set_defaults(fn=cmd_pin_key)
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    return args.fn(args)
