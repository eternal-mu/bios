#!/usr/bin/env bash
# SPDX-License-Identifier: MPL-2.0
# Builds the Intellivision test carts into prebuilt/ with the pinned Macroassembler AS CP-1600 target (build/cp1610.mk's tools), packed as Intellicart .rom by tools/intvrom:
#   calltest.rom              the case template (tools/intvcase patches one case into it)
#   intv-calltest.rom         calltest with the default case (psg_silence): the cart tools/emuboot boots (probe.toml)
#   boot-title-post.rom, boot-title.rom, boot-bypass4800.rom, boot-bypass7000.rom   the hand-off carts
#   hook-0.rom, hook-1.rom, hook-2.rom   the interrupt-path carts
#   gromtest.rom              the graphics ROM copy
# Every ROM word must be a 10-bit decle: a constant over $03FF in the source (asl accepts one without a warning) fails the build.
# Usage: build.sh [outdir]   (default: prebuilt/ next to this script). The committed prebuilt carts need no toolchain.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="$(cd "$here/../.." && pwd)"
pre="$("$root/build/toolchains.sh" cp1610)"
out="${1:-$here/prebuilt}"
mkdir -p "$out"
tmp="$(mktemp -d)"
trap 'find "${tmp:?}" -mindepth 1 -delete; rmdir "$tmp"' EXIT
mkdir -p "$tmp/src" "$tmp/obj"
cp "$here"/*.s "$here"/*.inc "$tmp/src/"
cd "$tmp/src"
asm() { "${pre}asl" -cpu CP-1600 -relaxed -q -U "${@:3}" -o "$tmp/obj/$2.p" "$1"; }
cut() { "${pre}p2bin" -q "$tmp/obj/$1.p" "$tmp/obj/$1.bin" -r "$2" -l 0; }
# cart <name> <source> <first word> <last word> [asl options]
cart() {
  local name="$1" src="$2" from="$3" to="$4"; shift 4
  asm "$src" "$name" "$@"
  cut "$name" "$from-$to"
  python3 -I "$root/tools/intvrom/intvrom.py" pack --ten-bit "$out/$name.rom" "$from:$tmp/obj/$name.bin"
}
cart calltest calltest.s 0x5000 0x59FF
python3 -I "$root/tools/intvcase/intvcase.py" "$out/calltest.rom" --call psg_silence -o "$out/intv-calltest.rom"
cart boot-title-post boot.s 0x5000 0x53FF -D PATH=0
cart boot-title boot.s 0x5000 0x53FF -D PATH=1
cart boot-bypass4800 boot.s 0x4800 0x48FF -D PATH=2
cart boot-bypass7000 boot.s 0x7000 0x70FF -D PATH=3
for v in 0 1 2; do cart hook-$v hook.s 0x5000 0x53FF -D HOOKV=$v; done
cart gromtest gromtest.s 0x5000 0x53FF
for v in 0 1 2; do cart defhook-$v defhook.s 0x5000 0x53FF -D DEFV=$v; done
cart ctl ctl.s 0x5000 0x53FF
ls -l "$out"
