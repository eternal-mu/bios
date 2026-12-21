#!/usr/bin/env bash
# SPDX-License-Identifier: MPL-2.0
# Builds prebuilt/5200.bin (2048 bytes, installed as 5200.rom, loaded at $F800) from bios.s with cc65 (ca65 + ld65) through the shared
# build/6502.mk (CPU=6502: the console's NMOS 6502, no 65C02 opcodes) and build/toolchains.sh (finds the tools; BINUTILS_PREFIX overrides).
# boot/gen_boot.py (stdlib only) writes boot_data.inc from branding/options/src/make_options.py: the animation beats, palette and glyphs.
# KEEP_ELF=<dir> keeps the .lbl label file (tools/romfix pin-check) and .map beside the image (there is no ELF; the name is kept so check.sh and repro.sh call every build.sh alike).
# Usage: build.sh [outdir]   (default: prebuilt/ next to this script). The committed prebuilt image needs no toolchain.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="$(cd "$here/.." && pwd)"
pre="$("$root/build/toolchains.sh" 6502)"
out="${1:-$here/prebuilt}"
[ -f "$here/bios.s" ] || { echo "a5200: no bios.s" >&2; exit 1; }
mkdir -p "$out"
tmp="$(mktemp -d)"
trap 'find "${tmp:?}" -mindepth 1 -delete; rmdir "$tmp"' EXIT
python3 -I "$here/boot/gen_boot.py" "$tmp/boot_data.inc"
make -s -f "$root/build/6502.mk" PREFIX="$pre" CPU=6502 NAME=5200 SRC="$here/bios.s" CFG="$here/a5200.cfg" OUT="$tmp" INC="$tmp"
[ "$(wc -c <"$tmp/5200.bin" | tr -d " ")" = 2048 ] || { echo "5200.bin is not 2048 bytes" >&2; exit 1; }
cp "$tmp/5200.bin" "$out/5200.bin"
[ -z "${KEEP_ELF:-}" ] || { mkdir -p "$KEEP_ELF"; cp "$tmp/5200.lbl" "$tmp/5200.map" "$KEEP_ELF/"; }
ls -l "$out/5200.bin"
