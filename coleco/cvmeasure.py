#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
"""cvmeasure: the T-state cost of one call of the open BIOS image, measured on the headless core (tools/cvrun) through the call-test cartridge.

  cvmeasure.py IMAGE            prints every scenario of TARGETS: measured, target, difference

It runs this repo's own image. A call's cost is measured as the CALL's first fetch to the end of the RET
(CALL and RET included, the console's one wait state per opcode fetch included): the time between the cart's two markers,
minus the same span for a callee that is a bare RET, plus the 29 T-states of a CALL and a RET.
"""
import os
import subprocess
import sys
import tempfile
import json

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "tools", "cvcase"))
import cvcase  # noqa: E402

CART = os.path.join(ROOT, "testcarts", "coleco", "prebuilt", "coleco-calltest.rom")
CVRUN = os.environ.get("CVRUN") or os.path.join(os.path.expanduser("~"), ".cache", "reliabios", "gearcoleco", "bin", "cvrun")
RET_COST = 29          # CALL nn (17) + RET (10) and one wait state each


def symbols():
    """Jump-table slot names and the fixed-address entry points, name -> address, from coleco/pins.toml."""
    import tomllib
    with open(os.path.join(HERE, "pins.toml"), "rb") as f:
        cfg = tomllib.load(f)
    out = {}
    for p in cfg.get("pin", []):
        out.setdefault(p["name"], p["slot"])
    for s in cfg.get("symbol", []):
        out.setdefault(s["name"], s["address"])
    return out


def available():
    return os.path.exists(CVRUN) and os.path.exists(CART)


def _tstates(image, rom, marker, frames=60):
    with tempfile.TemporaryDirectory() as d:
        cart, out = os.path.join(d, "c.rom"), os.path.join(d, "o.json")
        with open(cart, "wb") as f:
            f.write(rom)
        r = subprocess.run([CVRUN, "--bios", image, "--cart", cart, "--out", out, "--until", str(marker), "--max-frames", str(frames)], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError("cvrun failed: " + r.stderr.strip()[:200])
        with open(out) as f:
            return json.load(f)["tstates"]


def bare_ret(image):
    """The address of a C9 byte in the image's code: a call there is a bare RET."""
    with open(image, "rb") as f:
        data = f.read()
    return data.index(b"\xC9", 0x0B00)


def span(image, rom, frames=60):
    return _tstates(image, rom, 2, frames) - _tstates(image, rom, 1, frames)


def measure(image, call, regs=None, presets=(), base=None, frames=60):
    """T-states of `call` (a jump-table name or an address) with the registers and RAM presets, CALL and RET included."""
    with open(CART, "rb") as f:
        cart = f.read()
    table = symbols()
    if base is None:
        base = span(image, cvcase.patch(cart, cvcase.case_block(bare_ret(image), {}, 0, None, [])))
    block = cvcase.case_block(cvcase.resolve_call(call, table), regs or {}, 0, None, list(presets))
    return span(image, cvcase.patch(cart, block), frames) - base + RET_COST


# Scenario: (name, call, regs, presets, target T-states). The targets are the required costs for the inputs each one names.
SRC = 0x7100
TARGETS = [
    ("WRITE_VRAM 1", "WRITE_VRAM", {"bc": 1, "de": 0x1000, "hl": SRC}, [], 231),
    ("WRITE_VRAM 2", "WRITE_VRAM", {"bc": 2, "de": 0x1000, "hl": SRC}, [], 231 + 39),
    ("WRITE_VRAM 40", "WRITE_VRAM", {"bc": 40, "de": 0x1000, "hl": SRC}, [], 231 + 39 * 39),
    ("READ_VRAM 1", "READ_VRAM", {"bc": 1, "de": 0x1000, "hl": SRC}, [], 162),
    ("READ_VRAM 40", "READ_VRAM", {"bc": 40, "de": 0x1000, "hl": SRC}, [], 162 + 39 * 39),
    ("FILL_VRAM 1", "FILL_VRAM", {"af": 0x0000, "hl": 0x1000, "de": 1}, [], 178),
    ("FILL_VRAM 40", "FILL_VRAM", {"af": 0x0000, "hl": 0x1000, "de": 40}, [], 178 + 47 * 39),
    ("WRITE_REGISTER", "WRITE_REGISTER", {"bc": 0x0701}, [], 131),
    ("WRITE_REGISTER r0", "WRITE_REGISTER", {"bc": 0x0001}, [], 131),
    ("WRITE_REGISTER r1", "WRITE_REGISTER", {"bc": 0x0180}, [], 131),
    ("READ_REGISTER", "READ_REGISTER", {}, [], 49),
    ("RAND_GEN", "RAND_GEN", {}, [], 152),
    ("CONTROLLER_SCAN", "CONTROLLER_SCAN", {}, [], 219),
    ("UPDATE_SPINNER", "UPDATE_SPINNER", {}, [], 118),
    ("DECODER seg0", "DECODER", {"hl": 0x0000}, [], 250),
    ("DECODER seg1", "DECODER", {"hl": 0x0001}, [], 242),
    ("POLLER", "POLLER", {}, [(0x7300, bytes(12))], 407),
    ("INIT_TABLE", "INIT_TABLE", {"af": 0x0200, "hl": 0x1800}, [], 774),
    ("MODE_1", "MODE_1", {}, [], 4305),
    ("LOAD_ASCII", "LOAD_ASCII", {}, [], 32257),
    ("PUT_VRAM t3 8", "PUT_VRAM", {"af": 0x0300, "de": 0x0010, "hl": SRC, "iy": 1}, [], 1208),
    ("PUT_VRAM t2 32", "PUT_VRAM", {"af": 0x0200, "de": 0x0000, "hl": SRC, "iy": 32}, [], 1827),
    ("WR_SPR_NM_TBL 8", "WR_SPR_NM_TBL", {"af": 0x0800}, [], 2569),
    ("INIT_SPR_ORDER 8", "INIT_SPR_ORDER", {"af": 0x0800}, [], 371),
    ("TIME_MGR", "TIME_MGR", {}, [], 106),
    ("TURN_OFF_SOUND", "TURN_OFF_SOUND", {}, [], 245),
    ("DECLSN", "DECLSN", {"af": 0x1200}, [], 105),
    ("CALC_OFFSET", "CALC_OFFSET", {"de": 0x0102, "hl": 0x0000}, [], 193),
    ("PX_TO_PTRN_POS", "PX_TO_PTRN_POS", {"de": 0x0102, "hl": 0x0000}, [], 151),
]


def main(argv):
    if len(argv) != 2 or not available():
        print(__doc__, file=sys.stderr)
        return 2
    base = None
    for name, call, regs, presets, target in TARGETS:
        t = measure(argv[1], call, regs, presets, base)
        print("%-20s measured %6d  target %6d  %+d" % (name, t, target, t - target))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
