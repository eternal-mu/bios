#!/usr/bin/env bash
# SPDX-License-Identifier: MPL-2.0
# Builds prebuilt/exec.bin (the Executive ROM: 4096 words at $1000, 8192 bytes, big-endian 16-bit words with 10 bits used) from exec.s with the Macroassembler AS (asl + p2bin) through
# build/cp1610.mk and build/toolchains.sh cp1610 (finds the tools; build/install-asl.sh installs them), and prebuilt/grom.bin (the graphics ROM, 2048 bytes: 256 8x8 tiles, one byte a row).
# The graphics ROM is generated at every build by intv/gen_grom.py from the brand's pixel font (branding/); the boot animation's data comes from intv/gen_boot.py into the temp dir. KEEP_ELF=<dir> keeps the label list (exec.noi, NoICE format) for
# tools/romfix pin-check; there is no ELF for this arch, the name is kept so check.sh and repro.sh call every build.sh alike. The sources are built from a temp copy because asl writes the label file next to its source.
# Usage: build.sh [outdir]   (default: prebuilt/ next to this script). The committed prebuilt images need no toolchain.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="$(cd "$here/.." && pwd)"
pre="$("$root/build/toolchains.sh" cp1610)"
out="${1:-$here/prebuilt}"
mkdir -p "$out"
tmp="$(mktemp -d)"
trap 'find "${tmp:?}" -mindepth 1 -delete; rmdir "$tmp"' EXIT
mkdir -p "$tmp/src" "$tmp/out"
cp "$here"/*.s "$tmp/src/"
cp "$here"/*.inc "$tmp/src/" 2>/dev/null || true
# The boot animation's data and the graphics ROM are generated from branding/ at every build: never committed.
python3 -I "$here/gen_boot.py" inc "$tmp/src/boot_data.inc"
python3 -I "$here/gen_grom.py" "$tmp/out/grom.bin"
make -s -f "$root/build/cp1610.mk" PREFIX="$pre" NAME=exec SRC="$tmp/src/exec.s" OUT="$tmp/out" FROM=0x1000 WORDS=4096 INC="$tmp/src" DEFS="${DEFS:-}"
[ "$(wc -c <"$tmp/out/exec.bin" | tr -d " ")" = 8192 ] || { echo "exec.bin is not 8192 bytes" >&2; exit 1; }
# Every word is a 10-bit decle: a word over $03FF means a stray 16-bit value in the source (asl accepts one without a warning).
python3 -I - "$tmp/out/exec.bin" <<'PY'
import struct, sys
data = open(sys.argv[1], "rb").read()
bad = [i for i, w in enumerate(struct.unpack(">4096H", data)) if w > 0x3FF]
if bad:
    sys.exit("exec.bin: %d word(s) over $03FF, first at $%04X" % (len(bad), 0x1000 + bad[0]))
PY
cp "$tmp/out/exec.bin" "$out/exec.bin"
[ "$(wc -c <"$tmp/out/grom.bin" | tr -d " ")" = 2048 ] || { echo "grom.bin is not 2048 bytes" >&2; exit 1; }
cp "$tmp/out/grom.bin" "$out/grom.bin"
[ -z "${KEEP_ELF:-}" ] || { mkdir -p "$KEEP_ELF"; cp "$tmp/src/exec.noi" "$KEEP_ELF/exec.noi"; }
ls -l "$out/exec.bin" "$out/grom.bin"
