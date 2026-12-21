# SPDX-License-Identifier: MPL-2.0
"""Writes the ld65 config for the FDS BIOS: fds.cfg with one fixed-address segment per [[symbol]] of pins.toml in place of the #@PINNED@ line.

    gen_layout.py <fds.cfg> <pins.toml> <out.cfg>

Stdlib only. Fails (exit 1) on a pins file with no symbols, a repeated name or address, a symbol outside $E000-$FFF9, or a template without the marker.
"""
import re
import sys
import tomllib

MARKER = "#@PINNED@"
LOW, HIGH = 0xE000, 0xFFF9


def pinned_lines(pins: dict) -> list[str]:
    symbols = pins.get("symbol", [])
    if not symbols:
        raise ValueError("pins.toml has no [[symbol]] entries")
    names, addrs = set(), set()
    for s in symbols:
        name, addr = s["name"], s["address"]
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
            raise ValueError("not a segment name: %r" % name)
        if name in names or addr in addrs:
            raise ValueError("%s: name or address given twice" % name)
        if not LOW <= addr <= HIGH:
            raise ValueError("%s: $%04X is outside $%04X-$%04X" % (name, addr, LOW, HIGH))
        names.add(name)
        addrs.add(addr)
    return ["    %s: load = ROM, type = ro, start = $%04X;" % (s["name"], s["address"]) for s in sorted(symbols, key=lambda s: s["address"])]


def render(template: str, pins: dict) -> str:
    lines = template.splitlines()
    if sum(1 for ln in lines if ln.strip() == MARKER) != 1:
        raise ValueError("the template needs exactly one %s line" % MARKER)
    out = []
    for ln in lines:
        out.extend(pinned_lines(pins) if ln.strip() == MARKER else [ln])
    return "\n".join(out) + "\n"


def main(argv: list[str]) -> int:
    if len(argv) != 4:
        print(__doc__, file=sys.stderr)
        return 2
    try:
        with open(argv[1], encoding="utf-8") as f:
            template = f.read()
        with open(argv[2], "rb") as f:
            pins = tomllib.load(f)
        text = render(template, pins)
    except (OSError, ValueError, KeyError, tomllib.TOMLDecodeError) as e:
        print("gen_layout: %s" % e, file=sys.stderr)
        return 1
    with open(argv[3], "w", encoding="utf-8") as f:
        f.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
