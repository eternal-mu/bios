# SPDX-License-Identifier: MPL-2.0
"""Licence-header guard. Fails when a tracked file carries an SPDX-License-Identifier other than MPL-2.0,
or when a branding/ or .github/ script, page or workflow has none.
Vendored third-party files keep their own licence and carry no such header (branding/fonts/ is skipped).

  licence.py [--root .]      exit 0 clean, 1 with one line per violation on stderr
"""
import argparse
import os
import re
import subprocess
import sys

SKIP = ("branding/fonts/",)
PAT = re.compile(rb"SPDX-License-Identifier:\s*([A-Za-z0-9.+-]+)")
# the guard's own docstring and test name the rule; only the first 2 KiB of a file is a header
HEAD = 2048
# file types with a comment syntax under these paths must carry the header (the vendored fonts are skipped above)
REQUIRE_DIRS = ("branding/", ".github/")
REQUIRE_EXT = (".py", ".css", ".html", ".yml", ".yaml", ".sh")


def violations(root, files):
    bad = []
    for f in files:
        if f.startswith(SKIP):
            continue
        try:
            with open(os.path.join(root, f), "rb") as fh:
                head = fh.read(HEAD)
        except OSError:
            continue
        m = PAT.search(head)
        if not m and f.startswith(REQUIRE_DIRS) and f.endswith(REQUIRE_EXT):
            bad.append(f"{f}: no SPDX-License-Identifier: MPL-2.0 header")
        if m and m.group(1) != b"MPL-2.0":
            bad.append(f"{f}: SPDX-License-Identifier {m.group(1).decode()} (first-party sources are MPL-2.0)")
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    a = ap.parse_args()
    files = subprocess.run(["git", "-C", a.root, "ls-files"], capture_output=True, text=True, check=True).stdout.splitlines()
    bad = violations(a.root, files)
    for b in bad:
        print(b, file=sys.stderr)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
