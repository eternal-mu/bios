#!/usr/bin/env bash
# SPDX-License-Identifier: MPL-2.0
# Everything a change must pass, from a clean checkout. For every BIOS dir (a top-level dir with build.sh and bios.toml):
# toolchain check, build, built == prebuilt, pin-check, reproducible build, manifest regenerate and diff, version check (versions.lock). Then the tool unit tests.
# ./check.sh             everything.   ./check.sh <bios>...   only those BIOS dirs (no unit tests).   ./check.sh --tests-only   only the unit tests.
# ./check.sh --emu [<bios>...]   what CI's emu and dropin jobs run: boots each BIOS's test carts on the pinned headless emulators (tools/emuboot), images built fresh.
#   Needs the toolchains of check.sh plus z80 binutils; builds the emulators into ~/.cache/reliabios/emu on the first run (make, prefixed with $MAKE_WRAPPER when set).
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$root"
tmp="$(mktemp -d)"
trap 'find "${tmp:?}" -mindepth 1 -delete; rmdir "$tmp"' EXIT
fail=0
only=(); run_bios=1; run_tests=1; emu=0
for a in "$@"; do
  case "$a" in
    --tests-only) run_bios=0 ;;
    --emu) emu=1; run_bios=0; run_tests=0 ;;
    -*) echo "usage: check.sh [--tests-only | --emu [<bios-dir>...] | <bios-dir>...]" >&2; exit 2 ;;
    *) a="${a%/}"; [ -f "$a/build.sh" ] && [ -f "$a/bios.toml" ] || { echo "not a BIOS dir: $a" >&2; exit 2; }; only+=("$a"); run_tests=0 ;;
  esac
done
[ "$run_bios" = 1 ] || [ "$emu" = 1 ] || only=()
step() { echo "== $*"; }
wanted() { [ "$run_bios" = 1 ] || return 1; [ "${#only[@]}" = 0 ] && return 0; local d; for d in "${only[@]}"; do [ "$d" = "$1" ] && return 0; done; return 1; }
if [ "$emu" = 1 ]; then
  # --emu: the arguments are the BIOS dirs to boot (default: every non-planned one); the build/compare loop below is skipped
  [ "${#only[@]}" -gt 0 ] || { for b in */build.sh; do d="${b%/build.sh}"; [ -f "$d/bios.toml" ] && only+=("$d"); done; }
  for d in "${only[@]}"; do
    step "$d: emulator boot checks"
    python3 -I tools/emuboot/emuboot.py fetch "$d" >/dev/null || { fail=1; continue; }
    python3 -I tools/emuboot/emuboot.py matrix "$d" || fail=1
    if [ "$d" = neogeo ]; then
      step "$d: drop-in containers (as released, then the preview)"
      python3 -I tools/release/release.py dist 0.0.0 --out "$tmp/dist" >/dev/null && python3 -I tools/emuboot/emuboot.py dropin --dist "$tmp/dist" || fail=1
      python3 -I tools/emuboot/emuboot.py dropin --preview || fail=1
    fi
  done
  [ "$fail" = 0 ] && echo "check --emu: ok" || { echo "check --emu: FAILED" >&2; exit 1; }
  exit 0
fi
for build in */build.sh; do
  dir="${build%/build.sh}"
  wanted "$dir" || continue
  [ -f "$dir/bios.toml" ] || continue
  # A BIOS dir with no prebuilt image yet (scaffolding, status = "planned" in bios.toml) has nothing to compare: skip it until the first image is committed.
  if ! compgen -G "$dir/prebuilt/*.bin" >/dev/null; then step "$dir: skipped (no prebuilt images yet)"; continue; fi
  step "$dir: toolchain"
  arch="$(python3 -I -c 'import sys,tomllib;print(tomllib.load(open(sys.argv[1],"rb"))["bios"]["arch"])' "$dir/bios.toml")"
  prefix="$(build/toolchains.sh "$arch")" || { echo "$dir: no $arch toolchain" >&2; fail=1; continue; }
  # extra_arch: other toolchains the build needs (neogeo: z80 for the sound BIOS); say what to install before the build fails partway
  missing=0
  for x in $(python3 -I -c 'import sys,tomllib;print(*tomllib.load(open(sys.argv[1],"rb"))["bios"].get("extra_arch",[]))' "$dir/bios.toml"); do
    build/toolchains.sh "$x" >/dev/null || { echo "$dir: no $x toolchain (extra_arch)" >&2; missing=1; }
  done
  [ "$missing" = 0 ] || { fail=1; continue; }
  [ "$arch" = sh ] && . build/sh-env.sh   # a user-level SH toolchain needs its library directory for as, ld, nm
  [ "$arch" = mipsel ] && . build/mipsel-env.sh   # the same for a user-level mipsel toolchain
  step "$dir: build"
  mkdir -p "$tmp/$dir"
  KEEP_ELF="$tmp/$dir/elf" "$dir/build.sh" "$tmp/$dir/out" >/dev/null
  step "$dir: built images match prebuilt/"
  for f in "$tmp/$dir/out"/*.bin; do
    cmp -s "$f" "$dir/prebuilt/$(basename "$f")" || { echo "$dir: $(basename "$f") differs from prebuilt/" >&2; fail=1; }
  done
  if [ -f "$dir/pins.toml" ]; then
    step "$dir: pin-check"
    pinned=0
    for elf in "$tmp/$dir/elf"/*.elf "$tmp/$dir/elf"/*.lbl "$tmp/$dir/elf"/*.noi; do   # *.lbl: ld65 label file (6502); *.noi: asl symbol file (8048, cp1610); neither has an ELF
      [ -e "$elf" ] || continue
      pinned=1
      n="$(basename "${elf%.*}")"
      python3 -I tools/romfix/romfix.py pin-check --pins "$dir/pins.toml" --elf "$elf" --image "$tmp/$dir/out/$n.bin" --prefix "$prefix" >/dev/null \
        || { echo "$dir: pin-check failed for $n" >&2; fail=1; }
    done
    [ "$pinned" = 1 ] || { echo "$dir: pins.toml but build.sh left no ELF or .lbl in KEEP_ELF" >&2; fail=1; }
  fi
  if [ "$dir" = a5200 ]; then
    step "a5200: character set is the shared font"
    python3 -I a5200/boot/charset_check.py "$tmp/$dir/out/5200.bin" || fail=1
  fi
  step "$dir: reproducible build"
  build/repro.sh "$dir" || fail=1
  step "$dir: manifest"
  python3 -I tools/manifest/manifest.py check "$dir" --images "$tmp/$dir/out" || fail=1
  step "$dir: version"
  python3 -I tools/release/release.py versions check --bios "$dir" || fail=1
done
if [ "$run_tests" = 1 ]; then
  step "unit tests"
  . build/sh-env.sh   # the Saturn tests assemble small programs: same library directory as the build
  for g in tools/guard/*.py; do   # every guard present in this checkout (a checkout may carry more than another); terms.py reads the extra lists, if any
    [ "${g##*/}" = __init__.py ] || python3 -I "$g" >/dev/null || fail=1   # (git config reliabios.terms names the directory of extra term lists)
  done
  python3 -I tools/readme_versions.py --check || fail=1
  step "versions: every BIOS's version, versions.lock and CHANGELOG agree with the prebuilt bytes"
  python3 -I tools/release/release.py versions check || fail=1
  python3 -W ignore::ResourceWarning -m unittest discover tools || fail=1
  python3 -W ignore::ResourceWarning -m unittest discover -s neogeo/sfix -p 'test_*.py' || fail=1
  python3 -W ignore::ResourceWarning -m unittest discover -s a5200/boot -p 'test_*.py' || fail=1
  python3 -W ignore::ResourceWarning -m unittest discover -s a7800/boot -p 'test_*.py' || fail=1
  python3 -W ignore::ResourceWarning -m unittest discover -s neogeo/sm1 -p 'test_*.py' || fail=1
  python3 -W ignore::ResourceWarning -m unittest discover -s neogeo/zoom -p 'test_*.py' || fail=1
  python3 -W ignore::ResourceWarning -m unittest discover -s coleco -p 'test_*.py' || fail=1
  python3 -W ignore::ResourceWarning -m unittest discover -s intv -p 'test_*.py' || fail=1
  python3 -W ignore::ResourceWarning -m unittest discover -s lynx -p 'test_*.py' || fail=1
  python3 -W ignore::ResourceWarning -m unittest discover -s saturn -p 'test_*.py' || fail=1
  python3 -W ignore::ResourceWarning -m unittest discover -s ps1 -p 'test_*.py' || fail=1
  python3 -W ignore::ResourceWarning -m unittest discover -s fds -p 'test_*.py' || fail=1
  python3 -W ignore::ResourceWarning -m unittest discover -s testcarts/fds -p 'test_*.py' || fail=1
  python3 -W ignore::ResourceWarning -m unittest discover -s branding/options/src -p 'test_*.py' || fail=1
  python3 -W ignore::ResourceWarning -m unittest discover -s branding/src -p 'test_*.py' || fail=1
  python3 -W ignore::ResourceWarning -m unittest discover -s branding/jingles/src -p 'test_[es]*.py' || fail=1   # test_render.py wants numpy
fi
[ "$fail" = 0 ] && echo "check: ok" || { echo "check: FAILED" >&2; exit 1; }
