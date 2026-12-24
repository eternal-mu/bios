# SPDX-License-Identifier: MPL-2.0
"""Find or build the pinned emulators (pins.toml) in a cache dir: libretro cores from source at the pinned commit, MAME from the Ubuntu package.

Cache: $RELIABIOS_EMU_CACHE or ~/.cache/reliabios/emu. A core lands in <cache>/<name>-<commit12>/, so CI caches it keyed on the commit and a pin
bump builds fresh. Builds run plain make, prefixed with $MAKE_WRAPPER when it is set (a command such as a build throttle).
"""
from __future__ import annotations

import glob
import os
import shlex
import shutil
import subprocess
import tempfile
import tomllib
from typing import Dict, List, Optional, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))


class ProvisionError(Exception):
    pass


def pins() -> Dict[str, dict]:
    with open(os.path.join(HERE, "pins.toml"), "rb") as f:
        return tomllib.load(f)


def cache_dir() -> str:
    d = os.environ.get("RELIABIOS_EMU_CACHE") or os.path.join(os.path.expanduser("~"), ".cache", "reliabios", "emu")
    os.makedirs(d, exist_ok=True)
    return d


def core_dir(name: str, pin: Optional[dict] = None) -> str:
    pin = pin or pins()[name]
    return os.path.join(cache_dir(), "%s-%s" % (name, pin["commit"][:12]))


def _run(cmd: List[str], cwd: Optional[str] = None) -> None:
    r = subprocess.run(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if r.returncode != 0:
        tail = "\n".join(r.stdout.strip().splitlines()[-12:])
        raise ProvisionError("%s failed (exit %d):\n%s" % (" ".join(cmd[:3]), r.returncode, tail))


def ensure_core(name: str) -> str:
    """Path of <name>'s libretro core, built from the pinned commit if it is not cached yet."""
    pin = pins()[name]
    dest_dir = core_dir(name, pin)
    dest = os.path.join(dest_dir, os.path.basename(pin["artifact"]))
    if os.path.isfile(dest):
        return dest
    src = tempfile.mkdtemp(prefix="emuboot-src-")
    try:
        _run(["git", "init", "-q", src])
        _run(["git", "-C", src, "fetch", "-q", "--depth", "1", pin["repo"], pin["commit"]])
        _run(["git", "-C", src, "checkout", "-q", "FETCH_HEAD"])
        wrap = shlex.split(os.environ.get("MAKE_WRAPPER", ""))
        extra = ["-f", pin["makefile"]] if pin.get("makefile") else []
        if pin.get("prepare"):     # a make target run first
            _run(wrap + ["make", "-C", os.path.join(src, pin["build_dir"])] + extra + [pin["prepare"]])
        _run(wrap + ["make", "-j%d" % (os.cpu_count() or 2), "-C", os.path.join(src, pin["build_dir"])] + extra)
        built = os.path.join(src, pin["artifact"])
        if not os.path.isfile(built):
            raise ProvisionError("%s: build produced no %s" % (name, pin["artifact"]))
        os.makedirs(dest_dir, exist_ok=True)
        shutil.copyfile(built, dest + ".part")
        os.replace(dest + ".part", dest)
    finally:
        _remove_tree(src)
    return dest


def _remove_tree(path: str) -> None:
    """Remove a temp tree (files and links first, then the dirs); never follows a link."""
    for d, dirs, files in os.walk(path, topdown=False):
        for f in files:
            os.unlink(os.path.join(d, f))
        for sub in dirs:
            p = os.path.join(d, sub)
            os.unlink(p) if os.path.islink(p) else os.rmdir(p)
    os.rmdir(path)


def mame_version(exe: str, env: Optional[dict] = None) -> str:
    r = subprocess.run([exe, "-version"], capture_output=True, text=True, env=env)
    return r.stdout.split()[0] if r.returncode == 0 and r.stdout.split() else ""


def ensure_mame() -> Tuple[str, Dict[str, str]]:
    """(mame executable, extra environment). The system package when its version is the pin; otherwise the package extracted user-level into the cache
    (apt-get download + dpkg-deb -x: no root needed)."""
    pin = pins()["mame"]
    want = pin["version"].split("+")[0]
    sys_exe = shutil.which("mame")
    if sys_exe and mame_version(sys_exe) == want:
        return sys_exe, {}
    root = os.path.join(cache_dir(), "mame-" + want)
    exe = os.path.join(root, "usr", "games", "mame")
    env = {"LD_LIBRARY_PATH": os.path.join(root, "usr", "lib", "x86_64-linux-gnu")}
    full = dict(os.environ, **env)
    if not (os.path.isfile(exe) and mame_version(exe, full) == want):
        if not shutil.which("apt-get") or not shutil.which("dpkg-deb"):
            raise ProvisionError("MAME %s is not installed and apt-get/dpkg-deb are not available to fetch it" % want)
        dl = tempfile.mkdtemp(prefix="emuboot-deb-")
        try:
            pkgs = ["%s=%s" % (pin["package"], pin["version"])] + list(pin.get("extra_packages", []))
            _run(["apt-get", "download"] + pkgs, cwd=dl)
            os.makedirs(root, exist_ok=True)
            for deb in sorted(glob.glob(os.path.join(dl, "*.deb"))):
                _run(["dpkg-deb", "-x", deb, root])
        except ProvisionError:
            raise
        finally:
            _remove_tree(dl)
        if mame_version(exe, full) != want:
            raise ProvisionError("MAME %s was fetched but does not start (a system library is missing; install the mame package)" % want)
    return exe, env
