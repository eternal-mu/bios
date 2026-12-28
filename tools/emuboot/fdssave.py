# SPDX-License-Identifier: MPL-2.0
"""The Famicom Disk System save check, on each core: boot the save disk (testcarts/fds/save.s), let it write one file and append another, then boot the
disk the drive wrote and compare every byte the program loads back with what it saved. A boot alone cannot see a write that does not take."""
from __future__ import annotations

import os
import sys

from . import provision
from .libretro import MEMORY_SYSTEM_RAM, Core, EmuError
from .trace import Check, Trace

CARTS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "testcarts", "fds")


def disk_maker():
    """testcarts/fds/mkdisks.py, which says what the program saves and where it loads it back."""
    if CARTS not in sys.path:
        sys.path.append(CARTS)
    import mkdisks
    return mkdisks


MEMORY_SAVE_RAM = 0             # FCEUmm: the disk sides, which the frontend keeps and puts back. Mesen exposes none: it keeps its own patch in the save folder
BLOCK = 0x0400                  # the result block of save.s: stage, phase, first LoadFiles A and Y, WriteFile A, AppendFile A
FRAMES = 3000                   # per boot: the boot animation and the load, then two writes of a few seconds each
CART = "save.fds"
CORES = ("fceumm", "mesen_nes", "arq_nes")
OPTIONS = {"mesen_nes": {"mesen_fdsautoinsertdisk": "disabled", "mesen_fdsfastforwardload": "disabled"},
           "arq_nes": {"arq_nes_fds_fast": "Off"}}   # the drive's own timing
RAM_SIZE = 0x800


def _differs(ram: bytes, f) -> str:
    got = ram[f.addr:f.addr + len(f.data)]
    if got == f.data:
        return ""
    at = next((i for i, (a, b) in enumerate(zip(got, f.data)) if a != b), len(got))
    return "byte %d of %d differs" % (at, len(f.data))


def verdict(first: bytes, second: bytes):
    """The checks, from the system RAM at the end of each boot."""
    a, b = disk_maker().SAVE_FILES
    stage, phase, load_a, load_y, write, append = first[BLOCK:BLOCK + 6] if len(first) >= BLOCK + 6 else bytes(6)
    wrote = stage == 3 and phase == 1 and load_a == 0 and load_y == 0
    why = "" if wrote else "the first boot did not get through its writes (stage %d, phase %d)" % (stage, phase)
    checks = [Check("write", wrote and write == 0, why or "WriteFile returned $%02X" % write),
              Check("append", wrote and append == 0, why or "AppendFile returned $%02X" % append)]
    stage, phase, load_a, load_y = second[BLOCK:BLOCK + 4] if len(second) >= BLOCK + 4 else bytes(4)
    checks.append(Check("reboot", stage == 3 and phase == 2 and load_a == 0 and load_y == 2,
                        "the saved disk: stage %d, LoadFiles A=$%02X, %d of 2 files" % (stage, load_a, load_y if phase == 2 else 0)))
    for name, f in (("written file", a), ("appended file", b)):
        d = _differs(second, f)
        checks.append(Check(name, not d, d or "%d bytes equal" % len(f.data)))
    return checks


def _default_core(name, sysdir, options):
    return Core(provision.ensure_core(name), sysdir, dict(options or {}), init_first=name == "mesen_nes", defaults=name == "arq_nes")


def _boot(core, disk: str, save: bytes) -> "tuple[bytes, bytes]":
    """Runs one boot to the program's end (or the frame budget). `save` is put back first. Returns the system RAM and the disk as the drive left it."""
    try:
        core.load(disk)
        if save:
            core.poke(MEMORY_SAVE_RAM, 0, save)
        ram = b""
        for _ in range(FRAMES // 10):
            core.run(10)
            ram = core.memory(MEMORY_SYSTEM_RAM, 0, RAM_SIZE)
            if len(ram) > BLOCK and ram[BLOCK] == 3:
                break
        return ram, core.memory(MEMORY_SAVE_RAM)
    finally:
        core.close()


def run_save(core_name, sysdir_files, disk, tmp, open_core=None):
    """Both boots on one core, in a fresh system folder that is also the save folder, so what a core keeps itself survives to the second boot."""
    trace = Trace(core_name)
    open_core = open_core or _default_core
    try:
        sysdir = os.path.join(tmp, "system")
        os.makedirs(sysdir, exist_ok=True)
        for name, data in sysdir_files.items():
            with open(os.path.join(sysdir, name), "wb") as f:
                f.write(data)
        copy = os.path.join(tmp, CART)
        with open(disk, "rb") as f, open(copy, "wb") as out:
            out.write(f.read())
        first, saved = _boot(open_core(core_name, sysdir, OPTIONS.get(core_name)), copy, b"")
        second, _ = _boot(open_core(core_name, sysdir, OPTIONS.get(core_name)), copy, saved)
        trace.checks = verdict(first, second)
    except (EmuError, provision.ProvisionError, OSError) as e:
        trace.crashed = str(e).splitlines()[0][:200]
    return trace


def plan(sysdir_files):
    """(core, run) per core, for the runner."""
    disk = os.path.join(CARTS, "prebuilt", CART)
    return [(c, lambda tmp, c=c: run_save(c, sysdir_files, disk, tmp)) for c in CORES]
