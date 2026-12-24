# SPDX-License-Identifier: MPL-2.0
"""The two emulator cores the runner uses, and everything that differs between them: the pinned build, the names the image is staged under and the
core options. `SATURN_CORE` (a core name or a Beetle .so) picks the default; `SATURN_YABA_CORE` names another build of the second core, and
one in the cache's `yabasanshiro-patched/` is used in place of the pinned one."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Dict, Optional, Tuple

from emuboot import provision


@dataclass(frozen=True)
class CoreInfo:
    pin: str                                     # tools/emuboot/pins.toml
    bios_names: Tuple[str, ...]                  # files the core reads the BIOS from, in its system folder
    options: Dict[str, str] = field(default_factory=dict)
    disc_control: bool = True                    # takes a playlist and lets the host move the tray
    saves: bool = True                           # keeps what a program writes to internal backup memory
    settings_kept: bool = True                   # the console's settings bytes are still there after a reset
    area_follows_disc: bool = False              # the console's region is whatever the disc lists, so none is of another region
    pad_c: int = 11                              # the libretro button that is the console's C (A, B, Start and the directions are the same on both)
    cannot: Dict[str, str] = field(default_factory=dict)    # check name: why this core cannot judge it (reported "not judged", never a pass)


NO_SAVES = "this build keeps nothing written to internal backup memory (a byte written there reads back as 0)"
NO_TRAY = "this build has no disc control: the disc cannot be changed while it runs"
NO_SETTINGS = "this build forgets the console's settings bytes at a reset, and they were last seen on the page that wrote them"
NO_OTHER_AREA = "this build takes the console's region from the disc, so no disc is of another region"


CORES = {
    "beetle": CoreInfo("beetle_saturn", ("mpr-17933.bin", "sega_101.bin")),     # North America and Europe; Japan
    "yaba": CoreInfo("yabasanshiro", ("saturn_bios.bin",), {
        "yabasanshiro_force_hle_bios": "disabled",        # on, the core would run its own stand-in and score nothing of the image
        "yabasanshiro_frameskip": "disabled",             # every frame drawn, so a run does not depend on how fast the host is
    }, disc_control=False, saves=False, settings_kept=False, area_follows_disc=True, pad_c=10, cannot={
        "play: a saved file reads back": NO_SAVES,
        "play: the saved file is still there after the reset": NO_SAVES,
        "play: a disc change is seen and the new disc read": NO_TRAY,
        "play: the second disc is asked for: the wrong one refused, the right one read": NO_TRAY,
        "play: a reset with the second disc in starts that disc": NO_TRAY,
    }),
}


def kind_of(path: str) -> str:
    return "yaba" if os.path.basename(path).startswith("yabasanshiro") else "beetle"


PATCHED_DIR = "yabasanshiro-patched"     # in the emulator cache: a build of the second core with software video and its save memory exposed, if put there


def _override(name: str) -> Optional[str]:
    """The .so the environment names for a core, or None."""
    env = os.environ.get("SATURN_CORE")
    if name == "yaba":
        return os.environ.get("SATURN_YABA_CORE")
    return env if env and env not in CORES and kind_of(env) == name else None


def _preferred(name: str) -> Optional[str]:
    """The build to run in place of the pinned one: what the environment names, else the patched second core in the cache."""
    named = _override(name)
    if named or name != "yaba":
        return named
    patched = os.path.join(provision.cache_dir(), PATCHED_DIR, os.path.basename(provision.pins()[CORES[name].pin]["artifact"]))
    return patched if os.path.isfile(patched) else None


def built_path(name: str) -> Optional[str]:
    """The .so of a core that is already on disk (nothing is built), or None."""
    found = _preferred(name)
    if found:
        return found
    pin = provision.pins()[CORES[name].pin]
    path = os.path.join(provision.core_dir(CORES[name].pin, pin), os.path.basename(pin["artifact"]))
    return path if os.path.isfile(path) else None


def keeps_saves(name: str, save_bytes: int) -> bool:
    """Whether saves can be judged on a loaded core: by what the core is known to do, or because this build hands its backup memory to the host."""
    return CORES[name].saves or save_bytes > 0


def core_path(spec: Optional[str] = None) -> str:
    """The .so for a core name, a path, or (None) whatever `SATURN_CORE` says, Beetle if it says nothing."""
    spec = spec or os.environ.get("SATURN_CORE") or "beetle"
    if spec not in CORES:
        return spec
    return _preferred(spec) or provision.ensure_core(CORES[spec].pin)
