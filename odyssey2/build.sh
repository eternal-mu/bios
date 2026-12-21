#!/usr/bin/env bash
# SPDX-License-Identifier: MPL-2.0
# Builds prebuilt/o2rom.bin (1024 bytes: the internal ROM of the 8048, loaded as o2rom.bin by the O2EM core) from bios.a48 with the Macroassembler AS
# (asl + p2bin) through build/8048.mk and build/toolchains.sh 8048 (finds the tools; build/install-asl.sh installs them). KEEP_ELF=<dir> keeps the label
# list (o2rom.noi, NoICE format) for tools/romfix pin-check; there is no ELF for this arch, the name is kept so check.sh and repro.sh call every build.sh alike.
# The sources are built from a temp copy because asl writes the label file next to its source.
# Usage: build.sh [outdir]   (default: prebuilt/ next to this script). The committed prebuilt image needs no toolchain.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="$(cd "$here/.." && pwd)"
pre="$("$root/build/toolchains.sh" 8048)"
out="${1:-$here/prebuilt}"
mkdir -p "$out"
tmp="$(mktemp -d)"
trap 'find "${tmp:?}" -mindepth 1 -delete; rmdir "$tmp"' EXIT
mkdir -p "$tmp/src" "$tmp/out"
cp "$here"/*.a48 "$tmp/src/"
cp "$here"/*.inc "$tmp/src/" 2>/dev/null || true
name=o2rom
make -s -f "$root/build/8048.mk" PREFIX="$pre" NAME="$name" SRC="$tmp/src/bios.a48" OUT="$tmp/out" SIZE=1024 INC="$tmp/src" DEFS="${DEFS:-}"
[ "$(wc -c <"$tmp/out/$name.bin" | tr -d " ")" = 1024 ] || { echo "$name.bin is not 1024 bytes" >&2; exit 1; }
cp "$tmp/out/$name.bin" "$out/$name.bin"
[ -z "${KEEP_ELF:-}" ] || { mkdir -p "$KEEP_ELF"; cp "$tmp/src/bios.noi" "$KEEP_ELF/$name.noi"; }
ls -l "$out/$name.bin"
