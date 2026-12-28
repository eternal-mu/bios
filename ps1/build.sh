#!/bin/sh
# SPDX-License-Identifier: MPL-2.0
# Build the reliaBIOS PlayStation BIOS. Usage: build.sh [outdir]   (default: prebuilt/ next to this script)
# Writes ps1.bin (512 KiB, mapped at BFC00000h). KEEP_ELF=<dir> keeps ps1.elf.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/.." && pwd)
out=${1:-$here/prebuilt}
mkdir -p "$out"
out=$(cd "$out" && pwd)

prefix=$("$root/build/toolchains.sh" mipsel)
# shellcheck source=../build/mipsel-env.sh
. "$root/build/mipsel-env.sh"

tmp=$(mktemp -d)
trap 'find "${tmp:?}" -mindepth 1 -delete; rmdir "$tmp"' EXIT
python3 "$here/gen_boot.py" "$tmp/boot_art.h"
python3 -I "$root/branding/jingles/src/export.py" ps1 "$tmp/jingle_data.h"    # the boot jingle (branding/jingles/), never committed
python3 "$here/gen_kanji.py" "$tmp"

srcs=$(cd "$here" && find src -name '*.c' -o -name '*.s' | LC_ALL=C sort | tr '\n' ' ')
make -s -C "$here" -f ../build/mipsel.mk PREFIX="$prefix" NAME=ps1 SRCS="$srcs" LDS=bios.ld OUT="$tmp" INC="include $tmp" \
    DEFS="-mlong-calls -fno-tree-loop-distribute-patterns"
python3 -I "$root/tools/romfix/romfix.py" pad --size 524288 -o "$out/ps1.bin" "$tmp/ps1.bin"
if [ -n "${KEEP_ELF:-}" ]; then
    mkdir -p "$KEEP_ELF"
    cp "$tmp/ps1.elf" "$KEEP_ELF/ps1.elf"
fi
