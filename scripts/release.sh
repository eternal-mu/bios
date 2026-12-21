#!/usr/bin/env bash
# SPDX-License-Identifier: MPL-2.0
# Cut a release: scripts/release.sh <MAJOR.MINOR.PATCH>   (the one-click Release workflow runs this same script; the git identity is set by the caller)
# Checks a clean tree on main, that CHANGELOG.md has an Unreleased section with content and no section for the version, and that
# ./check.sh is green; then moves Unreleased into the version section, commits, tags v<version> and pushes (the tag starts release.yml).
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"
v="${1:-}"
[[ "$v" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "usage: scripts/release.sh <MAJOR.MINOR.PATCH>" >&2; exit 2; }
[ -z "$(git status --porcelain)" ] || { echo "working tree is not clean" >&2; exit 1; }
[ "$(git rev-parse --abbrev-ref HEAD)" = main ] || { echo "not on main" >&2; exit 1; }
git rev-parse -q --verify "refs/tags/v$v" >/dev/null && { echo "tag v$v already exists" >&2; exit 1; }
python3 -I tools/release/release.py notes CHANGELOG.md Unreleased >/dev/null || { echo "CHANGELOG.md has no Unreleased entries" >&2; exit 1; }
python3 -I tools/release/release.py notes CHANGELOG.md "$v" >/dev/null 2>&1 && { echo "CHANGELOG.md already has a $v section" >&2; exit 1; }
./check.sh
python3 -I tools/release/release.py promote CHANGELOG.md "$v" "$(date -u +%F)"
python3 -I tools/release/release.py notes CHANGELOG.md "$v" >/dev/null
git add CHANGELOG.md
git commit -m "Release $v"
git tag -a "v$v" -m "reliaBIOS $v"
git push --atomic origin main "v$v"   # all or nothing: a lost race leaves no stray tag
