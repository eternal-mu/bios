# SPDX-License-Identifier: MPL-2.0
"""README status table versions come from CHANGELOG.md (the one source).

For each BIOS row (first cell `<sys>/`), the Version cell becomes the highest `### <sys> x.y.z` heading in CHANGELOG.md.
A row whose system has no heading is left alone with a warning. Other cells are never touched.

  readme_versions.py            rewrite README.md
  readme_versions.py --check    exit 1 if README.md differs (nothing written)
  --changelog FILE --readme FILE  override the default paths (repo root)
"""
import os
import re
import sys

HEAD = re.compile(r"^### ([a-z0-9_]+) (\d+)\.(\d+)\.(\d+)\s*$")
ROW = re.compile(r"^\| `([a-z0-9_]+)/` \|")
VERSION_COL = 4  # cells: BIOS, System, CPU, Image, Version, ...


def newest_versions(text):
    best = {}
    for line in text.split("\n"):
        m = HEAD.match(line.rstrip("\r"))
        if m:
            v = tuple(int(x) for x in m.groups()[1:])
            if m.group(1) not in best or v > best[m.group(1)]:
                best[m.group(1)] = v
    return {k: ".".join(map(str, v)) for k, v in best.items()}


def sync(readme, versions):
    out, warns = [], []
    in_table = False
    for line in readme.split("\n"):
        if line.startswith("|"):
            in_table = in_table or line.startswith("| BIOS |")
        else:
            in_table = False
        m = ROW.match(line) if in_table else None
        if m and len(line.split("|")) > VERSION_COL + 3:
            sysname = m.group(1)
            if sysname not in versions:
                warns.append(f"{sysname}: no `### {sysname} x.y.z` heading in CHANGELOG.md, row left alone")
            else:
                cells = line.split("|")  # leading "" then cells
                cells[VERSION_COL + 1] = f" {versions[sysname]} "
                line = "|".join(cells)
        out.append(line)
    return "\n".join(out), warns


def main(argv):
    args = argv[1:]
    check = "--check" in args
    def opt(name, default):
        return args[args.index(name) + 1] if name in args else default
    root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
    cpath = opt("--changelog", os.path.join(root, "CHANGELOG.md"))
    rpath = opt("--readme", os.path.join(root, "README.md"))
    with open(cpath, encoding="utf-8") as f:
        versions = newest_versions(f.read())
    with open(rpath, encoding="utf-8") as f:
        old = f.read()
    new, warns = sync(old, versions)
    for w in warns:
        print(f"readme_versions: warning: {w}", file=sys.stderr)
    if new == old:
        return 0
    if check:
        print("readme_versions: README.md versions differ from CHANGELOG.md; run tools/readme_versions.py", file=sys.stderr)
        return 1
    with open(rpath, "w", encoding="utf-8") as f:
        f.write(new)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
