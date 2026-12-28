#!/usr/bin/env bash
# SPDX-License-Identifier: MPL-2.0
# Builds prebuilt/disksys.bin (8192 bytes, installed as disksys.rom, loaded at $E000) from bios.s with cc65 (ca65 + ld65) through the shared
# build/6502.mk (CPU=6502: the RP2A03 is an NMOS 6502, no 65C02 opcodes, no decimal mode) and build/toolchains.sh (finds the tools; BINUTILS_PREFIX overrides).
# gen_layout.py (stdlib only) writes the ld65 config from fds.cfg and pins.toml, so each pinned address is written once.
# The boot screen's data (frames, wordmark and mark tiles, timings) is generated into the temp dir from branding/ at every build by boot/gen_boot.py;
# never committed (CONTRIBUTING.md "Boot visuals").
# KEEP_ELF=<dir> keeps the .lbl label file (tools/romfix pin-check) and .map beside the image (there is no ELF; the name is kept so check.sh and repro.sh call every build.sh alike).
# Usage: build.sh [outdir]   (default: prebuilt/ next to this script). The committed prebuilt image needs no toolchain.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="$(cd "$here/.." && pwd)"
pre="$("$root/build/toolchains.sh" 6502)"
out="${1:-$here/prebuilt}"
mkdir -p "$out"
tmp="$(mktemp -d)"
trap 'find "${tmp:?}" -mindepth 1 -delete; rmdir "$tmp"' EXIT
python3 -I "$here/gen_layout.py" "$here/fds.cfg" "$here/pins.toml" "$tmp/fds.cfg"
if [ -f "$here/boot/gen_boot.py" ]; then python3 -I "$here/boot/gen_boot.py" "$tmp/boot_data.inc"; fi
python3 -I "$root/branding/jingles/src/export.py" fds "$tmp/jingle_data.inc"
make -s -f "$root/build/6502.mk" PREFIX="$pre" CPU=6502 NAME=disksys SRC="$here/bios.s" CFG="$tmp/fds.cfg" OUT="$tmp" INC="$tmp"
[ "$(wc -c <"$tmp/disksys.bin" | tr -d " ")" = 8192 ] || { echo "disksys.bin is not 8192 bytes" >&2; exit 1; }
cp "$tmp/disksys.bin" "$out/disksys.bin"
[ -z "${KEEP_ELF:-}" ] || { mkdir -p "$KEEP_ELF"; cp "$tmp/disksys.lbl" "$tmp/disksys.map" "$KEEP_ELF/"; }
ls -l "$out/disksys.bin"
