#!/usr/bin/env bash
# SPDX-License-Identifier: MPL-2.0
# Builds the FDS test disks into prebuilt/ (`.fds`, 16-byte header plus 65,500-byte sides) with ca65 and ld65 (CPU 6502: the console's RP2A03), then
# mkdisks.py. Usage: build.sh [outdir]   (default: prebuilt/ next to this script). No BIOS, game or console maker's asset is read or contained.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="$(cd "$here/../.." && pwd)"
pre="$("$root/build/toolchains.sh" 6502)"
out="${1:-$here/prebuilt}"
mkdir -p "$out"
tmp="$(mktemp -d)"
trap 'find "${tmp:?}" -mindepth 1 -delete; rmdir "$tmp"' EXIT
export SOURCE_DATE_EPOCH=0 TZ=UTC LC_ALL=C
python3 -I "$here/mkdisks.py" gen "$tmp" >"$tmp/variants.txt"
while read -r name program defs; do
  w="$tmp/$name"
  mkdir -p "$w"
  args=()
  for kv in $defs; do args+=(-D "$kv"); done
  if [ "$program" = probe ]; then cfg="$here/probe.cfg"; else cfg="$here/disk.cfg"; fi
  "${pre}ca65" --cpu 6502 -I "$tmp" -I "$here" ${args[@]+"${args[@]}"} -o "$w/$program.o" "$here/$program.s"
  ( cd "$w" && "${pre}ld65" -C "$cfg" -m "$w/$program.map" -o "$w/$program.out" "$w/$program.o" )
done <"$tmp/variants.txt"
python3 -I "$here/mkdisks.py" build "$tmp" "$out"
ls -l "$out"/*.fds
