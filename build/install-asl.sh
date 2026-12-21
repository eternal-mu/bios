#!/usr/bin/env bash
# SPDX-License-Identifier: MPL-2.0
# Builds the Macroassembler AS (asl, p2bin; GPL-2.0-or-later, https://github.com/Macroassembler-AS/asl-releases; the 8048 and CP-1600 targets, so odyssey2 and intv) from the pinned release commit
# into ~/.cache/reliabios/toolchains/8048/bin, where build/toolchains.sh 8048 finds it. No root. Needs gcc, make and git.
# The commit is verified by git itself (the object name is the hash of the tree), so a changed upstream cannot slip in.
# Usage: build/install-asl.sh [--force]   Exit 0 when asl and p2bin are installed (already there is fine).
set -euo pipefail
# asl-releases `upstream` branch, release "asl-current-142-bld306" (Macroassembler AS 1.42 Beta Bld 306)
commit=c7155b4fd3d33110f0eb098dede4295a8c008772
repo=https://github.com/Macroassembler-AS/asl-releases.git
dest="${HOME}/.cache/reliabios/toolchains/8048"
if [ "${1:-}" != "--force" ] && [ -x "$dest/bin/asl" ] && [ -x "$dest/bin/p2bin" ]; then echo "asl already installed in $dest/bin"; exit 0; fi
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
tmp="$(mktemp -d)"
trap 'find "${tmp:?}" -mindepth 1 -delete; rmdir "$tmp"' EXIT
git init -q "$tmp/src"
git -C "$tmp/src" fetch -q --depth 1 "$repo" "$commit"
git -C "$tmp/src" checkout -q FETCH_HEAD
[ "$(git -C "$tmp/src" rev-parse HEAD)" = "$commit" ] || { echo "install-asl: fetched commit differs from the pin" >&2; exit 1; }
cd "$tmp/src"
# The release tree has no Makefile.def: use the samples' generic Unix one, installing nowhere (we copy the two binaries ourselves).
cat > Makefile.def <<'M'
OBJDIR =
CC = gcc
CFLAGS = -O2 -fomit-frame-pointer -Wall -w
HOST_OBJEXTENSION = .o
LD = $(CC)
LDFLAGS =
HOST_EXEXTENSION =
TARG_OBJDIR = $(OBJDIR)
TARG_CC = $(CC)
TARG_CFLAGS = $(CFLAGS)
TARG_OBJEXTENSION = $(HOST_OBJEXTENSION)
TARG_LD = $(LD)
TARG_LDFLAGS = $(LDFLAGS)
TARG_EXEXTENSION = $(HOST_EXEXTENSION)
BINDIR = /nonexistent/bin
INCDIR = /nonexistent/include
MANDIR = /nonexistent/man
LIBDIR = /nonexistent/lib
DOCDIR = /nonexistent/doc
M
make -j"$(nproc 2>/dev/null || echo 2)" binaries >/dev/null
mkdir -p "$dest/bin"
cp asl p2bin "$dest/bin/"
echo "asl installed in $dest/bin ($("$dest/bin/asl" -version 2>&1 | sed -n 1p))"
