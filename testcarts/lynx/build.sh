#!/usr/bin/env bash
# SPDX-License-Identifier: MPL-2.0
# Builds the Lynx test carts with cc65 (ca65 + ld65 for the probe loaders, cl65 for the free homebrew cart) and the signer.
# Usage: build.sh [outdir]   (default: testcarts/lynx/out, git-ignored). Needs python3, cc65 (build/toolchains.sh 6502) and, to sign, a key file in
# $LYNX_KEYS; the signed carts are committed in prebuilt/ and need neither. Nothing here contains a boot ROM, a game or an Atari asset.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="$(cd "$here/../.." && pwd)"
out="${1:-$here/out}"
pre="$("$root/build/toolchains.sh" 6502)"
args=("$out" "$pre")
cl65="${pre}cl65"
if command -v "$cl65" >/dev/null 2>&1; then
  args+=(--cl65 "$(command -v "$cl65")" --cc65-sample "$here/cc65/mini.c")
fi
exec python3 -I "$here/build_carts.py" "${args[@]}"
