#!/usr/bin/env bash
# SPDX-License-Identifier: MPL-2.0
# Builds the Saturn test discs (saturn-test, saturn-play and saturn-back: .iso and .cue) into <outdir> (default prebuilt/, which is committed): needs the SH cross toolchain (build/toolchains.sh sh; the compiler is
# <prefix>gcc-13 or <prefix>gcc) and python3. Every source is assembled for the SH-2 (`-isa=sh2`), so an instruction the console lacks fails the build.
# Usage: build.sh [outdir] [--security-blob FILE]   (the blob fills the licence area for a console whose BIOS checks it; it is never kept in the repo)
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
out="${1:-$here/prebuilt}"; shift || true
mkdir -p "$out"
prefix="$("$here/../../build/toolchains.sh" sh)"
. "$here/../../build/sh-env.sh"
cc="${prefix}gcc-13"; command -v "$cc" >/dev/null 2>&1 || cc="${prefix}gcc"
tmp="$(mktemp -d)"; trap 'find "${tmp:?}" -mindepth 1 -delete; rmdir "$tmp"' EXIT
python3 "$here/layout.py" "$tmp"
"$cc" -m4-nofpu -mb -Os -ffreestanding -fno-pic -fno-asynchronous-unwind-tables -fno-stack-protector -Wall -Werror -I"$tmp" -S "$here/probe.c" -o "$tmp/probe.s"
"$cc" -m4-nofpu -mb -Os -ffreestanding -fno-pic -fno-asynchronous-unwind-tables -fno-stack-protector -Wall -Werror -I"$tmp" -I"$here" -S "$here/play.c" -o "$tmp/play.s"
"$cc" -m4-nofpu -mb -Os -ffreestanding -fno-pic -fno-asynchronous-unwind-tables -fno-stack-protector -Wall -Werror -I"$tmp" -I"$here" -S "$here/back.c" -o "$tmp/back.s"
for s in "$tmp/back.s" "$tmp/play.s" "$tmp/probe.s" "$here/ip.S" "$here/start.S"; do
  b="$(basename "${s%.*}")"
  "${prefix}as" -big -isa=sh2 -I "$tmp" "$s" -o "$tmp/$b.o"
done
"${prefix}ld" -z noexecstack -m shlelf_linux --oformat elf32-shbig-linux -L "$tmp" -T "$here/link.ld" -o "$tmp/disc.elf" "$tmp/ip.o" "$tmp/start.o" "$tmp/probe.o"
"${prefix}objcopy" -O binary --only-section=.ip "$tmp/disc.elf" "$tmp/ip.bin"
"${prefix}objcopy" -O binary --only-section=.start --only-section=.text --only-section=.data "$tmp/disc.elf" "$tmp/firstread.bin"
"${prefix}ld" -z noexecstack -m shlelf_linux --oformat elf32-shbig-linux -L "$tmp" -T "$here/link.ld" -o "$tmp/play.elf" "$tmp/ip.o" "$tmp/start.o" "$tmp/play.o"
"${prefix}objcopy" -O binary --only-section=.start --only-section=.text --only-section=.data "$tmp/play.elf" "$tmp/play.bin"
"${prefix}ld" -z noexecstack -m shlelf_linux --oformat elf32-shbig-linux -L "$tmp" -T "$here/link.ld" -o "$tmp/back.elf" "$tmp/ip.o" "$tmp/start.o" "$tmp/back.o"
"${prefix}objcopy" -O binary --only-section=.start --only-section=.text --only-section=.data "$tmp/back.elf" "$tmp/back.bin"
python3 "$here/build_disc.py" "$out" --ip "$tmp/ip.bin" --first-read "$tmp/firstread.bin" --play "$tmp/play.bin" --back "$tmp/back.bin" "$@"
