# SPDX-License-Identifier: MPL-2.0
"""Systems with a plain libretro core and a BIOS that is one file in the system folder (Lynx, ColecoVision): the system folder, the declarative
probe (testcarts/<system>/probe.toml) and the run. They stay off while the BIOS's status is "planned" (the rule of tools/release/ci_plan.py) and
turn on by themselves when the first image is committed. Covered by the fake-emulator tests; `frames` in probe.toml shortens the run for a cart whose one-byte tick counter would wrap.

probe.toml, in the cart's result block as the core exposes it as system RAM:
    [probe]
    offset = 48        # where the block starts in the core's system RAM
    size = 32
    handoff = { at = 0, min = 1 }              # or { at = 0, equals = "4c594e58" } (hex bytes)
    pass = { at = 0, equals = "03" }
    ticks = { at = 1, size = 2, endian = "little" }
    nmi = 0xE0         # optional: the cart's tick counter is its NMI count (ColecoVision): write this to VDP register 1 first (tools/cvcase enable_nmi)

The system folder holds the BIOS's root files exactly as the release zip's root does (`release.root_files`): the default image under `[bios] root_name`, and an `[[image]] root_name` puts that image there under its own name too (intv: exec.bin is the default, grom.bin has `root_name = "grom.bin"`).
A core with no system-RAM pointer (the a5200 core) says `source = "state"`: `offset` is then an address in the 64 KiB memory image of the core's savestate,
read through `a5200core.py` and `a5200state.py` (the state is walked to find the image, and a run where the core fell back to its built-in OS is refused).
"""
from __future__ import annotations

import glob
import os
import tomllib
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional

from . import picture, provision
from .libretro import Core, EmuError, MEMORY_SYSTEM_RAM
from .trace import Probe, Snap, Trace, frame_digest

FRAMES = 300
SNAP_EVERY = 10


def is_planned(root: str, bios: str) -> bool:
    with open(os.path.join(root, bios, "bios.toml"), "rb") as f:
        return tomllib.load(f).get("bios", {}).get("status") == "planned"


def probe_from_toml(spec: dict) -> Probe:
    def rule(r: dict) -> Callable[[bytes], bool]:
        at = r["at"]
        if "equals" in r:
            want = bytes.fromhex(r["equals"])
            return lambda b: b[at:at + len(want)] == want
        lo, hi = r["min"], r.get("max", 0xFF)       # `max`: a core that powers up its RAM with $FF must not look like a stage byte
        return lambda b: len(b) > at and lo <= b[at] <= hi

    t = spec["ticks"]
    size = t.get("size", 1)
    order = t.get("endian", "little")
    return Probe(spec["size"], rule(spec["handoff"]), rule(spec["pass"]),
                 lambda b: int.from_bytes(b[t["at"]:t["at"] + size], order) if len(b) >= t["at"] + size else 0)


@dataclass
class Plan:
    core: str                      # key in pins.toml
    sysdir_files: Dict[str, bytes]  # name in the system folder -> bytes
    cart: str                      # path
    probe: Probe
    offset: int
    options: Dict[str, str]
    nmi: Optional[int] = None      # a ColecoVision cart counts NMIs, which stay off until the cart writes VDP register 1 (cvcase.enable_nmi)
    source: str = "ram"             # "ram": the core's system RAM; "state": the memory image in its savestate (a5200state.py)
    frames: int = FRAMES            # probe.toml `frames`: fewer when the cart's tick counter is one byte and must not wrap
    case: str = "boot"              # the label of the run: "boot", or the region of a second image ("boot-pal")
    bios_in_ram: bool = False       # the 7800 core maps the BIOS into the top of system RAM: after load the image must be there, else the core ran the cart without reading it (a false pass)


def plan_for(root: str, bios: str, cart_glob: str, core_names: List[str], options: Optional[Dict[str, str]] = None,
             more_images: Optional[List[dict]] = None, bios_in_ram: bool = False) -> "tuple[list[Plan], Optional[str]]":
    """(plans, None) or ([], the reason this system is skipped). `more_images` lists second images of the same BIOS with their own cart and file name in the system
    folder, each a dict {"case", "cart", "image", "root_name"} (the 7800: the PAL image as `7800 BIOS (E).rom` with the PAL header cart): one more run per core."""
    if is_planned(root, bios):
        return [], "%s is planned: no image yet" % bios
    with open(os.path.join(root, bios, "bios.toml"), "rb") as f:
        cfg = tomllib.load(f)
    from release import release as rel
    try:
        roots = rel.root_files(cfg, bios)
    except ValueError as e:
        return [], str(e)
    if not roots or not any(f == rel.defaults(cfg, bios)[1] for f, _ in roots):
        return [], "%s has no default image in prebuilt/" % bios
    carts = sorted(glob.glob(os.path.join(root, "testcarts", cart_glob)))
    probe_toml = os.path.join(root, "testcarts", cart_glob.split("/")[0], "probe.toml")
    files = {}
    own_run = {e["image"] for e in more_images or []}     # an image with a run of its own (the 7800's PAL image) is not also in the default run's folder
    for image_file, name in roots:     # every root file the release ships: the default image, and a second one (the Intellivision graphics ROM beside the Executive ROM)
        if image_file in own_run:
            continue
        path = os.path.join(root, bios, "prebuilt", image_file)
        if not os.path.isfile(path):
            return [], "%s has no %s in prebuilt/" % (bios, image_file)
        with open(path, "rb") as f:
            files[name] = f.read()
    if not carts or not os.path.isfile(probe_toml):
        return [], "%s has no test cart with a probe.toml yet" % bios
    with open(probe_toml, "rb") as f:
        spec = tomllib.load(f)["probe"]
    plans = [Plan(c, files, carts[0], probe_from_toml(spec), spec["offset"], dict(options or {}), spec.get("nmi"), spec.get("source", "ram"), spec.get("frames", FRAMES),
                  bios_in_ram=bios_in_ram) for c in core_names]
    for e in more_images or []:
        ecarts = sorted(glob.glob(os.path.join(root, "testcarts", e["cart"])))
        eimage = os.path.join(root, bios, "prebuilt", e["image"])
        if not ecarts or not os.path.isfile(eimage):
            return [], "%s has no %s image or cart yet" % (bios, e["case"])
        with open(eimage, "rb") as f:
            efiles = {e["root_name"]: f.read()}
        plans += [Plan(c, efiles, ecarts[0], probe_from_toml(spec), spec["offset"], dict(options or {}), spec.get("nmi"), spec.get("source", "ram"),
                       spec.get("frames", FRAMES), e["case"], bios_in_ram) for c in core_names]
    return plans, None


def run_state_plan(plan: Plan, tmp: str, frames: int) -> Trace:
    """The state-read path: boot through a5200core.py (which checks the core read the image) and take the result block from the savestate's memory image."""
    from .a5200core import Core as StateCore, CoreError
    from .a5200state import mem_offset
    trace = Trace(plan.core)
    try:
        core = StateCore(provision.ensure_core(plan.core))
        with open(plan.cart, "rb") as f:
            cart = f.read()
        with core.boot(next(iter(plan.sysdir_files.values())), cart) as m:
            base = None
            for n in range(1, frames + 1):
                m.run_frame()
                if n % SNAP_EVERY == 0:
                    blob = m.state()
                    base = mem_offset(blob) if base is None else base
                    trace.snaps.append(Snap(n, blob[base + plan.offset:base + plan.offset + plan.probe.size]))
                trace.frames_run = n
    except (EmuError, CoreError, provision.ProvisionError, OSError, ValueError) as e:
        trace.crashed = str(e).splitlines()[0][:200]
    return trace


def prepare(plan: Plan, tmp: str) -> "tuple[str, str]":
    """(the system folder, the cart to load) for a plan, written under `tmp`."""
    sysdir = os.path.join(tmp, "system")
    os.makedirs(sysdir, exist_ok=True)
    for name, data in plan.sysdir_files.items():
        with open(os.path.join(sysdir, name), "wb") as f:
            f.write(data)
    cart = plan.cart
    if plan.core == "o2em" and os.path.getsize(cart) == 1024:
        # the O2EM core sizes a cartridge in 2 KiB banks and loads nothing from a 1 KiB file
        cart = os.path.join(tmp, "cart.bin")
        with open(plan.cart, "rb") as f, open(cart, "wb") as out:
            out.write(f.read().ljust(2048, b"\0"))
    if plan.nmi is not None:
        from cvcase import cvcase
        cart = os.path.join(tmp, "cart.rom")
        with open(plan.cart, "rb") as f, open(cart, "wb") as out:
            out.write(cvcase.enable_nmi(f.read(), plan.nmi))
    return sysdir, cart


def run_picture(plan: Plan, layout: picture.Layout, tmp: str) -> Trace:
    """Boot the plan's BIOS and look at the finished picture (picture.py): a run that judges itself."""
    trace = Trace(plan.core)
    try:
        sysdir, cart = prepare(plan, tmp)
        core = Core(provision.ensure_core(plan.core), sysdir, plan.options)
        try:
            core.load(cart)
            for n in range(1, layout.frame + 1):
                core.capture = n == layout.frame
                core.run(1)
                trace.frames_run = n
            with open(cart, "rb") as f:
                trace.checks = [picture.check(core.shot, layout.ink(f.read()), layout.screen_width, layout.screen_height)]
            if core.shot:
                trace.shots[layout.frame] = core.shot
        finally:
            core.close()
    except (EmuError, provision.ProvisionError, OSError) as e:
        trace.crashed = str(e).splitlines()[0][:200]
    return trace


def run_plan(plan: Plan, tmp: str, frames: Optional[int] = None) -> Trace:
    frames = frames or plan.frames
    if plan.source == "state":
        return run_state_plan(plan, tmp, frames)
    trace = Trace(plan.core)
    try:
        sysdir, cart = prepare(plan, tmp)
        core = Core(provision.ensure_core(plan.core), sysdir, plan.options)
        try:
            core.load(cart)
            if plan.bios_in_ram:
                image = next(iter(plan.sysdir_files.values()), b"")
                if not image or core.memory(MEMORY_SYSTEM_RAM, 0x10000 - len(image), len(image)) != image:
                    trace.crashed = "the core did not load the BIOS image (no file, or a name it does not ask for)"
                    return trace
            for n in range(1, frames + 1):
                core.capture = n == frames
                core.run(1)
                if n % SNAP_EVERY == 0:
                    snap = Snap(n, core.memory(MEMORY_SYSTEM_RAM, plan.offset, plan.probe.size))
                    if core.shot:
                        snap.digest = frame_digest(*core.shot[:2], core.shot[2])
                    trace.snaps.append(snap)
                trace.frames_run = n
        finally:
            core.close()
    except (EmuError, provision.ProvisionError, OSError) as e:
        trace.crashed = str(e).splitlines()[0][:200]
    return trace
