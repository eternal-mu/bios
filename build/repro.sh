#!/usr/bin/env bash
# SPDX-License-Identifier: MPL-2.0
# Reproducibility check: builds a BIOS twice from two copies in two temp dirs (different paths) and compares the sha256 of every image.
# Usage: build/repro.sh <bios dir>   (the dir holds build.sh). Exit 0 if every image is identical.
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
bios="$(cd "${1:?usage: repro.sh <bios dir>}" && pwd)"; name="$(basename "$bios")"
tmp="$(mktemp -d)"
trap 'find "${tmp:?}" -mindepth 1 -delete; rmdir "$tmp"' EXIT
for run in a-first b-second; do
  mkdir -p "$tmp/$run/$name" "$tmp/$run/build"
  cp -R "$bios/." "$tmp/$run/$name/"
  cp -R "$root/build/." "$tmp/$run/build/"
  # the brand facts the boot animations are generated from (neogeo/sfix/gen_sfix.py imports them from here; a5200/boot/gen_boot.py reads palette P2 from make_options.py by regex)
  mkdir -p "$tmp/$run/branding/options/src" "$tmp/$run/branding/fonts"
  cp "$root/branding/options/src/brand_core.py" "$root/branding/options/src/pixelfont.py" "$root/branding/options/src/make_options.py" "$tmp/$run/branding/options/src/"
  cp "$root/branding/fonts/PressStart2P-Regular.ttf" "$tmp/$run/branding/fonts/"
  # the modern startup: its generator and the export its wordmark's outlines are read from
  cp "$root/branding/tokens.json" "$tmp/$run/branding/"   # its colours
  cp "$root/branding/options/src/modern_boot.py" "$tmp/$run/branding/options/src/"
  mkdir -p "$tmp/$run/branding/boot" && cp "$root/branding/boot/grow-modern@2x.svg" "$tmp/$run/branding/boot/"
  # the boot jingle each startup's data is exported from (branding/jingles/src/export.py)
  mkdir -p "$tmp/$run/branding/jingles/src"
  cp "$root/branding/jingles/converge.json" "$tmp/$run/branding/jingles/"
  cp "$root/branding/jingles/src/export.py" "$root/branding/jingles/src/score.py" "$root/branding/jingles/src/synth.py" "$root/branding/jingles/src/encode.py" "$tmp/$run/branding/jingles/src/"
  # image padding and checksums (ps1/build.sh pads with it)
  mkdir -p "$tmp/$run/tools/romfix" && cp "$root/tools/romfix/romfix.py" "$tmp/$run/tools/romfix/"
  # where a downloaded build input is cached (ps1/fetch_font.py takes the dir from it)
  mkdir -p "$tmp/$run/tools/emuboot" && cp "$root/tools/emuboot/provision.py" "$tmp/$run/tools/emuboot/"
  find "$tmp/$run/$name/prebuilt" -type f -name '*.bin' -delete 2>/dev/null || true
  SOURCE_DATE_EPOCH="${SOURCE_DATE_EPOCH:-0}" "$tmp/$run/$name/build.sh" "$tmp/$run/out" >/dev/null
  (cd "$tmp/$run/out" && sha256sum -- *.bin) > "$tmp/$run.sha"
done
if diff -u "$tmp/a-first.sha" "$tmp/b-second.sha"; then
  echo "repro: $name ok ($(wc -l < "$tmp/a-first.sha") images identical)"
else
  echo "repro: $name FAILED: images differ between builds" >&2; exit 1
fi
