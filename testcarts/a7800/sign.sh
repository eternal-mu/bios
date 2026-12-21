#!/usr/bin/env bash
# SPDX-License-Identifier: MPL-2.0
# Signs copies of the NTSC test carts so a real NTSC BIOS starts them in 7800 mode.
# Usage: sign.sh <path to a sign7800 binary> <outdir>   The signed copies go to <outdir>, which must be outside the repo: the repo holds only the unsigned carts.
# The tool is public (README "Signing"); it is built and kept by whoever needs signed copies, never vendored here.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
tool="${1:?usage: sign.sh <sign7800 binary> <outdir>}"
out="${2:?usage: sign.sh <sign7800 binary> <outdir>}"
[ -x "$tool" ] || { echo "sign.sh: $tool is not an executable" >&2; exit 2; }
repo="$(git -C "$here" rev-parse --show-toplevel)"
mkdir -p "$out"
case "$(cd "$out" && pwd)/" in "$repo"/*) echo "sign.sh: outdir must be outside the repo" >&2; exit 2;; esac
for c in handoff; do   # the NTSC cart only: a PAL BIOS has no signature, and fallback2600 is meant for 2600 mode
  cp "$here/prebuilt/$c.a78" "$out/$c-signed.a78"
  "$tool" -w "$out/$c-signed.a78" >/dev/null
  # sign7800 -t exits 1 for a valid signature and 0 for an invalid one, so the result is read from its text, never its exit code
  result="$("$tool" -t "$out/$c-signed.a78" 2>&1 || true)"
  case "$result" in *"is valid!"*) ;; *) echo "sign.sh: $c-signed.a78 does not verify" >&2; exit 1;; esac
done
ls -l "$out"
