# SPDX-License-Identifier: MPL-2.0
"""The boot jingle checks of the systems whose emulator runner lives outside emuboot (PlayStation: tools/ps1run), as matrix items:
one per core (both video regions, against the same image with the player switched off)."""
from __future__ import annotations

import os
from typing import Callable, List, Tuple

from . import generic, provision
from .libretro import EmuError
from .runner import Item
from .trace import Check, Trace


def run(pin: str, checks: Callable[[], list]) -> Trace:
    """`checks()` gives [(name, ok, detail)] or Checks. A runner that cannot finish says so with SystemExit: that is a failed run."""
    try:
        return Trace(pin, checks=[c if isinstance(c, Check) else Check(*c) for c in checks()])
    except (SystemExit, EmuError, provision.ProvisionError, OSError, RuntimeError) as e:
        return Trace(pin, crashed=(str(e) or type(e).__name__).splitlines()[0][:200])


def _ps1(root: str) -> List[Item]:
    from ps1run import run_jingle

    path = os.path.join(root, "ps1", "prebuilt", "ps1.bin")

    def checks(core):
        with open(path, "rb") as f:
            image = f.read()
        pieces = run_jingle.sample_pieces()
        return [("%s %s" % (region, name), ok, detail) for region in ("na", "eu") for name, ok, detail in run_jingle.check(core, region, image, pieces)]

    return [Item("%s ps1 jingle" % pin, pin, "ps1.bin", "jingle", (lambda tmp, p=pin, c=core: run(p, lambda: checks(c))), None, 0, 0)
            for pin, core in (("beetle_psx", "beetle"), ("pcsx_rearmed", "rearmed"))]


SYSTEMS = {"ps1": _ps1}


def items(root: str, bios: str) -> Tuple[List[Item], List[str]]:
    if generic.is_planned(root, bios):
        return [], ["SKIPPED: %s is planned: no image yet" % bios]
    return SYSTEMS[bios](root), []
