#!/usr/bin/env bash
# SPDX-License-Identifier: MPL-2.0
# Builds prebuilt/lynxboot.bin (512 bytes, installed as lynxboot.img) from boot.s with cc65 (ca65 + ld65) through the shared
# build/6502.mk and build/toolchains.sh (finds the tools; BINUTILS_PREFIX overrides). KEEP_ELF=<dir> keeps the .lbl label file and .map
# beside the image (there is no ELF; the name is kept so check.sh and repro.sh call every build.sh alike).
# Usage: build.sh [outdir]   (default: prebuilt/ next to this script). The committed prebuilt image needs no toolchain.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="$(cd "$here/.." && pwd)"
pre="$("$root/build/toolchains.sh" 6502)"
out="${1:-$here/prebuilt}"
[ -f "$here/boot.s" ] || { echo "lynx: no boot.s" >&2; exit 1; }
mkdir -p "$out"
tmp="$(mktemp -d)"
trap 'find "${tmp:?}" -mindepth 1 -delete; rmdir "$tmp"' EXIT
make -s -f "$root/build/6502.mk" PREFIX="$pre" NAME=lynxboot SRC="$here/boot.s" CFG="$here/lynx.cfg" OUT="$tmp" INC="$here"
[ "$(wc -c <"$tmp/lynxboot.bin" | tr -d " ")" = 512 ] || { echo "lynxboot.bin is not 512 bytes" >&2; exit 1; }
cp "$tmp/lynxboot.bin" "$out/lynxboot.bin"
[ -z "${KEEP_ELF:-}" ] || { mkdir -p "$KEEP_ELF"; cp "$tmp/lynxboot.lbl" "$tmp/lynxboot.map" "$KEEP_ELF/"; }
ls -l "$out/lynxboot.bin"
