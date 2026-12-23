# SPDX-License-Identifier: MPL-2.0
"""Release helpers: changelog section extraction and promotion, and the dist/ layout (one drop-in zip with every variant, SHA256SUMS, release.json).

  release.py notes <CHANGELOG.md> <version>             print the version's section body; exit 1 if missing or empty
  release.py promote <CHANGELOG.md> <version> <date>    move Unreleased into a new version section (fails if present or empty)
  release.py dist <version> --out dist [--root .] [--include-unreleased]   build every BIOS (its build.sh) and lay out the four release assets
  release.py versions check [--bios B] [--root .]       fail unless every BIOS's version, image bytes, versions.lock and CHANGELOG section agree
  release.py versions update [--root .]                 record the current versions and prebuilt hashes in versions.lock (refuses a bad bump)
  release.py bios-tags [--root .]                       print <bios>-v<version> for every non-planned BIOS (the release workflow tags the new ones)

Versions: every BIOS has its own `[bios] version` (MAJOR.MINOR.PATCH), separate from the release's. `[bios] released = true` puts it in the stable zip and
needs 1.0.0 or later; any other non-planned BIOS is in progress (0.y.z) and ships only in the unstable zip. See tools/release/README.md "Versions".

Containers (`[[container]]` in bios.toml, see tools/release/README.md): the zip root holds deterministic inner zips (neogeo.zip, aes.zip) whose members
come from built images (optionally 16-bit byte-swapped) and `[[companion]]` files. A container is written only when every member exists; otherwise it
is skipped and the zip's README names what is missing. Never a partial container.
"""
import argparse
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tomllib
import zipfile

SEMVER = re.compile(r"^\d+\.\d+\.\d+$")
STABLE, UNSTABLE = "stable", "unstable"
LOCK = "versions.lock"
HEADING = re.compile(r"^## \[?([^\]\s]+)\]?.*$")
DOC_FILES = ("manifest.json",)
INNER = "reliabios"  # folder inside the zip holding every variant and the docs


def _sections(text):
    """Return [(heading_name, start_line, end_line)] over text.splitlines()."""
    lines = text.splitlines()
    heads = [(i, HEADING.match(l).group(1)) for i, l in enumerate(lines) if HEADING.match(l)]
    out = []
    for n, (i, name) in enumerate(heads):
        end = heads[n + 1][0] if n + 1 < len(heads) else len(lines)
        out.append((name, i, end))
    return lines, out


def section(text, version):
    """Body of `## [version]`, stripped of link-reference lines; None if the section is absent."""
    lines, secs = _sections(text)
    for name, start, end in secs:
        if name == version:
            body = [l for l in lines[start + 1:end] if not re.match(r"^\[[^\]]+\]:\s", l)]
            return "\n".join(body).strip("\n")
    return None


def promote(text, version, date):
    if not SEMVER.match(version):
        raise ValueError(f"version must be MAJOR.MINOR.PATCH, got {version!r}")
    if section(text, version) is not None:
        raise ValueError(f"CHANGELOG already has a section for {version}")
    lines, secs = _sections(text)
    for name, start, end in secs:
        if name == "Unreleased":
            body = "\n".join(lines[start + 1:end]).strip()
            if not body:
                raise ValueError("Unreleased section is empty")
            new = lines[:start + 1] + ["", f"## [{version}] - {date}"] + lines[start + 1:]
            return "\n".join(new).rstrip("\n") + "\n"
    raise ValueError("CHANGELOG has no Unreleased section")


def planned(root, d):
    """True for a BIOS dir whose bios.toml says status = "planned" (scaffolding only, no image to build or publish yet)."""
    with open(os.path.join(root, d, "bios.toml"), "rb") as f:
        return tomllib.load(f).get("bios", {}).get("status") == "planned"


def bios_dirs(root):
    return sorted(d for d in os.listdir(root)
                  if os.path.isfile(os.path.join(root, d, "build.sh")) and os.path.isfile(os.path.join(root, d, "bios.toml"))
                  and not planned(root, d))


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def load_cfg(root, bios):
    with open(os.path.join(root, bios, "bios.toml"), "rb") as f:
        return tomllib.load(f)


def defaults(cfg, bios):
    """(root_name or None, default image file or None) for a BIOS. A root_name needs exactly one default image; two defaults are an error."""
    root_name = cfg.get("bios", {}).get("root_name")
    marked = [i["file"] for i in cfg.get("image", []) if i.get("default")]
    if len(marked) > 1:
        raise ValueError(f"{bios}: more than one image has default = true")
    if root_name and not marked:
        raise ValueError(f"{bios}: root_name is set but no image has default = true")
    return root_name, (marked[0] if marked else None)


def root_files(cfg, bios):
    """[(image file, root file name)] for a BIOS, sorted by name: `[bios] root_name` is the default image's, and an `[[image]] root_name` gives that image its own root file too
    (a system whose emulator reads one file per region). Two images may not share a root name."""
    root_name, default = defaults(cfg, bios)
    out = [(default, root_name)] if root_name else []
    for i in cfg.get("image", []):
        if i.get("root_name"):
            out.append((i["file"], i["root_name"]))
    names = [n for _, n in out]
    if len(set(names)) != len(names) or len({f for f, _ in out}) != len(out):
        raise ValueError(f"{bios}: an image or a root_name is listed twice")
    return sorted(out, key=lambda t: t[1])


def channel(cfg):
    """`stable` for a BIOS with `[bios] released = true`, else `unstable` (in progress)."""
    return STABLE if cfg.get("bios", {}).get("released", False) else UNSTABLE


def zip_names(version):
    return {STABLE: f"reliabios-{version}.zip", UNSTABLE: f"reliabios-unstable-{version}.zip"}


def semver_key(v):
    return tuple(int(x) for x in v.split("."))


def version_rule_problems(bios, cfg):
    """Problems with a BIOS's own version alone: it must be MAJOR.MINOR.PATCH, 1.0.0 or later exactly when `released = true` (in progress stays 0.y.z)."""
    b = cfg.get("bios", {})
    v = b.get("version")
    if not isinstance(v, str) or not SEMVER.match(v):
        return [f"{bios}: [bios] version must be MAJOR.MINOR.PATCH, got {v!r}"]
    if not isinstance(b.get("released", False), bool):
        return [f"{bios}: [bios] released must be true or false"]
    major = semver_key(v)[0]
    if b.get("released", False) and major < 1:
        return [f"{bios}: released = true needs version 1.0.0 or later, got {v}"]
    if not b.get("released", False) and major >= 1:
        return [f"{bios}: version {v} is 1.0.0 or later but released is not true; an in-progress BIOS stays at 0.y.z"]
    return []


def bios_version(bios, cfg):
    bad = version_rule_problems(bios, cfg)
    if bad:
        raise ValueError("; ".join(bad))
    return cfg["bios"]["version"]


def prebuilt_hashes(root, bios):
    """{file name: sha256} of every committed <bios>/prebuilt/*.bin (images and the companions published from there)."""
    d = os.path.join(root, bios, "prebuilt")
    if not os.path.isdir(d):
        return {}
    return {f: sha256(os.path.join(d, f)) for f in sorted(os.listdir(d)) if f.endswith(".bin")}


def read_lock(root):
    """{bios: {"version": str, "sha256": {file: digest}}} from versions.lock; {} when the file is absent."""
    path = os.path.join(root, LOCK)
    if not os.path.isfile(path):
        return {}
    with open(path, "rb") as f:
        data = tomllib.load(f)
    return {b: {"version": e["version"], "sha256": dict(e.get("sha256", {}))} for b, e in data.items()}


def render_lock(entries):
    out = ["# SPDX-License-Identifier: MPL-2.0",
           "# Each BIOS's version and the sha256 of its prebuilt images, as last recorded. tools/release/release.py `versions check` (run by check.sh)",
           "# fails when the bytes change and the version does not, or the version changes and the bytes do not. Do not edit by hand:",
           "# bump [bios] version in bios.toml, rebuild, then run `python3 tools/release/release.py versions update`.", ""]
    for bios in sorted(entries):
        out += [f"[{bios}]", f'version = "{entries[bios]["version"]}"', "", f"[{bios}.sha256]"]
        out += [f'"{f}" = "{d}"' for f, d in sorted(entries[bios]["sha256"].items())]
        out.append("")
    return "\n".join(out)


def classify_version(root, bios, cfg, lock):
    """(state, message) for one BIOS against versions.lock. state: ok, new (not locked yet), bump (version and bytes both changed, lock to be updated),
    or fail (rule broken). Only `ok` passes `versions check`; `versions update` accepts new and bump."""
    bad = version_rule_problems(bios, cfg)
    if bad:
        return "fail", "; ".join(bad)
    v = cfg["bios"]["version"]
    have = prebuilt_hashes(root, bios)
    if not have:
        return "fail", f"{bios}: no prebuilt/*.bin to version"
    old = lock.get(bios)
    if old is None:
        return "new", f"{bios}: not in {LOCK}; run `release.py versions update`"
    same_bytes = have == old["sha256"]
    if same_bytes and v == old["version"]:
        return "ok", ""
    if same_bytes and v == "1.0.0" and semver_key(old["version"]) < semver_key("1.0.0"):
        # promotion: the finished image is released as it is, so the 0.y.z -> 1.0.0 step is the one version change without a byte change
        return "bump", f"{bios}: {old['version']} -> {v} (promotion, same bytes) is not in {LOCK} yet; run `release.py versions update`"
    if same_bytes:
        return "fail", f"{bios}: version is {v} but {LOCK} has {old['version']} and the image bytes are unchanged; a version changes only with the bytes, so revert the version"
    changed = sorted(f for f in set(have) | set(old["sha256"]) if have.get(f) != old["sha256"].get(f))
    if v == old["version"]:
        return "fail", f"{bios}: {', '.join(changed)} changed but the version is still {v}; bump [bios] version (README \"Versions\")"
    if semver_key(v) <= semver_key(old["version"]):
        return "fail", f"{bios}: bytes changed and the version went from {old['version']} to {v}; it must increase"
    return "bump", f"{bios}: {old['version']} -> {v} is not in {LOCK} yet; run `release.py versions update`"


def changelog_has_section(text, bios, version):
    return re.search(rf"^### {re.escape(bios)} {re.escape(version)}\s*$", text, re.M) is not None


def version_problems(root, only=None):
    """Every reason `versions check` fails (empty list = ok). Covers every non-planned BIOS, or just `only`."""
    lock = read_lock(root)
    changelog = ""
    if os.path.isfile(os.path.join(root, "CHANGELOG.md")):
        with open(os.path.join(root, "CHANGELOG.md")) as f:
            changelog = f.read()
    live = bios_dirs(root)
    bad = []
    for bios in live:
        if only and bios != only:
            continue
        state, msg = classify_version(root, bios, load_cfg(root, bios), lock)
        if state != "ok":
            bad.append(msg)
        elif not changelog_has_section(changelog, bios, lock[bios]["version"]):
            bad.append(f"{bios}: CHANGELOG.md has no `### {bios} {lock[bios]['version']}` section")
    if not only:
        bad += [f"{b}: in {LOCK} but not a live BIOS dir; run `release.py versions update`" for b in sorted(set(lock) - set(live))]
    return bad


def update_lock(root):
    """Rewrite versions.lock from the current versions and prebuilt hashes. Raises ValueError (and writes nothing) when a BIOS broke a rule."""
    lock = read_lock(root)
    entries, bad = {}, []
    for bios in bios_dirs(root):
        cfg = load_cfg(root, bios)
        state, msg = classify_version(root, bios, cfg, lock)
        if state == "fail":
            bad.append(msg)
        else:
            entries[bios] = {"version": cfg["bios"]["version"], "sha256": prebuilt_hashes(root, bios)}
    if bad:
        raise ValueError("\n".join(bad))
    with open(os.path.join(root, LOCK), "w") as f:
        f.write(render_lock(entries))
    return entries


def bios_tags(root):
    return [f"{b}-v{bios_version(b, load_cfg(root, b))}" for b in bios_dirs(root)]


def swap16(data):
    """Swap each pair of bytes (68000 word order to the byte order emulators' BIOS files use). Odd lengths are an error."""
    if len(data) % 2:
        raise ValueError("swap16 needs an even length")
    out = bytearray(data)
    out[0::2], out[1::2] = data[1::2], data[0::2]
    return bytes(out)


def swap_enabled(cfg):
    """The global byte-order switch: `[bios] swap16` (default true: MAME and Geolith order). A member swaps only when it asks for it and this is on."""
    return bool(cfg.get("bios", {}).get("swap16", True))


def resolve_companions(root, bios, cfg, built_dir, tmp, include_unreleased=False):
    """{id: file path} for the `[[companion]]` entries that are released. A companion with `released = false` is absent, unless `include_unreleased`
    (the emulator boot checks use it to test a drop-in before it ships). One with `dir` is built by <dir>/build.sh into tmp; one without is read from
    the BIOS's own build output (`file`)."""
    found = {}
    for c in cfg.get("companion", []):
        if not c.get("released", True) and not include_unreleased:
            continue
        if c.get("dir"):
            o = os.path.join(tmp, bios, "companion-" + c["id"])
            os.makedirs(o, exist_ok=True)
            subprocess.run([os.path.join(root, c["dir"], "build.sh"), o], check=True, stdout=subprocess.DEVNULL)
            path = os.path.join(o, c["file"])
        else:
            path = os.path.join(built_dir, c["file"])
        if os.path.isfile(path):
            found[c["id"]] = path
    return found


def container_plan(bios, cfg, built_dir, companions):
    """Per `[[container]]`: ({name, system, members: [(member name, source description, bytes, swapped)]} or None, missing source names).
    A container with any missing source gets no member list: it is skipped whole."""
    swap_on = swap_enabled(cfg)
    ids = {c["id"]: c for c in cfg.get("companion", [])}
    plans = []
    for c in cfg.get("container", []):
        name = c["name"]
        if "/" in name or name == INNER or not name:
            raise ValueError(f"{bios}: container name {name!r} is not a plain file name")
        seen, members, missing = set(), [], []
        for m in c.get("member", []):
            mn = m["name"]
            if "/" in mn or not mn or mn in seen:
                raise ValueError(f"{bios}: container {name}: member name {mn!r} is duplicated or not plain")
            seen.add(mn)
            if ("from" in m) == ("companion" in m):
                raise ValueError(f"{bios}: container {name}: member {mn} needs exactly one of from, companion")
            if "from" in m:
                src = os.path.join(built_dir, m["from"])
                if not os.path.isfile(src):
                    raise ValueError(f"{bios}: container {name}: member {mn}: image {m['from']} was not built")
                label = m["from"]
            else:
                cid = m["companion"]
                if cid not in ids:
                    raise ValueError(f"{bios}: container {name}: member {mn}: unknown companion {cid!r}")
                label = ids[cid]["file"]
                src = companions.get(cid)
                if src is None:
                    missing.append(mn)
                    continue
            with open(src, "rb") as f:
                data = f.read()
            swapped = bool(m.get("swap16", False)) and swap_on
            members.append((mn, label, swap16(data) if swapped else data, swapped))
        if not seen:
            raise ValueError(f"{bios}: container {name} has no members")
        plans.append({"name": name, "system": c.get("system"), "members": None if missing else members, "missing": missing})
    names = [p["name"] for p in plans]
    if len(set(names)) != len(names):
        raise ValueError(f"{bios}: duplicate container names")
    return plans


def container_bytes(members):
    """A deterministic zip: members sorted by name, fixed 1980-01-01 times, fixed attributes."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for mn, _, data, _ in sorted(members):
            info = zipfile.ZipInfo(mn, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            info.create_system = 3
            z.writestr(info, data)
    return buf.getvalue()


def release_json(root, built, version, cfgs, plans=None):
    """Machine-readable index of every image in the release, from each BIOS's manifest.json. A built image must match its manifest.
    Per image: the BIOS's own `version`, its `channel` (stable or unstable) and the `zips` that hold it (a stable image is in both zips; the
    top-level `version` is the release's). `containers` (when any shipped): per container its sha256 and per member name, source file, swap16, sha256, size."""
    names = zip_names(version)
    entries = []
    for bios in sorted(built):
        with open(os.path.join(root, bios, "manifest.json")) as f:
            manifest = json.load(f)
        bios_ver = bios_version(bios, cfgs[bios])
        if manifest.get("version") != bios_ver:
            raise ValueError(f"{bios}: manifest.json version {manifest.get('version')!r} differs from bios.toml {bios_ver!r}; regenerate the manifest")
        ch = channel(cfgs[bios])
        zips = [names[STABLE], names[UNSTABLE]] if ch == STABLE else [names[UNSTABLE]]
        roots = dict(root_files(cfgs[bios], bios))
        default = defaults(cfgs[bios], bios)[1]
        for img in sorted(manifest["images"], key=lambda i: i["file"]):
            src = os.path.join(built[bios], img["file"])
            digest = sha256(src)
            if digest != img["sha256"] or os.path.getsize(src) != img["size"]:
                raise ValueError(f"{bios}/{img['file']}: built image does not match manifest.json")
            entries.append({"bios": bios, "image": img["file"], "version": bios_ver, "channel": ch, "zips": zips, "sha256": digest, "size": img["size"],
                            "path": f"{INNER}/{bios}/{img['file']}", "default": img["file"] == default,
                            "root_name": roots.get(img["file"]),
                            "system": img.get("system"), "region": img.get("region")})
    out = {"version": version, "zips": {STABLE: names[STABLE], UNSTABLE: names[UNSTABLE]}, "images": entries}
    containers = []
    for bios in sorted(plans or {}):
        ch = channel(cfgs[bios])
        for p in plans[bios]:
            if p["members"] is None:
                continue
            blob = container_bytes(p["members"])
            containers.append({"bios": bios, "container": p["name"], "version": cfgs[bios]["bios"]["version"], "channel": ch,
                               "zips": [names[STABLE], names[UNSTABLE]] if ch == STABLE else [names[UNSTABLE]],
                               "system": p["system"], "path": p["name"],
                               "sha256": hashlib.sha256(blob).hexdigest(), "size": len(blob),
                               "members": [{"name": mn, "source": label, "swap16": sw, "sha256": hashlib.sha256(d).hexdigest(), "size": len(d)}
                                           for mn, label, d, sw in sorted(p["members"])]})
    if containers:
        out["containers"] = containers
    return out


def legal_text(root):
    """The README's `## Legal` section, so the zip and the repository say the same thing."""
    with open(os.path.join(root, "README.md"), encoding="utf-8") as f:
        m = re.search(r"^## Legal\n.*?(?=^## |\Z)", f.read(), re.M | re.S)
    if not m:
        raise ValueError("README.md has no `## Legal` section")
    return m.group(0).rstrip()


def readme_text(root, built, version, cfgs, plans=None, ch=STABLE):
    """A zip's how-to-use README, generated from bios.toml so the root names and versions live in one place. `ch` is the zip's channel:
    the unstable zip says plainly that its in-progress BIOSes are unfinished and lists each one's version."""
    rows, notes = [], []
    for bios in sorted(built):
        cfg = cfgs[bios]
        root_name, default = defaults(cfg, bios)
        extra = [(f, n) for f, n in root_files(cfg, bios) if f != default]
        title = cfg["bios"].get("title", bios)
        ver = cfg["bios"]["version"]
        variants = sorted(i["file"] for i in cfg.get("image", []))
        if root_name:
            rows.append(f"| {title} | {ver} | `{root_name}` | `{INNER}/{bios}/{default}` | " + ", ".join(f"`{v}`" for v in variants) + " |")
            rows += [f"| {title} ({f}) | {ver} | `{n}` | `{INNER}/{bios}/{f}` | |" for f, n in extra]
        else:
            note = cfg["bios"].get("root_note", "No file is placed at the root for this system.")
            for p in (plans or {}).get(bios, []):
                if p["members"] is not None:
                    note += f" `{p['name']}` is at the zip root ({', '.join('`' + mn + '`' for mn, _, _, _ in sorted(p['members']))})."
                else:
                    note += f" `{p['name']}` is not in this release: missing " + ", ".join(f"`{m}`" for m in p["missing"]) + "."
            notes.append(f"- **{title}** {ver}: {note} Images: " + ", ".join(f"`{INNER}/{bios}/{v}`" for v in variants) + ".")
    unstable = ch == UNSTABLE
    out = [f"# reliaBIOS {version}" + (" (unstable)" if unstable else ""), "",
           "Open replacement BIOSes for retro consoles, licensed under MPL-2.0. They work with any emulator.", ""]
    if unstable:
        wip = [b for b in sorted(built) if channel(cfgs[b]) == UNSTABLE]
        out += ["## Unstable: read this first", "",
                f"This zip holds every BIOS reliaBIOS builds, the released ones and the ones still in progress. The in-progress ones are **unfinished**: they may "
                f"not boot every game, may behave differently from the console's own BIOS, and may change from one release to the next. For everyday use, take "
                f"`{zip_names(version)[STABLE]}` instead: it holds only the released BIOSes.", "",
                "| BIOS | Version | Status |", "|---|---|---|"]
        out += [f"| {cfgs[b]['bios'].get('title', b)} | {cfgs[b]['bios']['version']} | {'in progress' if b in wip else 'released'} |" for b in sorted(built)]
        out += [""]
    out += ["## Use it", "", "Unzip into your emulator's BIOS or system folder.", ""]
    if rows:
        out += ["The default image for each system below is at the zip's root, under the file name emulators look for. To use another variant, copy it from the `reliabios/` folder over the default's name.", "",
                "| System | Version | File at the root | Default image | Variants in `reliabios/<bios>/` |", "|---|---|---|---|---|"] + rows + [""]
    if notes:
        out += ["## Systems with no file at the root", ""] + notes + [""]
    out += [f"Every variant is under `{INNER}/<bios>/`, with its `manifest.json`. Each BIOS has its own version (above); the number in the zip's name is the release's. "
            f"Check the download with `sha256sum -c {INNER}/SHA256SUMS` from the unzipped folder. Licence: `{INNER}/LICENSE` (MPL-2.0). Source: https://github.com/eternal-mu/bios (MPL-2.0 section 3.2).", "",
            f"The text and boot-screen glyphs in these images are converted from the Press Start 2P font, Copyright 2012 The Press Start 2P Project Authors, "
            f"under the SIL Open Font License 1.1 (`{INNER}/{FONT_LICENSE}`); that font data stays under the OFL.", ""]
    out += [legal_text(root), ""]
    return "\n".join(out)


FONT_LICENSE = "FONT-LICENSE.txt"   # the OFL text of the pixel font whose glyphs the images carry (OFL sections 2 and 5)
FONT_LICENSE_SRC = "branding/fonts/PressStart2P-OFL.txt"


def write_zip(root, built, companions, version, cfgs, bioses, ch, path):
    """Write one zip holding `bioses` (a sorted list of keys of `built`); returns its container plans {bios: plans}."""
    members = {}  # zip path -> source file path, or bytes
    plans = {}
    for bios in bioses:
        root_name, default = defaults(cfgs[bios], bios)
        images = sorted(f for f in os.listdir(built[bios]) if f.endswith(".bin"))
        if not images:
            raise ValueError(f"{bios}: build produced no images")
        if default and default not in images:
            raise ValueError(f"{bios}: default image {default} was not built")
        for img in images:
            members[f"{INNER}/{bios}/{img}"] = os.path.join(built[bios], img)
        for img, name in root_files(cfgs[bios], bios):
            if name in members or "/" in name or name == INNER:
                raise ValueError(f"{bios}: root_name {name!r} collides or is not a plain file name")
            if img not in images:
                raise ValueError(f"{bios}: image {img} (root_name {name!r}) was not built")
            members[name] = os.path.join(built[bios], img)
        plans[bios] = container_plan(bios, cfgs[bios], built[bios], companions.get(bios, {}))
        for p in plans[bios]:
            if p["members"] is None:
                continue
            if p["name"] in members:
                raise ValueError(f"{bios}: container {p['name']!r} collides with another root file")
            members[p["name"]] = container_bytes(p["members"])
        for doc in DOC_FILES:
            p = os.path.join(root, bios, doc)
            if not os.path.isfile(p):
                raise ValueError(f"{bios}: missing {doc}")
            members[f"{INNER}/{bios}/{doc}"] = p
    for top, src in (("LICENSE", "LICENSE"), ("CHANGELOG.md", "CHANGELOG.md"), (FONT_LICENSE, FONT_LICENSE_SRC)):
        p = os.path.join(root, src)
        if not os.path.isfile(p):
            raise ValueError(f"missing {src}")
        members[f"{INNER}/{top}"] = p
    members[f"{INNER}/README.md"] = readme_text(root, {b: built[b] for b in bioses}, version, cfgs, plans, ch).encode()

    def data(src):
        if isinstance(src, bytes):
            return src
        with open(src, "rb") as f:
            return f.read()

    sums = "".join(f"{hashlib.sha256(data(src)).hexdigest()}  {arc}\n" for arc, src in sorted(members.items()))
    members[f"{INNER}/SHA256SUMS"] = sums.encode()
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for arc, src in sorted(members.items()):
            info = zipfile.ZipInfo(arc, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, data(src))
    return plans


def layout(root, built, version, out, companions=None):
    """Lay out the release in `out`: reliabios-<version>.zip (released BIOSes only), reliabios-unstable-<version>.zip (every non-planned BIOS),
    SHA256SUMS (both zips) and release.json (always these 4). built: {bios: dir holding its freshly built *.bin}.
    companions: {bios: {id: file path}} (from resolve_companions). Returns the asset names."""
    if not SEMVER.match(version):
        raise ValueError(f"version must be MAJOR.MINOR.PATCH, got {version!r}")
    if not built:
        raise ValueError("no BIOS to release")
    cfgs = {b: load_cfg(root, b) for b in built}
    for bios in sorted(built):
        bios_version(bios, cfgs[bios])
    stable = sorted(b for b in built if channel(cfgs[b]) == STABLE)
    if not stable:
        raise ValueError("no BIOS has released = true: the stable zip would be empty")
    os.makedirs(out, exist_ok=True)
    names = zip_names(version)
    for ch, bioses in ((STABLE, stable), (UNSTABLE, sorted(built))):
        plans = write_zip(root, built, companions or {}, version, cfgs, bioses, ch, os.path.join(out, names[ch]))
    # `plans` is the unstable zip's (every BIOS), the superset release.json lists.
    with open(os.path.join(out, "SHA256SUMS"), "w") as f:
        f.write("".join(f"{sha256(os.path.join(out, names[ch]))}  {names[ch]}\n" for ch in (STABLE, UNSTABLE)))
    with open(os.path.join(out, "release.json"), "w") as f:
        json.dump(release_json(root, built, version, cfgs, plans), f, indent=2, sort_keys=True)
        f.write("\n")
    return [names[STABLE], names[UNSTABLE], "SHA256SUMS", "release.json"]


def build_all(root, tmp, include_unreleased=False):
    """Build every BIOS and its released companions (all of them with `include_unreleased`). Returns (built, companions)."""
    built, companions = {}, {}
    for bios in bios_dirs(root):
        o = os.path.join(tmp, bios)
        subprocess.run([os.path.join(root, bios, "build.sh"), o], check=True, stdout=subprocess.DEVNULL)
        built[bios] = o
        companions[bios] = resolve_companions(root, bios, load_cfg(root, bios), o, tmp, include_unreleased)
    return built, companions


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("notes")
    n.add_argument("changelog")
    n.add_argument("version")
    p = sub.add_parser("promote")
    p.add_argument("changelog")
    p.add_argument("version")
    p.add_argument("date")
    d = sub.add_parser("dist")
    d.add_argument("version")
    d.add_argument("--out", default="dist")
    d.add_argument("--root", default=".")
    d.add_argument("--include-unreleased", action="store_true",
                   help="also build companions marked released = false (a preview: the emulator boot checks test the drop-in before it ships)")
    v = sub.add_parser("versions")
    v.add_argument("action", choices=["check", "update"])
    v.add_argument("--bios")
    v.add_argument("--root", default=".")
    t = sub.add_parser("bios-tags")
    t.add_argument("--root", default=".")
    a = ap.parse_args(argv)
    if a.cmd == "versions":
        root = os.path.abspath(a.root)
        try:
            if a.action == "update":
                entries = update_lock(root)
                print("\n".join(f"{b} {e['version']}" for b, e in sorted(entries.items())))
                return 0
            bad = version_problems(root, a.bios)
        except ValueError as e:
            print(e, file=sys.stderr)
            return 1
        if bad:
            print("\n".join(bad), file=sys.stderr)
            return 1
        print("versions: ok")
        return 0
    if a.cmd == "bios-tags":
        try:
            print("\n".join(bios_tags(os.path.abspath(a.root))))
        except ValueError as e:
            print(e, file=sys.stderr)
            return 1
        return 0
    if a.cmd == "notes":
        body = section(open(a.changelog).read(), a.version)
        if not body or not body.strip():
            print(f"CHANGELOG has no non-empty section for {a.version}", file=sys.stderr)
            return 1
        print(body)
    elif a.cmd == "promote":
        try:
            new = promote(open(a.changelog).read(), a.version, a.date)
        except ValueError as e:
            print(e, file=sys.stderr)
            return 1
        open(a.changelog, "w").write(new)
    else:
        import tempfile
        root = os.path.abspath(a.root)
        with tempfile.TemporaryDirectory() as tmp:
            try:
                built, companions = build_all(root, tmp, a.include_unreleased)
                assets = layout(root, built, a.version, a.out, companions)
            except ValueError as e:
                print(e, file=sys.stderr)
                return 1
        print("\n".join(assets))
    return 0


if __name__ == "__main__":
    sys.exit(main())
