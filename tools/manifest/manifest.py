#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
"""manifest: generate and check <bios>/manifest.json.

  manifest.py generate <bios dir> [--images DIR] [-o FILE]   (default images: <bios dir>/prebuilt, default out: <bios dir>/manifest.json)
  manifest.py check    <bios dir> [--images DIR]             exit 1 if the committed manifest.json differs from a fresh one
The inputs are <bios dir>/bios.toml; see tools/manifest/schema.json for the output shape.
"""
import argparse
import hashlib
import json
import os
import re
import sys
import tomllib

SCHEMA_VERSION = 1
SEMVER = re.compile(r"^\d+\.\d+\.\d+$")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def sources_digest(repo, sources):
    """sha256 over the listed source files (path and content, sorted by path). Content-based, so a manifest never goes
    stale when the commit that carries it lands. A missing source raises."""
    h = hashlib.sha256()
    for rel in sorted(sources):
        with open(os.path.join(repo, rel), "rb") as f:
            data = f.read()
        h.update(rel.encode() + b"\0" + hashlib.sha256(data).hexdigest().encode() + b"\n")
    return h.hexdigest()


PIXEL_FONT = "branding/fonts/PressStart2P-Regular.ttf"   # a BIOS whose sources list it embeds its glyphs (OFL 1.1, branding/fonts/PressStart2P-OFL.txt)


def build_manifest(repo, bios_dir, images_dir=None):
    with open(os.path.join(bios_dir, "bios.toml"), "rb") as f:
        cfg = tomllib.load(f)
    bios = cfg["bios"]
    if not isinstance(bios.get("version"), str) or not SEMVER.match(bios["version"]):
        raise ValueError(f"{bios_dir}/bios.toml: [bios] version must be MAJOR.MINOR.PATCH, got {bios.get('version')!r}")
    if PIXEL_FONT in bios.get("sources", []) and "OFL-1.1" not in bios["licence"]:
        raise ValueError(f"{bios_dir}/bios.toml: the images embed {PIXEL_FONT} glyphs, so licence must also list OFL-1.1 (e.g. \"MPL-2.0 AND OFL-1.1\")")
    images_dir = images_dir or os.path.join(bios_dir, "prebuilt")
    digest = sources_digest(repo, bios.get("sources", []))
    images = []
    for img in cfg["image"]:
        path = os.path.join(images_dir, img["file"])
        if not os.path.exists(path):
            raise FileNotFoundError(f"image listed in bios.toml is missing: {path}")
        images.append({
            "file": img["file"],
            "system": img["system"],
            "region": img.get("region", ""),
            "size": os.path.getsize(path),
            "sha256": sha256_file(path),
            "licence": bios["licence"],
            "sources_sha256": digest,
        })
    return {
        "schema_version": SCHEMA_VERSION,
        "bios": bios["name"],
        "title": bios.get("title", bios["name"]),
        "version": bios["version"],
        "licence": bios["licence"],
        "sources_sha256": digest,
        "images": images,
    }


REQUIRED_IMAGE_KEYS = ("file", "system", "size", "sha256", "licence", "sources_sha256")


def validate(m):
    """Returns a list of schema problems (empty = ok)."""
    bad = []
    if m.get("schema_version") != SCHEMA_VERSION:
        bad.append(f"schema_version is not {SCHEMA_VERSION}")
    if not SEMVER.match(str(m.get("version", ""))):
        bad.append("version is not MAJOR.MINOR.PATCH")
    if not m.get("images"):
        bad.append("no images")
    for i, img in enumerate(m.get("images", [])):
        for k in REQUIRED_IMAGE_KEYS:
            if k not in img:
                bad.append(f"images[{i}] lacks {k}")
        if len(str(img.get("sha256", ""))) != 64:
            bad.append(f"images[{i}].sha256 is not 64 hex digits")
        if not isinstance(img.get("size"), int) or img.get("size", 0) <= 0:
            bad.append(f"images[{i}].size is not a positive integer")
    return bad


def dump(m):
    return json.dumps(m, indent=2, sort_keys=True) + "\n"


def repo_root(bios_dir):
    return os.path.dirname(os.path.abspath(bios_dir))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="manifest")
    ap.add_argument("cmd", choices=["generate", "check"])
    ap.add_argument("bios_dir")
    ap.add_argument("--images")
    ap.add_argument("-o", "--out")
    a = ap.parse_args(argv)
    try:
        m = build_manifest(repo_root(a.bios_dir), a.bios_dir, a.images)
    except ValueError as e:
        print(f"manifest: {e}", file=sys.stderr)
        return 1
    problems = validate(m)
    if problems:
        print("manifest: " + "; ".join(problems), file=sys.stderr)
        return 1
    text = dump(m)
    target = a.out or os.path.join(a.bios_dir, "manifest.json")
    if a.cmd == "generate":
        with open(target, "w") as f:
            f.write(text)
        return 0
    try:
        with open(target) as f:
            old = f.read()
    except FileNotFoundError:
        print(f"manifest: {target} is missing; run generate", file=sys.stderr)
        return 1
    if old != text:
        import difflib
        sys.stderr.writelines(difflib.unified_diff(old.splitlines(True), text.splitlines(True), "committed", "fresh"))
        print("manifest: stale (committed manifest.json differs from a fresh one)", file=sys.stderr)
        return 1
    print("manifest: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
