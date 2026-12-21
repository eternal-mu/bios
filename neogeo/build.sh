#!/usr/bin/env bash
# SPDX-License-Identifier: MPL-2.0
# Builds prebuilt/{mvs,aes}[-us|-jp|-as].bin (128 KiB each) from bios.S with GNU binutils for m68k, through the shared
# build/m68k.mk (flags) and build/toolchains.sh (finds the tools; BINUTILS_PREFIX overrides). Also leaves <name>.elf beside each
# image when KEEP_ELF=<dir> is set, for tools/romfix pin-check.
# Also builds prebuilt/sm1.bin (the open Z80 system BIOS, from sm1/) and prebuilt/sfix.bin (the open fix ROM) with sfix/gen_sfix.py. The eye-catcher data (eyecatch_data.inc) is generated here, into the temp dir, from branding/options/src/brand_core.py at every build
# (the brand's font, kerning, bars and timing): never committed, so a brand change reaches the images on the next build.
# Usage: build.sh [outdir]   (default: prebuilt/ next to this script). The committed prebuilt images need no toolchain.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="$(cd "$here/.." && pwd)"
pre="$("$root/build/toolchains.sh" m68k)"
out="${1:-$here/prebuilt}"
mkdir -p "$out"
tmp="$(mktemp -d)"
trap 'find "${tmp:?}" -mindepth 1 -delete; rmdir "$tmp"' EXIT
mkdir -p "$tmp/gen"
python3 -I "$here/sfix/gen_sfix.py" inc "$tmp/gen/eyecatch_data.inc"
python3 -I "$here/sfix/gen_sfix.py" sfix "$out/sfix.bin"
[ "$(wc -c <"$out/sfix.bin" | tr -d " ")" = 131072 ] || { echo "sfix.bin is not 128 KiB" >&2; exit 1; }
# The Z80 system BIOS (sm1/): sm1/build.sh writes sm1.sm1 (the file name emulators load); it is published here as prebuilt/sm1.bin.
# Its ELF is not kept for pin-check (pins.toml covers the 68000 call table only).
env -u KEEP_ELF "$here/sm1/build.sh" "$tmp/sm1" >/dev/null
cp "$tmp/sm1/sm1.sm1" "$out/sm1.bin"
[ "$(wc -c <"$out/sm1.bin" | tr -d " ")" = 131072 ] || { echo "sm1.bin is not 128 KiB" >&2; exit 1; }
# One image per system and region: the country code is a build define (0 Japan, 1 USA, 2 Europe, 0 Asia).
# <sys>.bin is the Europe image; <sys>-<region>.bin are the others.
for sys in mvs aes; do
  for reg in eu us jp as; do
    case "$reg" in eu) code=2 ;; us) code=1 ;; jp|as) code=0 ;; esac
    defs=(--defsym "REGION=$code" --defsym "REGION_$reg=1" --defsym "DBG_OFF=${DBG_OFF:-0}")
    [ "$sys" = mvs ] && defs+=(--defsym MVS=1)
    # tuning: EXTRA_DEFS="--defsym SIO_PAD=290" overrides the timing constants of defs.inc (word-split on purpose)
    # shellcheck disable=SC2206
    defs+=(${EXTRA_DEFS:-})
    name="$sys-$reg"; [ "$reg" = eu ] && name="$sys"
    make -s -f "$root/build/m68k.mk" PREFIX="$pre" NAME="$name" SRC="$here/bios.S" LDS="$here/bios.ld" OUT="$tmp" INC="$here -I $tmp/gen" DEFS="${defs[*]}"
    cp "$tmp/$name.bin" "$out/$name.bin"
    [ -z "${KEEP_ELF:-}" ] || { mkdir -p "$KEEP_ELF"; cp "$tmp/$name.elf" "$KEEP_ELF/$name.elf"; }
    [ "$(wc -c <"$out/$name.bin" | tr -d " ")" = 131072 ] || { echo "$name.bin is not 128 KiB" >&2; exit 1; }
  done
done
ls -l "$out"/*.bin
