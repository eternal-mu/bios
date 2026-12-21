#!/usr/bin/env bash
# SPDX-License-Identifier: MPL-2.0
# Builds prebuilt/coleco-calltest.rom (BIOS starts the game at once: header 55 AA) and coleco-calltest-title.rom (header AA 55: the BIOS
# shows its title screen first). 8 KiB each. Same Z80 binutils as coleco/build.sh. Usage: build.sh [outdir]
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="$(cd "$here/../.." && pwd)"
pre="$("$root/build/toolchains.sh" z80)"
out="${1:-$here/prebuilt}"
mkdir -p "$out"
tmp="$(mktemp -d)"
trap 'find "${tmp:?}" -mindepth 1 -delete; rmdir "$tmp"' EXIT
for v in 0 1; do
  name=coleco-calltest; [ "$v" = 1 ] && name=coleco-calltest-title
  make -s -f "$root/build/z80.mk" PREFIX="$pre" NAME="$name" SRC="$here/calltest.S" LDS="$here/cart.ld" OUT="$tmp" DEFS="--defsym TITLE=$v --defsym MARKER_PORT=${MARKER_PORT:-32}"
  cp "$tmp/$name.bin" "$out/$name.rom"
  [ "$(wc -c <"$out/$name.rom" | tr -d " ")" = 8192 ] || { echo "$name.rom is not 8 KiB" >&2; exit 1; }
done
ls -l "$out"/*.rom
