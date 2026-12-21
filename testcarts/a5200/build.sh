#!/usr/bin/env bash
# SPDX-License-Identifier: MPL-2.0
# Builds the 5200 test carts into prebuilt/ (16 KiB raw images, one per variant of vectors.s) with ca65 and ld65 through the shared build/6502.mk
# (CPU=6502: the console's NMOS 6502). Usage: build.sh [outdir]   (default: prebuilt/ next to this script)
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="$(cd "$here/../.." && pwd)"
pre="$("$root/build/toolchains.sh" 6502)"
out="${1:-$here/prebuilt}"
mkdir -p "$out"
tmp="$(mktemp -d)"
trap 'find "${tmp:?}" -mindepth 1 -delete; rmdir "$tmp"' EXIT
build() {   # name, defs
  mkdir -p "$tmp/$1"
  make -s -f "$root/build/6502.mk" PREFIX="$pre" CPU=6502 NAME="$1" SRC="$here/vectors.s" CFG="$here/cart.cfg" OUT="$tmp/$1" INC="$here" DEFS="$2"
  [ "$(wc -c <"$tmp/$1/$1.bin" | tr -d " ")" = 16384 ] || { echo "$1.a52 is not 16 KiB" >&2; exit 1; }
  cp "$tmp/$1/$1.bin" "$out/$1.a52"
}
build vectors ""
build vectors-sysvbl "-D CHAIN_SYSVBL=1"
build vectors-nmi "-D NOIRQ=1"
build diag "-D DIAG=1"
build diag-minimal "-D DIAG=1 -D MINIMAL=1"
buildp() {   # name, define: the probe carts (probe.s)
  mkdir -p "$tmp/$1"
  make -s -f "$root/build/6502.mk" PREFIX="$pre" CPU=6502 NAME="$1" SRC="$here/probe.s" CFG="$here/cart.cfg" OUT="$tmp/$1" INC="$here" DEFS="-D $2=1"
  [ "$(wc -c <"$tmp/$1/$1.bin" | tr -d " ")" = 16384 ] || { echo "$1.a52 is not 16 KiB" >&2; exit 1; }
  cp "$tmp/$1/$1.bin" "$out/$1.a52"
}
buildp vbi-shadow VBI_SHADOW
buildp vbi-attract VBI_ATTRACT
buildp vbi-exits VBI_EXITS
buildp dli-osdli DLI_OSDLI
buildp dli-custom DLI_CUSTOM
buildp irq-timers IRQ_TIMERS
buildp irq-other IRQ_OTHER
buildp keys KEYS
buildp pots POTS
ls -l "$out"/*.a52
