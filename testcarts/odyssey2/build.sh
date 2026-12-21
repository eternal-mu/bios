#!/usr/bin/env bash
# SPDX-License-Identifier: MPL-2.0
# Builds prebuilt/odyssey2-calltest.bin (the cartridge starts the machine itself: it calls `init`) and odyssey2-calltest-select.bin (it jumps to `selectgame`
# first and needs a key). 1 KiB each, loaded at 0400h. Same 8048 assembler as odyssey2/build.sh. KEEP_ELF=<dir> keeps the label list of the direct build
# (calltest.noi). Usage: build.sh [outdir]
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="$(cd "$here/../.." && pwd)"
pre="$("$root/build/toolchains.sh" 8048)"
out="${1:-$here/prebuilt}"
mkdir -p "$out"
tmp="$(mktemp -d)"
trap 'find "${tmp:?}" -mindepth 1 -delete; rmdir "$tmp"' EXIT
for v in 0 1; do
  name=odyssey2-calltest; [ "$v" = 1 ] && name=odyssey2-calltest-select
  mkdir -p "$tmp/src$v" "$tmp/out"
  cp "$here/calltest.a48" "$tmp/src$v/"
  make -s -f "$root/build/8048.mk" PREFIX="$pre" NAME="$name" SRC="$tmp/src$v/calltest.a48" OUT="$tmp/out" FROM=1024 SIZE=1024 DEFS="-D SELECT=$v"
  cp "$tmp/out/$name.bin" "$out/$name.bin"
  [ "$(wc -c <"$out/$name.bin" | tr -d " ")" = 1024 ] || { echo "$name.bin is not 1 KiB" >&2; exit 1; }
  [ "$v" = 0 ] && [ -n "${KEEP_ELF:-}" ] && { mkdir -p "$KEEP_ELF"; cp "$tmp/src$v/calltest.noi" "$KEEP_ELF/calltest.noi"; }
done
ls -l "$out"/*.bin
