#!/usr/bin/env bash
# SPDX-License-Identifier: MPL-2.0
# Prints the apt packages every BIOS in this repo needs, one per line (one per distinct arch and extra_arch in */bios.toml).
# With BIOS dir arguments, only those BIOSes. CI: sudo apt-get install -y $(build/ci-deps.sh)
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"
if [ "$#" -gt 0 ]; then tomls=(); for d in "$@"; do tomls+=("${d%/}/bios.toml"); done; else tomls=(*/bios.toml); fi
for t in "${tomls[@]}"; do
  [ -e "$t" ] || continue
  python3 -I -c 'import sys,tomllib;b=tomllib.load(open(sys.argv[1],"rb"))["bios"];print("\n".join([b["arch"], *b.get("extra_arch", [])]))' "$t"
done | sort -u | while read -r arch; do build/toolchains.sh "$arch" --package; done | sort -u
