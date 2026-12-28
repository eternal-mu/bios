# SPDX-License-Identifier: MPL-2.0
"""CI plan: which BIOS dirs to build, which to boot on the emulators, and whether to run the unit tests, from the changed files of a push or pull request.

  ci_plan.py [--all] [--base SHA] [--root .]    prints {"bios": [...], "emu": [...], "tests": bool} as one JSON line

Docs-only changes (*.md except CHANGELOG.md, docs/**) plan nothing. versions.lock and CHANGELOG.md run the unit tests, which hold the version check. build/**, check.sh and .github/** rebuild every BIOS. A change inside a BIOS dir
builds that BIOS, and so does a change to a file outside it that the BIOS's bios.toml lists in `sources` (the brand source its boot animation is generated from). tools/** and any other non-doc change run only the unit tests. --all, or a base that is missing or unreachable, plans everything.
`emu` (the BIOS dirs whose test carts are booted on the emulators, tools/emuboot) is `bios` plus: every BIOS when tools/emuboot/** or tools/release/** changed,
the BIOS a testcarts/<bios>/ change belongs to, and saturn or ps1 when its own runner (tools/<bios>run/**) changed.
"""
import argparse
import json
import os
import subprocess
import sys
import tomllib

SHARED = ("build/", ".github/")
SHARED_FILES = ("check.sh",)
EMU_TOOLS = ("tools/emuboot/", "tools/release/")
RUNNERS = (("tools/saturnrun/", "saturn"), ("tools/ps1run/", "ps1"))   # emulator runners of their own


def is_doc(path):
    """Docs-only changes plan nothing. CHANGELOG.md is the exception: `release.py versions check` needs a `### <bios> <version>` section in it, so editing it runs the unit tests."""
    return (path.endswith(".md") and path != "CHANGELOG.md") or path.startswith("docs/")


def emu_plan(files, all_bios, bios):
    emu = set(bios)
    for f in files:
        if f.startswith(EMU_TOOLS):
            return sorted(all_bios)
        parts = f.split("/")
        if parts[0] == "testcarts" and len(parts) > 2 and parts[1] in all_bios:
            emu.add(parts[1])
        for runner, system in RUNNERS:
            if f.startswith(runner) and system in all_bios:
                emu.add(system)
    return sorted(emu)


def plan(changed, all_bios, everything=False, inputs=None):
    """inputs: {bios dir: files outside it that the BIOS is built from} (its bios.toml `sources`, e.g. the brand source of the boot animation)."""
    if everything:
        return {"bios": sorted(all_bios), "emu": sorted(all_bios), "tests": True}
    files = [f for f in changed if f and not is_doc(f)]
    if not files:
        return {"bios": [], "emu": [], "tests": False}
    if any(f.startswith(SHARED) or f in SHARED_FILES for f in files):
        return {"bios": sorted(all_bios), "emu": sorted(all_bios), "tests": True}
    bios = {f.split("/", 1)[0] for f in files if "/" in f and f.split("/", 1)[0] in all_bios}
    bios |= {d for d, srcs in (inputs or {}).items() if d in all_bios and srcs & set(files)}
    bios = sorted(bios)
    return {"bios": bios, "emu": emu_plan(files, all_bios, bios), "tests": True}


def planned(root, d):
    """True for a BIOS dir whose bios.toml says status = "planned" (scaffolding only, no image to build yet). Same rule as release.py."""
    with open(os.path.join(root, d, "bios.toml"), "rb") as f:
        return tomllib.load(f).get("bios", {}).get("status") == "planned"


def bios_dirs(root):
    return sorted(d for d in os.listdir(root)
                  if os.path.isfile(os.path.join(root, d, "build.sh")) and os.path.isfile(os.path.join(root, d, "bios.toml"))
                  and not planned(root, d))


def build_inputs(root, bios):
    """{bios dir: set of its bios.toml `sources` that live outside the dir}: shared sources (branding/...) that rebuild that BIOS when they change."""
    out = {}
    for d in bios:
        with open(os.path.join(root, d, "bios.toml"), "rb") as f:
            srcs = tomllib.load(f).get("bios", {}).get("sources", [])
        out[d] = {s for s in srcs if not s.startswith(d + "/")}
    return out


def changed_files(root, base):
    """Files changed between base and HEAD, or None when base is unusable (empty, all zeros, not in the clone)."""
    if not base or set(base) == {"0"}:
        return None
    r = subprocess.run(["git", "-C", root, "diff", "--name-only", f"{base}...HEAD"], capture_output=True, text=True)
    if r.returncode != 0:
        r = subprocess.run(["git", "-C", root, "diff", "--name-only", base, "HEAD"], capture_output=True, text=True)
        if r.returncode != 0:
            return None
    return r.stdout.splitlines()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--base", default="")
    ap.add_argument("--root", default=".")
    a = ap.parse_args(argv)
    root = os.path.abspath(a.root)
    files = None if a.all else changed_files(root, a.base)
    bios = bios_dirs(root)
    print(json.dumps(plan(files or [], bios, everything=files is None, inputs=build_inputs(root, bios))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
