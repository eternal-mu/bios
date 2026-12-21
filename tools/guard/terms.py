# SPDX-License-Identifier: MPL-2.0
"""Term guard. Fails when a tracked file's content or path matches a built-in pattern (home directories, tailnet and LAN host names
and addresses, ROM-set file tags, numbered references) or an entry of an extra term list. A hit is reported as path:line plus the list and entry number.

  terms.py [--root .] [--require] [--method]      exit 0 clean, 1 with one line per hit on stderr, 2 on a missing (when required) or bad list

Extra lists are optional, read from the directory named by $RELIABIOS_TERMS or, failing that, `git config reliabios.terms`; once a
directory is named its lists are required (as with --require):
  *-terms.json   an object of string lists, each entry a literal, matched case-insensitively in its exact form and, on word edges,
                 with any run of non-alphanumerics between its words or with none (file-name forms)
  *-terms.txt    one regex per line, # comments; a list whose first line is `# advisory` is read only with --method, and one whose
                 first line is `# public-only` is not applied to the paths a `*-drop-paths.txt` here excludes
A binary file is searched in its exact bytes, 16-bit byte-swapped and UTF-16, and its printable runs (ASCII and UTF-16, both byte
orders, swapped too) go through every text rule.
"""
import argparse
import json
import os
import re
import subprocess
import sys

BUILTIN = [
    ("home-path", re.compile(rb"(?<![\w.~-])/(?:home|Users)/(?!linuxbrew\b)[A-Za-z][\w.-]*")),
    ("tailnet-host", re.compile(rb"\b[\w-]+\.ts\.net\b", re.I)),
    ("mdns-host", re.compile(rb"(?<![\w.~/-])[a-z0-9][a-z0-9-]*\.local\b", re.I)),
    ("tailnet-ip", re.compile(rb"\b100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d{1,3}\.\d{1,3}\b")),
    ("lan-ip", re.compile(rb"\b(?:192\.168|10\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}\b")),
    ("rom-set-tag", re.compile(rb"\((?:USA|Europe|Japan|World|Asia|Korea|Brazil|Australia|Rev ?[0-9A-Z]{1,2})(?:, ?(?:USA|Europe|Japan|World|Asia|Korea))*\)")),
    ("rom-set-tag", re.compile(rb"\((?:Proto|Beta|Sample|Unl|Demo|Pirate|Hack)(?: ?\d+)?\)")),
    ("rom-set-tag", re.compile(rb"\((?:En|Fr|De|Es|It|Ja|Nl|Pt|Sv|No|Da|Fi|Zh|Ko|Pl|Ru)(?:[,+](?:En|Fr|De|Es|It|Ja|Nl|Pt|Sv|No|Da|Fi|Zh|Ko|Pl|Ru))+\)")),
    ("rom-set-tag", re.compile(rb"(?<=[\w)\]] )\((?:U|E|J|JU|UE|EU|W|PD)\)(?=[ .\[]|$)", re.M)),
    ("rom-set-tag", re.compile(rb" \[(?:!|[abhotfp]\d{1,2})\]")),
    # an e-mail address; the GitHub noreply form, example domains and image-density names (a logo at @2x) pass
    ("email", re.compile(rb"\b[\w.+-]+@(?!users\.noreply\.github\.com\b)(?!example\.(?:com|org|net)\b)(?!\d+x\.)[\w-]+(?:\.[\w-]+)*\.[a-z]{2,}\b",
                         re.I)),
    # another repo of this project's organisation: only this repo's own names pass (the name is built in pieces so this file does not spell it)
    ("org-repo", re.compile(rb"\beter" rb"nal-mu/(?!(?:bios|reliabios)\b)[\w.-]+", re.I)),
]
# Numbered references: a section, an item, a dotted number that "gives" or names an item, steps or constants "of" a dotted
# number. Not checked in a licence text, which numbers its own sections.
# What a "steps 3 to 14 of N.N" reference counts (group 1 of the last rule keeps it).
OF_WHAT = (rb"\bsteps? \d+(?: (?:to|and) \d+)?|\b(?:constants?|values?|rules?|items?|tables?|lists?|parts?|cases?|rest|end|facts?"
           rb"|notes?|order)")
NUMBERED_REFS = [
    ("numbered-ref", re.compile(rb"(?<!MPL-2\.0 )\bsection \d", re.I)),   # a citation of the licence's own section passes
    ("numbered-ref", re.compile(rb"\(items? \d|\bitems? \d+(?:\.\d+)*\)", re.I)),
    ("numbered-ref", re.compile(rb"\((?:\d+\.)+\d+,? (?:items?|steps?|rules?|gives|says|lists?)\b", re.I)),
    ("numbered-ref", re.compile(b"(" + OF_WHAT + rb") of \d+\.\d+\b(?!\.?\d|%)", re.I)),
    ("numbered-ref", re.compile(rb"\(\d{2,}\.\d+\.\d+\)")),   # a three-part section number; this project's versions start with one digit
]
LICENCE_TEXT = re.compile(r"(?:^|/)(?:LICEN[CS]E|COPYING)(?:\.[a-z]+)?$|-OFL\.txt$")
FONT_FILE = re.compile(r"^branding/fonts/[^/]+\.(?:ttf|woff2)$")
# Rules a file is exempt from: a licence text numbers its own sections and names its author; a bundled font names its author.
EXEMPT = {"numbered-ref": (LICENCE_TEXT,), "email": (LICENCE_TEXT, FONT_FILE)}
# Text removed before the regex lists and the built-in patterns run: the BIOS file names a user installs and their region labels, and a
# CI action's name.
ALLOWED = re.compile(rb"\b(?:7800 BIOS|cv) \([UE]\)\.rom\b|`[\w.-]+\.bin` \((?:USA|Europe|Japan|Asia)\)|\bthe \([UEJ]\) BIOS\b"
                     rb"|attest-build-prove" rb"nance")


class ListError(Exception):
    pass


def dropped_paths(path):
    """A regex over the relative paths a list excludes (a *-drop-paths.txt list: one file or directory per line)."""
    with open(path, encoding="utf-8") as fh:
        paths = [l.strip().strip("/") for l in fh if l.strip() and not l.lstrip().startswith("#")]
    return re.compile("^(?:" + "|".join(re.escape(x) for x in paths) + ")(?:/|$)") if paths else re.compile(r"(?!)")


def lists_dir(root):
    """The extra-list directory, or None when none is named."""
    d = os.environ.get("RELIABIOS_TERMS")
    if not d:
        out = subprocess.run(["git", "-C", root, "config", "--get", "reliabios.terms"], capture_output=True, text=True)
        d = out.stdout.strip() if out.returncode == 0 else ""
    return os.path.expanduser(d) if d else None


FOLD = re.compile(rb"[^a-z0-9]+")


def fold(data):
    """Lowercased, every run of non-alphanumerics (non-ASCII bytes included) one space, padded with a space at each end."""
    return b" " + FOLD.sub(b" ", data.lower()).strip() + b" "


class Literal:
    """One literal entry. In text: the exact form anywhere (case-insensitive); on word edges its words with any non-alphanumeric run
    between them, or (two words or more) with none. In a binary: the exact form, also 16-bit byte-swapped, and
    UTF-16 in both byte orders."""

    def __init__(self, kind, n, term):
        self.kind, self.n = kind, n
        t = term.lower().encode("utf-8")
        self.exact = t
        words = fold(t).split()
        self.folded = b" " + b" ".join(words) + b" " if words else None
        joined = b"".join(words)
        self.joined = b" " + joined + b" " if len(words) > 1 else None
        self.wide = [term.lower().encode(enc) for enc in ("utf-16-le", "utf-16-be")]
        forms = [re.escape(t)]
        if words:
            forms.append(rb"(?<![a-z0-9])" + rb"[^a-z0-9]+".join(re.escape(w) for w in words) + rb"(?![a-z0-9])")
        if self.joined:
            forms.append(rb"(?<![a-z0-9])" + re.escape(joined) + rb"(?![a-z0-9])")
        self.rx = re.compile(b"|".join(b"(?:" + f + b")" for f in forms))

    def in_text(self, low, folded):
        return self.exact in low or (self.folded is not None and self.folded in folded) or (self.joined is not None and self.joined in folded)

    def in_binary(self, views):
        return any(self.exact in v for v in views) or any(w in views[0] for w in self.wide)


def read_literals(path, name):
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as e:
        raise ListError(f"{os.path.basename(path)}: not a JSON term list ({type(e).__name__})")
    if not isinstance(data, dict):
        raise ListError(f"{os.path.basename(path)}: not a JSON object")
    out = []
    for kind in sorted(data):
        terms = data[kind]
        if not isinstance(terms, list) or not all(isinstance(t, str) and t.strip() for t in terms):
            raise ListError(f"{os.path.basename(path)}: {kind} is not a list of strings")
        out += [Literal(kind, i + 1, t) for i, t in enumerate(terms)]
    return out


def read_regexes(path):
    """-> (first-line marker, [compiled regex]) for a *-terms.txt list: "advisory", "public-only" or ""."""
    try:
        with open(path, encoding="utf-8") as fh:
            lines = [l.strip() for l in fh]
        first = next((l for l in lines if l), "")
        mark = first.lower()[2:] if first.lower() in ("# advisory", "# public-only") else ""
        return mark, [re.compile(l.encode("utf-8"), re.I) for l in lines if l and not l.startswith("#")]
    except (OSError, UnicodeDecodeError, re.error) as e:
        raise ListError(f"{os.path.basename(path)}: not a list of regexes ({type(e).__name__})")


def load(require=False, method=False, root="."):
    """-> (literal rules, regex rules, notes). A literal rule is a Literal; a regex rule is (list, entry number, regex), entry 0
    for a built-in pattern."""
    literal, regex, notes = [], [], []
    d = lists_dir(root)
    require = require or d is not None
    names = sorted(os.listdir(d)) if d and os.path.isdir(d) else []
    json_lists = [n for n in names if n.endswith("-terms.json")]
    txt_lists = [n for n in names if n.endswith("-terms.txt")]
    for n in json_lists:
        literal += read_literals(os.path.join(d, n), n)
    hard, public_only = 0, []
    for n in txt_lists:
        mark, rxs = read_regexes(os.path.join(d, n))
        advisory = mark == "advisory"
        hard += not advisory
        if advisory and not method:
            continue
        regex += [(n[: -len(".txt")], i + 1, rx) for i, rx in enumerate(rxs)]
        if mark == "public-only":
            public_only.append(n[: -len(".txt")])
    drops = [os.path.join(d, n) for n in names if n.endswith("-drop-paths.txt")]
    for name in public_only:
        EXEMPT[name] = tuple(dropped_paths(p) for p in drops)   # the paths a list excludes are exempt from a public-only list
    if not json_lists or not hard:
        if require:
            raise ListError("extra term lists missing")
        notes.append("no extra term lists, built-in patterns only")
    regex += [(name, 0, rx) for name, rx in BUILTIN + NUMBERED_REFS]
    return literal, regex, notes


def tracked(root):
    out = subprocess.run(["git", "-C", root, "ls-files", "-z"], capture_output=True, check=True).stdout
    return [f.decode("utf-8", "surrogateescape") for f in out.split(b"\0") if f]


def swapped(data):
    """The two 16-bit byte-swapped views of `data` (from offset 0 and from offset 1)."""
    out = []
    for start in (0, 1):
        b = bytearray(data[start:])
        if len(b) % 2:
            b = b[:-1]
        b[0::2], b[1::2] = b[1::2], b[0::2]
        out.append(bytes(b))
    return out


PRINTABLE = re.compile(rb"[\x20-\x7e]{4,}")
WIDE = [(re.compile(rb"(?:[\x20-\x7e]\x00){4,}"), 0), (re.compile(rb"(?:\x00[\x20-\x7e]){4,}"), 1)]


def printable_runs(data):
    """The printable runs of a binary, one per line: ASCII runs of 4 or more, and UTF-16 runs (both byte orders) as ASCII, in the
    bytes as they are and in both 16-bit byte-swapped views."""
    runs = []
    for view in [data] + swapped(data):
        runs += PRINTABLE.findall(view)
        runs += [m.group(0)[k::2] for rx, k in WIDE for m in rx.finditer(view)]
    return b"\n".join(runs)


def text_hits(data, literal, regex):
    """-> [(line, rule label)] for a text."""
    out = []
    low = data.lower()
    folded = fold(data)
    for t in literal:
        if t.in_text(low, folded):
            lines = sorted({data.count(b"\n", 0, m.start()) + 1 for m in t.rx.finditer(low)}) or [0]
            out += [(line, f"{t.kind} term #{t.n}") for line in lines]
    kept = ALLOWED.sub(lambda m: b"_" * len(m.group(0)), data)
    for kind, n, rx in regex:
        for m in rx.finditer(kept):
            out.append((data.count(b"\n", 0, m.start()) + 1, f"{kind} term #{n}" if n else kind))
    return out


def scan(f, data, literal, regex, binary):
    if binary:
        views = [data.lower()] + [v.lower() for v in swapped(data)]
        bad = [f"{f}: binary holds {t.kind} term #{t.n}" for t in literal if t.in_binary(views)]
        return bad + [f"{f}: binary text holds {label}" for _, label in text_hits(printable_runs(data), literal, regex)]
    return [f"{f}:{line}: {label}" for line, label in text_hits(data, literal, regex)]


def hits(root, files, literal, regex):
    bad = []
    for f in files:
        rules = [r for r in regex if not any(rx.search(f) for rx in EXEMPT.get(r[0], ()))]
        name = f.encode("utf-8", "surrogateescape")
        low, folded = name.lower(), fold(name)
        for t in literal:
            if t.in_text(low, folded):
                bad.append(f"{f}: path holds {t.kind} term #{t.n}")
        for kind, n, rx in rules:
            if rx.search(ALLOWED.sub(b"_", name)):
                bad.append(f"{f}: path holds {kind} term #{n}" if n else f"{f}: path holds a {kind}")
        try:
            with open(os.path.join(root, f), "rb") as fh:
                data = fh.read()
        except OSError:
            continue
        bad += scan(f, data, literal, rules, b"\0" in data[:8000])
    return sorted(set(bad))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", default=".")
    ap.add_argument("--require", action="store_true", help="a missing list is an error, not a skip")
    ap.add_argument("--method", action="store_true", help="also check the advisory lists")
    a = ap.parse_args(argv)
    try:
        literal, regex, notes = load(a.require, a.method, a.root)
    except ListError as e:
        print(f"terms: {e}", file=sys.stderr)
        return 2
    for n in notes:
        print(f"terms: {n}", file=sys.stderr)
    bad = hits(a.root, tracked(a.root), literal, regex)
    for b in bad:
        print(b, file=sys.stderr)
    print(f"terms: {len(bad)} hit(s)" if bad else "terms: ok", file=sys.stderr)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
