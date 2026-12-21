#!/usr/bin/env bash
# SPDX-License-Identifier: MPL-2.0
# Writes 000-lo.lo (131072 bytes, the Neo Geo sprite zoom table) from gen.py.
# Called by tools/release/release.py with the output dir. Usage: build.sh [outdir]   (default: ./out next to this script)
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
out="${1:-$here/out}"
mkdir -p "$out"
python3 -I "$here/gen.py" "$out/000-lo.lo"
[ "$(wc -c <"$out/000-lo.lo" | tr -d " ")" = 131072 ] || { echo "000-lo.lo is not 128 KiB" >&2; exit 1; }
