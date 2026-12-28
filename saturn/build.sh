#!/usr/bin/env bash
# SPDX-License-Identifier: MPL-2.0
# Builds prebuilt/saturn.bin and its copies saturn-jp.bin and saturn-yaba.bin (512 KiB, address 0 of the master SH-2) from bios.S and bios.c with GNU gcc 13 and binutils for the SH-2, through the shared build/sh.mk (flags) and
# build/toolchains.sh sh (finds the tools; BINUTILS_PREFIX overrides). KEEP_ELF=<dir> also keeps saturn.elf for tools/romfix pin-check.
# Usage: build.sh [outdir]   (default: prebuilt/ next to this script). The committed prebuilt image needs no toolchain.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="$(cd "$here/.." && pwd)"
pre="$("$root/build/toolchains.sh" sh)"
. "$root/build/sh-env.sh"
out="${1:-$here/prebuilt}"
mkdir -p "$out"
tmp="$(mktemp -d)"
trap 'find "${tmp:?}" -mindepth 1 -delete; rmdir "$tmp"' EXIT
cc="$("$root/build/toolchains.sh" sh --cc)"
python3 -I "$here/gen_boot.py" "$tmp/boot_data.h"
python3 -I "$root/branding/jingles/src/export.py" saturn "$tmp/jingle_data.h"
(cd "$here" && "$cc" -m4-nofpu -mb -Os -ffreestanding -fno-builtin -fno-pic -fno-ident -fno-asynchronous-unwind-tables -fno-stack-protector \
    -fno-jump-tables -fno-tree-loop-distribute-patterns -Wall -Werror -I"$tmp" -S bios.c -o "$tmp/bios_c.s")
make -s -f "$root/build/sh.mk" PREFIX="$pre" NAME=saturn SRC="$here/bios.S" LDS="$here/bios.ld" OUT="$tmp" INC="$tmp"
[ "$(stat -c %s "$tmp/saturn.bin")" = 524288 ] || { echo "saturn.bin is not 512 KiB" >&2; exit 1; }
cp "$tmp/saturn.bin" "$out/saturn.bin"
for name in saturn-jp saturn-yaba; do cp "$tmp/saturn.bin" "$out/$name.bin"; done   # the same bytes under other names: bios.toml gives each file one root name
[ -z "${KEEP_ELF:-}" ] || { mkdir -p "$KEEP_ELF"; cp "$tmp/saturn.elf" "$KEEP_ELF/saturn.elf"; }
ls -l "$out/saturn.bin"
