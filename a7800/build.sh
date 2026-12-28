#!/usr/bin/env bash
# SPDX-License-Identifier: MPL-2.0
# Builds prebuilt/a7800-ntsc.bin (4096 bytes, installed as "7800 BIOS (U).rom", loaded at $F000) and prebuilt/a7800-pal.bin (16384 bytes, "7800 BIOS (E).rom", loaded at $C000)
# from one source with cc65 (ca65 + ld65) through the shared build/6502.mk (CPU=6502: the console's NMOS 6502, no 65C02 opcodes) and build/toolchains.sh (finds the tools; BINUTILS_PREFIX overrides).
# a PAL build defines PAL=1. boot/gen_boot.py (stdlib only) writes boot_data.inc for the region into the temp dir at every build, from branding/: never committed.
# KEEP_ELF=<dir> keeps the .lbl label files (tools/romfix pin-check) and .map beside the images (there is no ELF; the name is kept so check.sh and repro.sh call every build.sh alike).
# Usage: build.sh [outdir]   (default: prebuilt/ next to this script). The committed prebuilt images need no toolchain.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="$(cd "$here/.." && pwd)"
pre="$("$root/build/toolchains.sh" 6502)"
out="${1:-$here/prebuilt}"
src="$here/bios.s"
mkdir -p "$out"
tmp="$(mktemp -d)"
trap 'find "${tmp:?}" -mindepth 1 -delete; rmdir "$tmp"' EXIT
build() {   # region name, defs: the 16 KiB image of that region in $tmp/<name>
  mkdir -p "$tmp/$1"
  python3 -I "$here/boot/gen_boot.py" "$1" "$tmp/$1/boot_data.inc"
  [ "$1" = pal ] || python3 -I "$root/branding/jingles/src/export.py" a7800 "$tmp/$1/jingle_data.inc"   # the boot jingle: NTSC only, PAL shows no picture
  make -s -f "$root/build/6502.mk" PREFIX="$pre" CPU=6502 NAME="a7800-$1" SRC="$src" CFG="$here/a7800.cfg" OUT="$tmp/$1" INC="$tmp/$1" DEFS="$2"
  [ "$(wc -c <"$tmp/$1/a7800-$1.bin" | tr -d " ")" = 16384 ] || { echo "a7800-$1 is not 16384 bytes" >&2; exit 1; }
}
build pal "-D PAL=1"
build ntsc ""
tail -c 4096 "$tmp/ntsc/a7800-ntsc.bin" > "$out/a7800-ntsc.bin"   # the NTSC image is the top 4 KiB of the same layout
cp "$tmp/pal/a7800-pal.bin" "$out/a7800-pal.bin"
[ -z "${KEEP_ELF:-}" ] || { mkdir -p "$KEEP_ELF"; for r in ntsc pal; do cp "$tmp/$r/a7800-$r.lbl" "$tmp/$r/a7800-$r.map" "$KEEP_ELF/"; done; }
ls -l "$out/a7800-ntsc.bin" "$out/a7800-pal.bin"
