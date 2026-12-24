#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
"""The path of the pinned font (fonts/unifont.toml), downloaded on first use into the emulator cache of tools/emuboot/provision.py
($RELIABIOS_EMU_CACHE or ~/.cache/reliabios/emu). Only bytes with the pinned sha256 are ever returned."""
import hashlib
import importlib.util
import os
import tomllib
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
PIN = os.path.join(HERE, "fonts", "unifont.toml")


def cache_dir():
    spec = importlib.util.spec_from_file_location("emuboot_provision", os.path.join(HERE, "..", "tools", "emuboot", "provision.py"))
    provision = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(provision)
    return provision.cache_dir()


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def fetch(pin_path=PIN):
    with open(pin_path, "rb") as f:
        pin = tomllib.load(f)
    dest_dir = os.path.join(cache_dir(), "font-" + pin["sha256"][:12])
    dest = os.path.join(dest_dir, pin["file"])
    if os.path.isfile(dest):
        with open(dest, "rb") as f:
            if _sha256(f.read()) != pin["sha256"]:
                raise SystemExit("ps1 font: wrong sha256 for the cached %s; delete it and build again" % dest)
        return dest
    try:
        request = urllib.request.Request(pin["url"], headers={"User-Agent": "reliabios-build"})
        with urllib.request.urlopen(request, timeout=60) as reply:
            data = reply.read()
    except OSError as e:
        raise SystemExit("ps1 font: cannot download %s and it is not cached (%s)" % (pin["url"], " ".join(str(e).split())))
    if _sha256(data) != pin["sha256"]:
        raise SystemExit("ps1 font: wrong sha256 for the download of %s" % pin["url"])
    os.makedirs(dest_dir, exist_ok=True)
    with open(dest + ".part", "wb") as f:
        f.write(data)
    os.replace(dest + ".part", dest)
    return dest
