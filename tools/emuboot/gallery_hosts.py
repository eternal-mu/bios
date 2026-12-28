# SPDX-License-Identifier: MPL-2.0
"""gallery's systems without a hand-off cart in the boot checks: each is opened with an empty drive or our own test disc or cart, on the pinned core
its own test host uses. An opener returns a loaded core that has run no frame; `tmp` is an empty directory it may fill."""
from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from typing import Callable

from . import libretro, provision


@dataclass
class Host:
    seconds: float          # how long to record
    takeover: bool          # a program takes the screen over in that time
    open: Callable[[str, str], "libretro.Core"]


def _read(root: str, *parts: str) -> bytes:
    with open(os.path.join(root, *parts), "rb") as f:
        return f.read()


def _write(path: str, data) -> str:
    with open(path, "w" if isinstance(data, str) else "wb") as f:
        f.write(data)
    return path


def _ps1(root: str, tmp: str):
    from ps1run import host
    return host.open_machine("beetle", "na", tmp, _read(root, "ps1", "prebuilt", "ps1.bin"), host.probe_exe(), media="tray")   # the lid open: an empty drive


def _saturn(root: str, tmp: str):
    from saturnrun import cores, host
    host.stage_bios(tmp, _read(root, "saturn", "prebuilt", "saturn.bin"), cores.CORES["beetle"].bios_names)
    m = host.Machine(cores.core_path("beetle"), tmp)
    m.load(os.path.join(tmp, "no-disc.cue"))        # no such file: the drive is empty
    return m


def _intv(root: str, tmp: str):
    for name in ("exec.bin", "grom.bin"):
        shutil.copy(os.path.join(root, "intv", "prebuilt", name), os.path.join(tmp, name))
    m = libretro.Core(provision.ensure_core("freeintv"), tmp, {})
    m.load(os.path.join(root, "testcarts", "intv", "prebuilt", "boot-title.rom"))
    return m


HOSTS = {"ps1": Host(5.0, False, _ps1), "saturn": Host(6.0, False, _saturn), "intv": Host(5.0, True, _intv)}
