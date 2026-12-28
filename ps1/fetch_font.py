#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
"""The path of the pinned font (fonts/unifont.toml), downloaded on first use into the emulator cache of tools/emuboot/provision.py
($RELIABIOS_EMU_CACHE or ~/.cache/reliabios/emu). A second pinned source, a source archive, is asked only when the first gives nothing
good. Only the pinned font is ever returned or kept: the first source's bytes, or the archive's copy of the same text, gzipped here."""
import gzip
import hashlib
import http.client
import importlib.util
import io
import os
import sys
import tarfile
import tomllib
import urllib.request
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
PIN = os.path.join(HERE, "fonts", "unifont.toml")


def cache_dir():
    spec = importlib.util.spec_from_file_location("emuboot_provision", os.path.join(HERE, "..", "tools", "emuboot", "provision.py"))
    provision = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(provision)
    return provision.cache_dir()


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


class Refused(Exception):
    """Why a source gave nothing to use."""


def _download(url, sha256):
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "reliabios-build"})
        with urllib.request.urlopen(request, timeout=60) as reply:
            data = reply.read()
    except (OSError, http.client.HTTPException) as e:
        raise Refused("cannot download %s (%s)" % (url, " ".join(str(e).split())))
    if _sha256(data) != sha256:
        raise Refused("wrong sha256 for the download of %s" % url)
    return data


def _from_archive(second, hex_sha256):
    """The font's text out of the second source's archive, gzipped. The archive is only ever held in memory."""
    archive = _download(second["url"], second["sha256"])
    try:
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
            text = tar.extractfile(second["member"]).read()
    except (KeyError, tarfile.TarError):
        raise Refused("no %s in %s" % (second["member"], second["url"]))
    if _sha256(text) != hex_sha256:
        raise Refused("wrong sha256 for %s in %s" % (second["member"], second["url"]))
    return gzip.compress(text, mtime=0)


def _is_the_font(data, pin):
    """The pinned file itself, or a gzip of the pinned text (what _from_archive makes)."""
    if _sha256(data) == pin["sha256"]:
        return True
    try:
        return _sha256(gzip.decompress(data)) == pin.get("hex_sha256")
    except (OSError, EOFError, zlib.error):
        return False


def _from_a_source(pin):
    try:
        return _download(pin["url"], pin["sha256"])
    except Refused as first:
        if "second" not in pin:
            raise SystemExit("ps1 font: %s and it is not cached" % first)
        print("ps1 font: %s; trying %s" % (first, pin["second"]["url"]), file=sys.stderr)
        try:
            return _from_archive(pin["second"], pin["hex_sha256"])
        except Refused as second:
            raise SystemExit("ps1 font: %s, and %s; it is not cached" % (first, second))


def fetch(pin_path=PIN):
    with open(pin_path, "rb") as f:
        pin = tomllib.load(f)
    dest_dir = os.path.join(cache_dir(), "font-" + pin["sha256"][:12])
    dest = os.path.join(dest_dir, pin["file"])
    if os.path.isfile(dest):
        with open(dest, "rb") as f:
            if not _is_the_font(f.read(), pin):
                raise SystemExit("ps1 font: wrong sha256 for the cached %s; delete it and build again" % dest)
        return dest
    data = _from_a_source(pin)
    os.makedirs(dest_dir, exist_ok=True)
    part = "%s.%d.part" % (dest, os.getpid())
    try:
        with open(part, "wb") as f:
            f.write(data)
        os.replace(part, dest)
    finally:
        if os.path.exists(part):
            os.unlink(part)
    return dest
