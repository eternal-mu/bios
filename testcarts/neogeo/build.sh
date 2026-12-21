#!/usr/bin/env bash
# SPDX-License-Identifier: MPL-2.0
# Builds prebuilt/reliabios-neogeo-card-test.neo from card.S with GNU binutils for m68k (Debian/Ubuntu: binutils-m68k-linux-gnu) and make_neo.py.
# BINUTILS_PREFIX overrides the tool prefix (default m68k-linux-gnu-). The committed prebuilt file needs no toolchain to use.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
pre="${BINUTILS_PREFIX:-m68k-linux-gnu-}"
tmp="$(mktemp -d)"
trap 'find "${tmp:?}" -mindepth 1 -delete; rmdir "$tmp"' EXIT
"${pre}as" -m68000 --register-prefix-optional -o "$tmp/card.o" "$here/card.S"
"${pre}ld" -e 0 -Ttext=0 --oformat binary -o "$tmp/p.bin" "$tmp/card.o"
python3 -I "$here/make_neo.py" "$tmp/p.bin" "$here/prebuilt/reliabios-neogeo-card-test.neo"
ls -l "$here/prebuilt/reliabios-neogeo-card-test.neo"
