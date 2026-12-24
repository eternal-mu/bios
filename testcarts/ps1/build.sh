#!/usr/bin/env bash
# SPDX-License-Identifier: MPL-2.0
# Builds prebuilt/probe.exe (a PS-EXE) from probe.c and crt0.s. The disc images are made from it at run time by ps1mkdisc.py.
# Usage: testcarts/ps1/build.sh [outdir]
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="$(cd "$here/../.." && pwd)"
pre="$("$root/build/toolchains.sh" mipsel)"
. "$root/build/mipsel-env.sh"
out="${1:-$here/prebuilt}"
mkdir -p "$out"
tmp="$(mktemp -d)"
trap 'find "${tmp:?}" -mindepth 1 -delete; rmdir "$tmp"' EXIT
python3 -I "$here/ps1mkdisc.py" header "$tmp/inc/layout.h"
make -s -C "$here" -f "$root/build/mipsel.mk" PREFIX="$pre" NAME=probe SRCS="crt0.s probe.c" LDS=probe.ld OUT="$tmp" INC="$tmp/inc"
python3 -I "$here/ps1mkdisc.py" exe "$tmp/probe.bin" "$out/probe.exe"
ls -l "$out/probe.exe"
