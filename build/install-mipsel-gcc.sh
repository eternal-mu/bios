#!/usr/bin/env bash
# SPDX-License-Identifier: MPL-2.0
# Installs the pinned mipsel compiler (GCC 12.4, binutils 2.42: the PlayStation image is their bytes) into ~/.cache/reliabios/toolchains/mipsel,
# where build/toolchains.sh mipsel finds it first. Ubuntu 26.04 has no mipsel gcc at all, so these are Ubuntu 24.04's packages, unpacked there.
# No root. x86_64 Linux only; needs curl, sha256sum and dpkg-deb. Every package is checked against its sha256 before it is unpacked.
# Usage: build/install-mipsel-gcc.sh [--force]   Exit 0 when the compiler is installed (already there is fine).
set -euo pipefail
base=https://launchpad.net/ubuntu/+archive/primary/+files   # keeps every published file, so a superseded package stays fetchable
pins="
  gcc-12-mipsel-linux-gnu_12.4.0-2ubuntu1~24.04cross8_amd64.deb f47836f1de2a67fb6c8eee43f7c2805b9fe35c77f1343fb3af32588a9b417b93
  cpp-12-mipsel-linux-gnu_12.4.0-2ubuntu1~24.04cross8_amd64.deb 6caa3fa49477db31f6857f026ac55267f352b75a6a41f47fd28ee2ef960ca78c
  libgcc-12-dev-mipsel-cross_12.4.0-2ubuntu1~24.04cross8_all.deb 278538d67c99e549458732a9570365a3ccb2f26aa96e126078c1b18295659080
  binutils-mipsel-linux-gnu_2.42-2ubuntu1cross5_amd64.deb 678275fa6abda0b7fabbc55ff6a09654701a6c2e86794c7a0b6e773e663e49db
  libisl23_0.26-3build1.1_amd64.deb 4e040926e50fb961fae9bf95660189d468336a4a17bc321872c434fc8f777e7f
  libmpfr6_4.2.1-1build1.1_amd64.deb aebc1c8b69a1f98bb43dfc268daecd181116dbf40b13ee4e822eb4bdd52b493a
  libmpc3_1.3.1-1build1.1_amd64.deb cebe6098bb3d66fdacac9dc6fe406a651216d9c00f27c3f9c159d15d96cdf864
  libjansson4_2.14-2build2_amd64.deb 0cf79113f5d193ce9af2be2ff4b2c3b30dd4e55a0b6c47f7d28f6c849ff3aa60
  libsframe1_2.42-4ubuntu2.12_amd64.deb 78361191154e26b78f83ebe2ca6c9eff1edd12ff1ce1a5ed048b6c6187d83c81
"
dest="${HOME}/.cache/reliabios/toolchains/mipsel"
gcc="$dest/usr/bin/mipsel-linux-gnu-gcc"
if [ "${1:-}" != "--force" ] && [ -x "$gcc" ] && [ "$("$gcc" -dumpfullversion 2>/dev/null)" = 12.4.0 ]; then
  echo "mipsel gcc 12.4.0 already installed in $dest"; exit 0
fi
[ "$(uname -s) $(uname -m)" = "Linux x86_64" ] || { echo "install-mipsel-gcc: the pinned packages are x86_64 Linux only" >&2; exit 1; }
tmp="$(mktemp -d)"
trap 'find "${tmp:?}" -mindepth 1 -delete; rmdir "$tmp"' EXIT
mkdir "$tmp/debs" "$tmp/root"
while read -r name sum; do
  [ -n "$name" ] || continue
  curl -fsSL --retry 3 -o "$tmp/debs/$name" "$base/$name"
  echo "$sum  $tmp/debs/$name" | sha256sum -c --quiet - || { echo "install-mipsel-gcc: $name differs from the pin" >&2; exit 1; }
  dpkg-deb -x "$tmp/debs/$name" "$tmp/root"
done <<<"$pins"
# The plain name is a separate meta package's link in Ubuntu.
ln -sf mipsel-linux-gnu-gcc-12 "$tmp/root/usr/bin/mipsel-linux-gnu-gcc"
mkdir -p "$dest"
cp -a "$tmp/root/." "$dest/"
echo "mipsel gcc $("$gcc" -dumpfullversion) installed in $dest"
