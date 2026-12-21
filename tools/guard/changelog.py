# SPDX-License-Identifier: MPL-2.0
"""CHANGELOG guard. The file is the release notes, so after the first `## ` heading every line must be blank, a
`## [Unreleased]` or `## [x.y.z] - date` heading, a `### name` heading, a link reference, or a `- ` bullet of at most
12 words with no backtick and no status words. Text before the first `## ` heading is free.

  changelog.py [file]      exit 0 clean (default CHANGELOG.md), 1 with `file:line: reason` lines on stderr
"""
import re
import sys

MAX_WORDS = 12
H2 = re.compile(r"^## (\[Unreleased\]|\[\d+\.\d+\.\d+\] - \d{4}-\d{2}-\d{2})\s*$")
H3 = re.compile(r"^### \S.*$")
LINK = re.compile(r"^\[[^\]]+\]:\s+\S+\s*$")
STATUS = re.compile(r"\bround\s+\d+|\bTODO\b|\bWIP\b|\b\d+\s+of\s+\d+\b|\bin\s+progress\b|\bfuzz", re.I)


def violations(text, name="CHANGELOG.md"):
    out = []
    started = False
    for n, line in enumerate(text.split("\n"), 1):
        line = line.rstrip("\r")
        if not started:
            started = line.startswith("## ")
            if not started:
                continue
        if not line.strip() or H2.match(line) or H3.match(line) or LINK.match(line):
            continue
        if line.startswith("## "):
            out.append(f"{name}:{n}: heading must be `## [Unreleased]` or `## [x.y.z] - YYYY-MM-DD`")
        elif not line.startswith("- "):
            out.append(f"{name}:{n}: only headings and `- ` bullets allowed (no paragraphs, continuations or indented bullets)")
        elif "`" in line:
            out.append(f"{name}:{n}: no code spans in release notes")
        elif len(line[2:].split()) > MAX_WORDS:
            out.append(f"{name}:{n}: bullet over {MAX_WORDS} words")
        elif STATUS.search(line):
            out.append(f"{name}:{n}: work status in release notes")
    return out


def main(argv):
    path = argv[1] if len(argv) > 1 else "CHANGELOG.md"
    with open(path, encoding="utf-8") as f:
        bad = violations(f.read(), path)
    for b in bad:
        print(b, file=sys.stderr)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
