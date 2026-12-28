# SPDX-License-Identifier: MPL-2.0
"""Plans and runs the boot checks: the Neo Geo matrix, the drop-in containers, and the generic (Lynx, ColecoVision) systems; goldens, artifacts, summary.

An Item is one emulator run (a label, a function that produces a Trace in a temp dir, a probe and a spec). execute() runs them and judges each.
"""
from __future__ import annotations

import dataclasses
import json
import os
import pickle
import subprocess
import sys
import tempfile
import time
import tomllib
import zipfile
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

from . import fdssave, fdsstack, generic, jingle, neogeo, picture, provision
from .trace import Check, Probe, Spec, Trace, Outcome, judge, write_png

try:  # tools/ is on sys.path (emuboot.py puts it there; so does `unittest discover tools`)
    from release import release as rel
except ImportError:  # pragma: no cover
    rel = None


@dataclass
class Item:
    label: str
    emu: str
    image: str
    case: str
    run: Callable[[str], Trace]
    probe: Optional[Probe]                 # None: the run judges itself (trace.judge)
    frames: int
    handoff_by: int
    keys: Tuple[int, ...] = ()
    window: int = 10


@dataclass
class Result:
    item: Item
    outcome: Outcome
    seconds: float


def root_dir() -> str:
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def golden_path(root: str) -> str:
    return os.path.join(root, neogeo.GOLDEN)


def load_golden(root: str) -> dict:
    try:
        with open(golden_path(root)) as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def save_golden(root: str, data: dict) -> None:
    os.makedirs(os.path.dirname(golden_path(root)), exist_ok=True)
    with open(golden_path(root), "w") as f:
        json.dump(data, f, indent=1, sort_keys=True)
        f.write("\n")


def golden_for(golden: dict, item: Item) -> Optional[Dict[int, str]]:
    """The expected key-frame digests of an item, {frame: "missing"} when it has key frames but no golden yet (a missing golden fails), None without key frames."""
    if not item.keys:
        return None
    have = golden.get(item.emu, {}).get(item.image, {}).get(item.case, {})
    return {k: have.get(str(k), "missing") for k in item.keys}


def run_isolated(it: Item, tmp: str) -> Trace:
    """Run one item in a forked child so a crash in the emulator (Geolith runs in-process) fails this cell only; the trace comes back pickled through a file in tmp."""
    out = os.path.join(tmp, "trace.pickle")
    pid = os.fork()
    if pid == 0:                                     # child: never return into the caller's stack
        code = 70
        try:
            with open(out, "wb") as f:
                pickle.dump(it.run(tmp), f)
            code = 0
        except BaseException:
            pass
        finally:
            os._exit(code)
    _, status = os.waitpid(pid, 0)
    if os.WIFEXITED(status) and os.WEXITSTATUS(status) == 0:
        with open(out, "rb") as f:
            return pickle.load(f)
    how = "signal %d" % os.WTERMSIG(status) if os.WIFSIGNALED(status) else "exit %d" % os.WEXITSTATUS(status)
    return Trace(it.emu, crashed="emulator process died (%s)" % how)


def execute(items: List[Item], golden: dict, record: bool = False, artifacts: Optional[str] = None, log=print) -> List[Result]:
    results = []
    for it in items:
        t0 = time.monotonic()
        with tempfile.TemporaryDirectory(prefix="emuboot-") as tmp:
            trace = run_isolated(it, tmp)
        spec = Spec(it.frames, it.handoff_by, window=it.window, golden=None if record else golden_for(golden, it))
        v = judge(trace, it.probe, spec)
        if record and v.ok and it.keys:
            golden.setdefault(it.emu, {}).setdefault(it.image, {})[it.case] = {str(k): d for k, d in sorted(v.digests.items())}
        dt = time.monotonic() - t0
        results.append(Result(it, v, dt))
        log("%-4s %-8s %-14s %-9s %5.1fs  %s" % ("ok" if v.ok else "FAIL", it.emu, it.image, it.case, dt, "" if v.ok else first_failure(v)))
        if not v.ok and artifacts:
            save_artifacts(artifacts, it, v, trace)
    return results


def first_failure(v: Outcome) -> str:
    bad = [c for c in v.checks if not c.ok and not c.na]
    return "%s: %s" % (bad[0].id, bad[0].detail) if bad else ""


def save_artifacts(root: str, it: Item, v: Outcome, trace: Trace) -> None:
    d = os.path.join(root, "%s-%s-%s" % (it.emu, it.image.replace(".bin", ""), it.case))
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "outcome.json"), "w") as f:
        f.write(v.to_json() + "\n")
    for n, (w, h, px) in sorted(trace.shots.items()):
        write_png(os.path.join(d, "frame-%03d.png" % n), w, h, px)


def summary_markdown(title: str, results: List[Result], notes: List[str]) -> str:
    out = ["### %s" % title, ""]
    out += ["- " + n for n in notes] + ([""] if notes else [])
    if results:
        out += ["| emulator | image | case | result | seconds | first failing check |", "|---|---|---|---|---|---|"]
        for r in results:
            out.append("| %s | `%s` | %s | %s | %.1f | %s |" % (r.item.emu, r.item.image, r.item.case, "ok" if r.outcome.ok else "**FAIL**", r.seconds,
                                                              first_failure(r.outcome)))
        total = sum(r.seconds for r in results)
        bad = sum(1 for r in results if not r.outcome.ok)
        out += ["", "%d runs, %d failed, %.0f s of emulation." % (len(results), bad, total)]
        skipped = ["- Not judged: %s %s %s: %s (%s)" % (r.item.emu, r.item.image.replace(".bin", ""), r.item.case, c.id, c.na)
                   for r in results for c in r.outcome.checks if c.na]
        out += ([""] + skipped) if skipped else []
    return "\n".join(out) + "\n"


# ---- Neo Geo ----

def neogeo_inputs(root: str, tmp: str, prebuilt: bool) -> Tuple[List[dict], Dict[str, bytes], Dict[str, bytes], bool]:
    """(images from bios.toml, {file: bytes}, companions {sm1, sfix, zoom: bytes}, swap16). Builds the images fresh unless `prebuilt`."""
    cfg = rel.load_cfg(root, "neogeo")
    if prebuilt:
        built = os.path.join(root, "neogeo", "prebuilt")
    else:
        built = os.path.join(tmp, "built")
        subprocess.run([os.path.join(root, "neogeo", "build.sh"), built], check=True, stdout=subprocess.DEVNULL)
    images = {}
    for im in cfg["image"]:
        with open(os.path.join(built, im["file"]), "rb") as f:
            images[im["file"]] = f.read()
    paths = rel.resolve_companions(root, "neogeo", cfg, built, tmp, include_unreleased=True)
    comps = {}
    for cid in ("sm1", "sfix", "zoom"):
        if cid not in paths:
            raise RuntimeError("companion %s was not built" % cid)
        with open(paths[cid], "rb") as f:
            comps[cid] = f.read()
    return cfg["image"], images, comps, rel.swap_enabled(cfg)


def neogeo_items(root: str, tmp: str, emus=("geolith", "mame"), image: Optional[str] = None, case: Optional[str] = None, prebuilt: bool = False) -> List[Item]:
    entries, images, comps, swap = neogeo_inputs(root, tmp, prebuilt)
    with open(os.path.join(root, neogeo.CART), "rb") as f:
        cart = f.read()
    carts = {"plain": cart, "eyecatch": neogeo.with_eyecatch_flag(cart, 0)}
    items = []
    for emu in emus:
        for e in entries:
            if "region" not in e or (image and e["file"] != image):
                continue                       # companion files listed as images (sfix.bin) have no system or region
            if emu == "mame" and e["file"] not in ("mvs.bin", "aes.bin"):
                continue                       # MAME: MVS and AES Europe
            for cname, cbytes in carts.items():
                if case and cname != case:
                    continue

                def run(t, e=e, cbytes=cbytes, emu=emu):
                    sysdir = os.path.join(t, "system")
                    neogeo.sysdir_for_image(sysdir, e["system"], e["region"], images[e["file"]], comps, swap)
                    return neogeo.EMUS[emu](neogeo.Job(emu, e["system"], e["region"], sysdir, cbytes), t)

                items.append(Item("%s %s %s" % (emu, e["file"], cname), emu, e["file"], cname, run, neogeo.probe(), neogeo.FRAMES, neogeo.HANDOFF_BY, neogeo.KEY_FRAMES, neogeo.alive_window(e["system"], cname)))
            if e["file"] == "mvs.bin" and emu == "geolith" and case in (None, "jingle"):     # the sound of the startup (jingle.py), recorded from the core
                items.append(Item("geolith mvs.bin jingle", emu, e["file"], "jingle",
                                  (lambda t, e=e: neogeo_jingle(t, e, images, comps, swap, cart)), None, jingle.FRAMES, 0))
            if e["file"] == "mvs.bin":
                items += [Item("%s %s %s" % (emu, e["file"], cname), emu, e["file"], cname, run, None, neogeo_spec.frame, 0)
                          for cname, run in neogeo_pictures(emu, e, images, comps, swap, cart) if not case or cname == case]
    return items


def neogeo_jingle(tmp: str, entry: dict, images: Dict[str, bytes], comps: Dict[str, bytes], swap: bool, cart: bytes, wav: Optional[str] = None) -> Trace:
    """The MVS jingle recorded from Geolith, and the hand-off compared with the same boot without it (the image's switch zeroed): a cart with header
    flag 0, so the BIOS plays its eye-catcher, and a sound program that idles in RAM. Hand-off is the cart reaching the game's own requests (the
    probe's pass marker), not the BIOS's first call to it."""
    image = images[entry["file"]]
    if image.count(b"JNGL") != 1:
        return Trace("geolith", crashed="%s has no single jingle switch" % entry["file"])
    neo = os.path.join(tmp, "cart.neo")
    with open(neo, "wb") as f:
        f.write(neogeo.with_parked_m1(neogeo.with_eyecatch_flag(cart, 0)))
    probe = dataclasses.replace(neogeo.probe(), handed_off=neogeo.probe().passed)

    def plan(name: str, data: bytes):
        sub = os.path.join(tmp, name)
        container = neogeo.sysdir_for_image(os.path.join(sub, "neogeo"), "mvs", entry["region"], data, comps, swap)
        with open(container, "rb") as f:
            files = {neogeo.container_name("mvs"): f.read()}
        return generic.Plan("geolith", files, neo, probe, 0, {"geolith_system_type": "mvs", "geolith_region": entry["region"]}), sub

    states: list = []
    played, sub = plan("played", image)
    trace = jingle.run("neogeo", played, sub, wav, states)
    if trace.crashed:
        return trace
    muted, sub = plan("muted", image.replace(b"JNGL", bytes(4)))
    without = jingle.run("neogeo", muted, sub, None, states)
    if without.crashed:
        return without
    handoffs = [next(c.detail for c in t.checks if c.id == "hand-off") for t in (trace, without)]
    differ = neogeo.state_differences(*states) if len(states) == 2 else ["no comparable save state"]
    trace.checks += [Check("same hand-off frame", handoffs[0] == handoffs[1], "%s with the jingle, %s without" % tuple(handoffs)),
                     Check("same state at hand-off", not differ, "%d bytes differ%s" % (len(differ), ": " + " ".join(differ[:8]) if differ else ""))]
    return trace


neogeo_spec = picture.MODERN["neogeo"]


def neogeo_pictures(emu: str, entry: dict, images: Dict[str, bytes], comps: Dict[str, bytes], swap: bool, cart: bytes) -> List[Tuple[str, Callable[[str], Trace]]]:
    """Looks at the start screen (picture.py): a cart with header flag 0 gets the modern startup, a flag-2 cart gets a blank screen."""
    out = []
    for cname, flag, judge in (("picture", 0, lambda shot: picture.check_modern(shot, neogeo_spec)),
                               ("picture-none", 2, lambda shot: picture.check(shot, set(), neogeo_spec.screen[0]))):
        def run(t, flag=flag, judge=judge):
            sysdir = os.path.join(t, "system")
            neogeo.sysdir_for_image(sysdir, entry["system"], entry["region"], images[entry["file"]], comps, swap)
            at = neogeo_spec.frame
            trace = neogeo.EMUS[emu](neogeo.Job(emu, entry["system"], entry["region"], sysdir, neogeo.with_eyecatch_flag(cart, flag), at, (at,)), t)
            trace.checks = [judge(trace.shots.get(at))]
            return trace
        out.append((cname, run))
    return out


def dropin_items(root: str, dist: str, tmp: str, emus=("geolith", "mame")) -> Tuple[List[Item], List[str]]:
    """Boot each container of a release as it ships. Skips (with a visible note) when the release has none."""
    with open(os.path.join(dist, "release.json")) as f:
        data = json.load(f)
    stable = data["zips"]["stable"]   # the drop-in zip: released BIOSes only; a container only an unstable BIOS ships is not part of what users unzip
    containers = [c for c in data.get("containers", []) if stable in c.get("zips", [stable])]
    if not containers:
        return [], ["SKIPPED: this release ships no drop-in containers (neogeo.zip, aes.zip): a companion is not released yet. The job turns on when it is."]
    zpath = os.path.join(dist, stable)
    with open(os.path.join(root, neogeo.CART), "rb") as f:
        cart = f.read()
    items, notes = [], []
    with zipfile.ZipFile(zpath) as z:
        for c in containers:
            sysdir = os.path.join(tmp, "dropin-" + c["container"].replace(".zip", ""))
            os.makedirs(sysdir, exist_ok=True)
            with open(os.path.join(sysdir, c["container"]), "wb") as out:
                out.write(z.read(c["path"]))
            system = c["system"]
            regions = ["eu", "us", "jp", "as"]
            for emu in emus:
                for region in (regions if emu == "geolith" else ["eu"]):
                    def run(t, emu=emu, system=system, region=region, sysdir=sysdir):
                        return neogeo.EMUS[emu](neogeo.Job(emu, system, region, sysdir, cart), t)

                    items.append(Item("%s %s %s" % (emu, c["container"], region), emu, c["container"], region, run, neogeo.probe(), neogeo.FRAMES, neogeo.HANDOFF_BY))
    return items, notes


# ---- generic systems ----

# Which pinned emulators each BIOS's boot check needs (names in pins.toml).
EMUS_FOR = {"neogeo": ["geolith", "mame"], "coleco": ["gearcoleco"], "lynx": ["beetle_lynx", "handy"], "odyssey2": ["o2em"], "a5200": ["a5200"], "fds": ["fceumm", "mesen_nes", "arq_nes"], "intv": ["freeintv"], "a7800": ["prosystem"], "saturn": ["beetle_saturn", "yabasanshiro"],
             "ps1": ["beetle_psx", "pcsx_rearmed"]}


def pin_key(bios: str) -> str:
    """A cache key that changes exactly when one of this BIOS's emulator pins does."""
    pins = provision.pins()
    return "-".join("%s%s" % (n, provision.pin_id(pins[n])) for n in EMUS_FOR.get(bios, ()))   # a BIOS with no emulator boot check yet has an empty key


GENERIC = {
    "coleco": {"cart": "coleco/prebuilt/coleco-calltest.rom", "cores": ["gearcoleco"]},
    "lynx": {"cart": "lynx/prebuilt/*.lnx", "cores": ["beetle_lynx", "handy"]},
    "a5200": {"cart": "a5200/prebuilt/vectors.a52", "cores": ["a5200"], "options": {"a5200_bios": "official"}},   # the entry-probe cart; the result block is read from the savestate
    "fds": {"cart": "fds/prebuilt/handoff.fds", "cores": ["fceumm", "arq_nes"]},   # the hand-off test disk; the result block is in system RAM $0400 (testcarts/fds/probe.toml)
    # the NTSC image with the NTSC-header cart, then the PAL image (`7800 BIOS (E).rom`) with the PAL-header cart: the core asks for the name by the cart's region.
    # The result block is in system RAM $1800 (testcarts/a7800/probe.toml). Dormant while a7800/bios.toml says `planned`.
    # Only these two carts run here: the others in testcarts/a7800 (phase, fallback2600, the empty carts) have results the generic stage and frame probe does not read (see its README).
    "a7800": {"cart": "a7800/prebuilt/handoff.a78", "cores": ["prosystem"], "bios_in_ram": True,
              "extra": [{"case": "boot-pal", "cart": "a7800/prebuilt/handoff-pal.a78", "image": "a7800-pal.bin", "root_name": "7800 BIOS (E).rom"}]},
    "odyssey2": {"cart": "odyssey2/prebuilt/odyssey2-calltest.bin", "cores": ["o2em"]},   # the direct build: the select build needs a key
    "intv": {"cart": "intv/prebuilt/intv-calltest.rom", "cores": ["freeintv"]},   # off while intv is planned; the Intellicart-format cart
}


def generic_items(root: str, bios: str) -> Tuple[List[Item], List[str]]:
    g = GENERIC[bios]
    plans, why = generic.plan_for(root, bios, g["cart"], g["cores"], g.get("options"), g.get("extra"), g.get("bios_in_ram", False))
    if why:
        return [], ["SKIPPED: " + why]
    items = [Item("%s %s %s" % (p.core, bios, p.case) if p.case != "boot" else "%s %s" % (p.core, bios), p.core, bios, p.case, (lambda t, p=p: generic.run_plan(p, t)), p.probe, p.frames, p.frames // 2)
             for p in plans]
    layout = picture.LAYOUTS.get(bios)
    if layout:             # the drawn boot screen (picture.py), on each core that runs the default image
        for p in (p for p in plans if p.case == "boot"):
            seen = dataclasses.replace(p, cart=os.path.join(root, layout.cart)) if layout.cart else p
            items.append(Item("%s %s picture" % (p.core, bios), p.core, bios, "picture", (lambda t, p=seen: generic.run_picture(p, layout, t)), None, layout.frame, 0))
    if bios == "fds":      # saving takes two boots of one disk, the stack page one call at a time: checks of their own (fdssave.py, fdsstack.py)
        items += [Item("%s fds save" % core, core, bios, "save", run, None, fdssave.FRAMES * 2, 0) for core, run in fdssave.plan(plans[0].sysdir_files)]
        items += [Item("%s fds stack" % core, core, bios, "stack", run, None, fdsstack.FRAMES, 0) for core, run in fdsstack.plan_items(plans[0].sysdir_files)]
    items += [Item("%s %s jingle" % (p.core, bios), p.core, bios, "jingle", (lambda t, p=p: jingle.run(bios, p, t)), None, jingle.FRAMES, 0)      # the sound of the startup (jingle.py)
              for p in jingle.plans(plans, bios)]
    return items, []
