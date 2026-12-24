#!/usr/bin/env bash
# SPDX-License-Identifier: MPL-2.0
# Finds the GNU cross binutils (and gcc for mipsel and sh) for an arch and prints its tool prefix (e.g. m68k-linux-gnu-).
# toolchains.sh sh --cc prints the SH compiler. It is GCC 13 and no other: the Saturn image is that major's bytes (newer ones build another image, or instructions the SH-2 lacks).
# mipsel is GCC 12 and no other: the PlayStation image is that major's bytes. build/install-mipsel-gcc.sh installs the pinned packages (Ubuntu 26.04 has none), and that copy is taken first.
# Usage: toolchains.sh <m68k|mipsel|arm|sh|6502|z80|8048|cp1610>      exit 0 and the prefix on stdout, or exit 1 and the install line on stderr.
# toolchains.sh <arch> --package prints the Debian/Ubuntu package names only, one per line (used by build/ci-deps.sh).
# 8048 is the Macroassembler AS (asl + p2bin, GPL-2.0-or-later; no distro package on Ubuntu 24.04: build/install-asl.sh builds the pinned release into ~/.cache/reliabios/toolchains/8048; prints an empty prefix).
# cp1610 (Intellivision) is the same asl and p2bin: one pinned build serves both (its asl has the CP-1600 target), installed by the same build/install-asl.sh into the 8048 directory.
# 6502 is cc65 (ca65 + ld65, zlib licence; no prefix, so it prints an empty line). BINUTILS_PREFIX overrides the search. Searches PATH plus Homebrew bin dirs.
set -euo pipefail
arch="${1:-}"
tools=(as ld objcopy nm)
SH_GCC=13
MIPS_GCC=12
want="${2:-}"
case "$arch" in
  z80)   cands=(z80-unknown-coff- z80-elf- z80-none-elf-); deb=binutils-z80; brew=z80-elf-binutils ;;   # coleco: GNU gas/ld for the Z80; Ubuntu noble+ and Debian ship z80-unknown-coff-*
  m68k)  cands=(m68k-linux-gnu- m68k-elf- m68k-none-elf-); deb=binutils-m68k-linux-gnu; brew=m68k-elf-binutils ;;
  mipsel) cands=("$HOME/.cache/reliabios/toolchains/mipsel/usr/bin/mipsel-linux-gnu-" mipsel-linux-gnu- mipsel-elf- mipsel-none-elf-); tools=(as ld objcopy nm gcc); deb="curl ca-certificates"; brew="" ;;   # ps1 is C: the pinned gcc too (build/install-mipsel-gcc.sh, which needs only deb)
  arm)   cands=(arm-none-eabi- arm-linux-gnueabi- arm-linux-gnueabihf- arm-elf-); deb=binutils-arm-none-eabi; brew=arm-none-eabi-binutils ;;
  sh)    cands=(sh-elf- sh4-linux-gnu- sh-linux-gnu- sh2-elf-); deb="binutils-sh4-linux-gnu gcc-$SH_GCC-sh4-linux-gnu"; brew=sh-elf-binutils ;;   # saturn is C and asm: the pinned gcc too (sh_cc)
  6502)  cands=(""); tools=(ca65 ld65); deb=cc65; brew=cc65 ;;
  8048)  cands=(""); tools=(asl p2bin); deb=build-essential; brew="" ;;   # odyssey2: asl assembles, p2bin cuts the 1 KiB image; deb is only what build/install-asl.sh needs to compile it
  cp1610) cands=(""); tools=(asl p2bin); deb=build-essential; brew="" ;;   # intv: the same two tools (asl CP-1600 target), so the same install
  *) echo "usage: toolchains.sh <m68k|mipsel|arm|sh|6502|z80|8048|cp1610>" >&2; exit 2 ;;
esac
if [ "${2:-}" = "--package" ]; then for p in $deb; do echo "$p"; done; exit 0; fi
origpath="$PATH"
tdir="$arch"; [ "$arch" = cp1610 ] && tdir=8048   # one user-level asl install for both arches
export PATH="$PATH:/opt/homebrew/bin:/usr/local/bin:/home/linuxbrew/.linuxbrew/bin:$HOME/.local/bin:$HOME/.cache/reliabios/toolchains/$tdir/bin:$HOME/.cache/reliabios/toolchains/$tdir/usr/bin"
# The SH compiler of a prefix: its gcc-13, or its plain gcc when that is a 13. Another major is remembered in $other for the error line.
other=""
sh_cc() {
  local c v
  for c in "${1}gcc-$SH_GCC" "${1}gcc"; do
    command -v "$c" >/dev/null 2>&1 || continue
    v="$("$c" -dumpfullversion 2>/dev/null)" || continue
    if [ "${v%%.*}" = "$SH_GCC" ]; then echo "$c"; return 0; fi
    other="$c is $v"
  done
  return 1
}
# True when the mipsel compiler of a prefix is the pinned major; another one is remembered in $other, like the SH one.
mips_cc() {
  local v
  v="$("${1}gcc" -dumpfullversion 2>/dev/null)" || return 1
  [ "${v%%.*}" = "$MIPS_GCC" ] || { other="${1}gcc is $v"; return 1; }
}
have() {
  local t; for t in ${tools[*]}; do command -v "${1}$t" >/dev/null 2>&1 || return 1; done
  [ "$arch" != sh ] || sh_cc "$1" >/dev/null || return 1
  [ "$arch" != mipsel ] || mips_cc "$1"
}
# A tool found outside the caller's PATH (Homebrew, the user-level dir) is printed with its directory, so callers need no PATH change.
emit() { local loc dir; case "$1" in */*) echo "$1"; return ;; esac; loc="$(command -v "${1}${tools[0]}")"; dir="${loc%/*}"; case ":$origpath:" in *":$dir:"*) echo "$1" ;; *) echo "$dir/$1" ;; esac; }
found() { local pre; pre="$(emit "$1")"; if [ "$arch" = sh ] && [ "$want" = --cc ]; then sh_cc "$pre"; else echo "$pre"; fi; }
wrong_cc() {
  [ -n "$other" ] || return 0
  if [ "$arch" = mipsel ]; then echo "the PlayStation image needs GCC $MIPS_GCC, but $other: run build/install-mipsel-gcc.sh (another major builds other bytes)" >&2
  else echo "the Saturn image needs GCC $SH_GCC, but $other: install gcc-$SH_GCC-sh4-linux-gnu (another major builds other bytes)" >&2; fi
  exit 1
}
if [ -n "${BINUTILS_PREFIX:-}" ]; then
  if have "$BINUTILS_PREFIX"; then found "$BINUTILS_PREFIX"; exit 0; fi
  wrong_cc
  echo "BINUTILS_PREFIX=$BINUTILS_PREFIX has no ${tools[*]}$([ "$arch" != sh ] || echo " gcc-$SH_GCC") on PATH" >&2; exit 1
fi
for p in "${cands[@]}"; do
  if have "$p"; then found "$p"; exit 0; fi
done
wrong_cc
if [ "$arch" = mipsel ]; then
  echo "no mipsel toolchain found (looked for: binutils and GCC $MIPS_GCC as mipsel-linux-gnu-, mipsel-elf-)." >&2
  echo "install (x86_64 Linux, user-level, no root):  build/install-mipsel-gcc.sh" >&2
  exit 1
fi
if [ "$arch" = 8048 ] || [ "$arch" = cp1610 ]; then
  echo "no $arch toolchain found (looked for: asl and p2bin on PATH, ~/.cache/reliabios/toolchains/8048/bin, Homebrew)." >&2
  echo "install (any Unix with gcc and make, user-level, no root):  build/install-asl.sh" >&2
  exit 1
fi
{
  echo "no $arch toolchain found (looked for: ${cands[*]/%/${tools[0]}})."
  echo "install (Debian/Ubuntu, system):  sudo apt-get install $deb"
  echo "install (macOS, user-level):      brew install $brew"
  echo "user-level without root: download the distro's .deb, then  dpkg-deb -x <pkg>.deb \$HOME/.cache/reliabios/toolchains/$arch  (bin/ and usr/bin/ are searched), or set BINUTILS_PREFIX"
} >&2
exit 1
