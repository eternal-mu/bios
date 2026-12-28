#!/usr/bin/env bash
# SPDX-License-Identifier: MPL-2.0
# Builds sm1.sm1 (131072 bytes: the Z80 code area from sm1.S, padded with $FF) with GNU binutils for the Z80 (z80-unknown-coff), through the
# shared build/z80.mk and build/toolchains.sh (BINUTILS_PREFIX overrides). KEEP_ELF=<dir> also keeps sm1.elf for nm.
# neogeo/build.sh calls this and publishes the result as prebuilt/sm1.bin, which ./check.sh gates (build, built == prebuilt, repro, manifest).
# Self-contained on purpose: build/repro.sh copies only the BIOS dir, build/ and the branding files it lists, so nothing here may reach into tools/.
# Usage: build.sh [outdir]   (default: ./out next to this script; nothing is written under prebuilt/).
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="$(cd "$here/../.." && pwd)"
pre="$("$root/build/toolchains.sh" z80)"
out="${1:-$here/out}"
mkdir -p "$out"
tmp="$(mktemp -d)"
trap 'find "${tmp:?}" -mindepth 1 -delete; rmdir "$tmp"' EXIT
python3 -I "$root/branding/jingles/src/export.py" ym2610 "$tmp/jingle.inc"   # the boot jingle ($07), from branding/jingles/, never committed
make -s -f "$root/build/z80.mk" PREFIX="$pre" NAME=sm1 SRC="$here/sm1.S" LDS="$here/sm1.ld" OUT="$tmp" INC="$tmp" DEFS="${DEFS:-}"
python3 -I - "$tmp/sm1.bin" "$out/sm1.sm1" <<'PY'
import sys
d = open(sys.argv[1], "rb").read()
if len(d) > 0x8000:
    sys.exit("sm1 code does not fit the static $0000-$7FFF area")
open(sys.argv[2], "wb").write(d + b"\xff" * (131072 - len(d)))
PY
[ -z "${KEEP_ELF:-}" ] || { mkdir -p "$KEEP_ELF"; cp "$tmp/sm1.elf" "$KEEP_ELF/sm1.elf"; }
[ "$(wc -c <"$out/sm1.sm1" | tr -d " ")" = 131072 ] || { echo "sm1.sm1 is not 128 KiB" >&2; exit 1; }
# Vector check: the image must carry code at $0000, $0038 and $0066 (di, an IRQ handler, the NMI handler); this only checks the file is not blank there.
python3 -I - "$out/sm1.sm1" <<'PY'
import sys
d = open(sys.argv[1], "rb").read()
for a in (0x00, 0x38, 0x66):
    if d[a] == 0xFF:
        sys.exit(f"sm1.sm1 has no code at ${a:04X}")
PY
ls -l "$out/sm1.sm1"
