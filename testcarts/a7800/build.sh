#!/usr/bin/env bash
# SPDX-License-Identifier: MPL-2.0
# Builds the 7800 test carts into prebuilt/ (.a78 files: a 128-byte header then the ROM) with ca65 and ld65 through the shared build/6502.mk
# (CPU=6502: the console's NMOS 6502); the two empty carts are data and come from a7800cart.py. Usage: build.sh [outdir]   (default: prebuilt/ next to this script)
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="$(cd "$here/../.." && pwd)"
pre="$("$root/build/toolchains.sh" 6502)"
out="${1:-$here/prebuilt}"
mkdir -p "$out"
tmp="$(mktemp -d)"
trap 'find "${tmp:?}" -mindepth 1 -delete; rmdir "$tmp"' EXIT
build() {   # name, source, cfg, defs, size
  mkdir -p "$tmp/$1"
  make -s -f "$root/build/6502.mk" PREFIX="$pre" CPU=6502 NAME="$1" SRC="$here/$2" CFG="$here/$3" OUT="$tmp/$1" INC="$here" DEFS="$4"
  [ "$(wc -c <"$tmp/$1/$1.bin" | tr -d " ")" = "$5" ] || { echo "$1.a78 is not $5 bytes" >&2; exit 1; }
  cp "$tmp/$1/$1.bin" "$out/$1.a78"
}
build handoff handoff.s cart.cfg "" 16512
build handoff-pal handoff.s cart.cfg "-D PAL=1" 16512
build phase phase.s cart.cfg "" 16512
build phase-pal phase.s cart.cfg "-D PAL=1" 16512
build fallback2600 fallback2600.s cart2600.cfg "" 4224
python3 -I "$here/a7800cart.py" build "$out" >/dev/null   # empty-ff.a78 and empty-00.a78: data carts, no assembler
ls -l "$out"/*.a78
