#!/usr/bin/env bash
# SPDX-License-Identifier: MPL-2.0
# Builds prebuilt/colecovision.bin (8 KiB, loaded at $0000) from bios.S with GNU binutils for the Z80 (z80-unknown-coff), through the
# shared build/z80.mk (flags) and build/toolchains.sh (finds the tools; BINUTILS_PREFIX overrides). Also leaves colecovision.elf (COFF, for
# nm) beside the image when KEEP_ELF=<dir> is set, for tools/romfix pin-check.
# Usage: build.sh [outdir]   (default: prebuilt/ next to this script).
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="$(cd "$here/.." && pwd)"
pre="$("$root/build/toolchains.sh" z80)"
out="${1:-$here/prebuilt}"
mkdir -p "$out"
tmp="$(mktemp -d)"
trap 'find "${tmp:?}" -mindepth 1 -delete; rmdir "$tmp"' EXIT
name=colecovision
# The boot screen's brand data (character block, mark, wordmark, Grow timing) is generated into the temp dir from branding/ at every build: never committed.
mkdir -p "$tmp/gen"
python3 -I "$here/gen_boot.py" inc "$tmp/gen/boot_data.inc"
python3 -I "$root/branding/jingles/src/export.py" coleco "$tmp/gen/jingle.inc"   # the boot jingle (jingle.S), from branding/jingles/, never committed
make -s -f "$root/build/z80.mk" PREFIX="$pre" NAME="$name" SRC="$here/bios.S" LDS="$here/bios.ld" OUT="$tmp" INC="$here -I $tmp/gen" DEFS="${DEFS:-}"
cp "$tmp/$name.bin" "$out/$name.bin"
[ -z "${KEEP_ELF:-}" ] || { mkdir -p "$KEEP_ELF"; cp "$tmp/$name.elf" "$KEEP_ELF/$name.elf"; }
[ "$(wc -c <"$out/$name.bin" | tr -d " ")" = 8192 ] || { echo "$name.bin is not 8 KiB" >&2; exit 1; }
ls -l "$out"/*.bin
