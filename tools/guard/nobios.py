# SPDX-License-Identifier: MPL-2.0
"""No-real-BIOS guard. Fails when a tracked file is
  - binary and outside <bios>/prebuilt/ or testcarts/,
  - larger than 64 KiB and outside those dirs,
  (except brand artwork: a .png/.webp/.ico/.woff2/.ogg under branding/ whose magic bytes match, up to 512 KiB,
   with no text or metadata chunk the term guard cannot read: PNG tEXt/zTXt/iTXt/eXIf, WebP EXIF/XMP; a .woff2 is brotli-packed,
   so it passes only when its SHA-256 is in WOFF2_REVIEWED, after a review of its decompressed tables),
  - a compressed archive (gzip, zip, xz, bzip2, 7z, zstd) anywhere, since the term guard cannot read inside one,
  - or when a <bios>/prebuilt/ does not hold exactly the images listed in <bios>/bios.toml.
It also fails on a line, in any tracked file, that gives the address where a console maker's signing key is published.
It compares no hashes (a real BIOS hash never goes in the repo). Whether a prebuilt image equals a fresh build is check.sh's job.

  nobios.py [--root .]      exit 0 clean, 1 with one line per violation on stderr
"""
import argparse
import hashlib
import os
import re
import struct
import subprocess
import sys
import tomllib

MAX_BYTES = 64 * 1024
BRAND_MAX_BYTES = 512 * 1024
# brand artwork: real image and font files under branding/, recognised by extension AND magic bytes
BRAND_MAGIC = {".png": lambda d: d.startswith(b"\x89PNG\r\n\x1a\n"),
               ".webp": lambda d: d[:4] == b"RIFF" and d[8:12] == b"WEBP",
               ".ico": lambda d: d.startswith(b"\0\0\1\0"),
               ".woff2": lambda d: d.startswith(b"wOF2"),
               ".ttf": lambda d: d.startswith(b"\0\1\0\0"),
               ".ogg": lambda d: d.startswith(b"OggS")}

PNG_REFUSED = {b"tEXt", b"zTXt", b"iTXt", b"eXIf"}
WEBP_REFUSED = {b"EXIF", b"XMP "}
# fonts whose decompressed name table and glyph names were reviewed (sha256 of the .woff2)
WOFF2_REVIEWED = {"4c9a88b3fb6888720d33aad7a81f4567cfa35173cdb7ff76dcf5bf7bca3a398c"}


def png_chunks(data):
    i = 8
    while i + 8 <= len(data):
        n, typ = struct.unpack_from(">I4s", data, i)
        yield typ
        i += 12 + n


def webp_chunks(data):
    i = 12
    while i + 8 <= len(data):
        typ, n = struct.unpack_from("<4sI", data, i)
        yield typ
        i += 8 + n + (n & 1)


def brand_metadata(path, data):
    """Reason string when a brand asset carries text the term guard cannot read, else None."""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".png":
        bad = sorted({t for t in png_chunks(data) if t in PNG_REFUSED})
        return f"PNG {b'/'.join(bad).decode()} chunk" if bad else None
    if ext == ".webp":
        bad = sorted({t for t in webp_chunks(data) if t in WEBP_REFUSED})
        return f"WebP {b'/'.join(bad).decode().strip()} chunk" if bad else None
    if ext == ".woff2" and hashlib.sha256(data).hexdigest() not in WOFF2_REVIEWED:
        return "woff2 not in WOFF2_REVIEWED (review its decompressed tables, then add its SHA-256)"
    return None


# magic bytes of the compressed archive formats refused in every dir
ARCHIVE_MAGIC = (b"\x1f\x8b", b"PK\x03\x04", b"PK\x05\x06", b"\xfd7zXZ\0", b"BZh", b"7z\xbc\xaf\x27\x1c", b"\x28\xb5\x2f\xfd")


def is_archive(head):
    return head.startswith(ARCHIVE_MAGIC) and not (head.startswith(b"BZh") and not head[3:4].isdigit())


def brand_asset(path, head):
    ext = os.path.splitext(path)[1].lower()
    return path.startswith("branding/") and ext in BRAND_MAGIC and BRAND_MAGIC[ext](head)


def allowed_dir(path):
    parts = path.split("/")
    return parts[0] == "testcarts" or (len(parts) >= 3 and parts[1] == "prebuilt")


def is_binary(data):
    return b"\0" in data[:8192]


def tracked(root):
    r = subprocess.run(["git", "-C", root, "ls-files", "-z"], capture_output=True)
    if r.returncode == 0:
        return [p for p in r.stdout.decode().split("\0") if p]
    out = []
    for d, _, fs in os.walk(root):
        if ".git" in d.split(os.sep):
            continue
        out += [os.path.relpath(os.path.join(d, f), root).replace(os.sep, "/") for f in fs]
    return out


def scan(root, files):
    problems = []
    for p in files:
        full = os.path.join(root, p)
        if not os.path.isfile(full):
            continue
        with open(full, "rb") as f:
            head = f.read(8192)
        if is_archive(head):
            problems.append(f"{p}: compressed archive (the term guard cannot read inside it)")
            continue
        if allowed_dir(p):
            continue
        size = os.path.getsize(full)
        if brand_asset(p, head):
            if size > BRAND_MAX_BYTES:
                problems.append(f"{p}: {size} bytes, over 512 KiB for a brand asset")
                continue
            with open(full, "rb") as f:
                why = brand_metadata(p, f.read())
            if why:
                problems.append(f"{p}: {why}")
            continue
        if size > MAX_BYTES:
            problems.append(f"{p}: {size} bytes, over 64 KiB outside prebuilt/ and testcarts/")
        if is_binary(head):
                problems.append(f"{p}: binary file outside prebuilt/ and testcarts/")
    return problems


def prebuilt_problems(root, files):
    problems = []
    biosdirs = sorted({p.split("/")[0] for p in files if p.endswith("/bios.toml") and p.count("/") == 1})
    for d in biosdirs:
        with open(os.path.join(root, d, "bios.toml"), "rb") as f:
            cfg = tomllib.load(f)
        listed = {i["file"] for i in cfg.get("image", [])}
        planned = cfg.get("bios", {}).get("status") == "planned"  # no image yet: nothing to require in prebuilt/
        have = {p.split("/", 2)[2] for p in files if p.startswith(f"{d}/prebuilt/")}
        for extra in sorted(have - listed):
            problems.append(f"{d}/prebuilt/{extra}: not an image listed in {d}/bios.toml")
        for missing in sorted(set() if planned else listed - have):
            problems.append(f"{d}/prebuilt/{missing}: listed in {d}/bios.toml but not committed")
    return problems


# Repositories that publish a console maker's signing key, as the SHA-256 of the lower-case "owner/name": this file must not be a pointer to one either.
KEY_SOURCES = {"983ef33eebde06974746c9087ff9071e5d969f7a06b0c2c3311bf0c8a6822902"}
REPO_ADDRESS = re.compile(rb"github(?:usercontent)?\.com[/:]([\w.-]+/[\w.-]+)", re.I)


def names_key_source(line, sources):
    for m in REPO_ADDRESS.finditer(line):
        name = m[1].lower().rstrip(b".")
        if hashlib.sha256(name[:-4] if name.endswith(b".git") else name).hexdigest() in sources:
            return True
    return False


def address_problems(root, files, sources=KEY_SOURCES):
    problems = []
    for p in files:
        full = os.path.join(root, p)
        if os.path.isfile(full):
            with open(full, "rb") as f:
                problems += [f"{p}:{n}: gives the address of a console maker's signing key" for n, line in enumerate(f, 1) if names_key_source(line, sources)]
    return problems


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=".")
    a = ap.parse_args(argv)
    root = os.path.abspath(a.root)
    files = tracked(root)
    problems = scan(root, files) + prebuilt_problems(root, files) + address_problems(root, files)
    for p in problems:
        print(p, file=sys.stderr)
    if not problems:
        print("nobios: ok")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
