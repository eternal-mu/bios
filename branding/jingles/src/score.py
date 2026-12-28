# SPDX-License-Identifier: MPL-2.0
"""What the renderer (render.py) and the chip exporter (export.py) share: the score, its beats and the chips' pitch and level steps.

Standard library only: the BIOS builds run export.py, and they need no numpy."""
import json, math, os, re

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

# The Grow animation's beats, from branding/options/src/make_options.py (test_render.py checks they still match):
# retro frame(): bar i grows from i*0.08 for 0.3 s with an ease-out; the word fades up in 4 steps of 0.125 s from WORD_T.
# modern_boot(): bar i grows from 0.1 + i*0.1 for 0.55 s; the word fades and rises from 0.85 for 0.5 s.
BEATS = {
    "retro": {"bar0": 0.0, "bar1": 0.08, "bar2": 0.16, "bar3": 0.24, "settle": 0.54, "word": 0.6, "word_end": 0.975},
    "modern": {"bar0": 0.1, "bar1": 0.2, "bar2": 0.3, "bar3": 0.4, "settle": 0.95, "word": 0.85, "word_end": 1.35},
}

SN_CLK = 3579545           # ColecoVision SN76489: f = clk / (32 N), N 1..1023
YM_CLK = 8000000           # Neo Geo YM2610: SSG f = clk / (64 TP), TP 1..4095; FM f = fnum * 2^(block-1) * clk/144 / 2^20
SQUARES = ("sq1", "sq2", "sq3")
FMS = ("fm1", "fm2", "fm3", "fm4")
NOTE = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}



def hz(pitch, cents=0.0):
    m = re.fullmatch(r"([A-G])(#|b)?(-?\d)", pitch)
    if not m:
        raise ValueError(f"bad pitch {pitch!r}")
    midi = 12 * (int(m.group(3)) + 1) + NOTE[m.group(1)] + {"#": 1, "b": -1, None: 0}[m.group(2)]
    return 440.0 * 2 ** ((midi - 69 + cents / 100) / 12)


def at(start, look):
    if isinstance(start, (int, float)):
        return float(start)
    m = re.fullmatch(r"(\w+)([+-][\d.]+)?", start)
    if not m or m.group(1) not in BEATS[look]:
        raise ValueError(f"bad start {start!r}")
    return BEATS[look][m.group(1)] + float(m.group(2) or 0)


# --- the modern synth's constants (render.py and synth.py) ---------------------------------------------------------

REL_TAU = 0.15          # s, exponential release time constant after a note's len
REL_DB = -62.0          # a release is rendered until it is this far down, then a 10 ms raised cosine takes it to 0
ATTACK = {"pad": 0.15, "bell": 0.012, "pluck": 0.006}      # s, the raised-cosine attack
RING = {"pad": 1.8, "bell": 1.3, "pluck": 0.35}            # s, the exponential decay while the note is held


def release_len():
    return REL_TAU * math.log(10 ** (-REL_DB / 20))


# --- chip quantization -------------------------------------------------------------------------------------------

def sn_period(f):
    n = round(SN_CLK / (32 * f))
    if not 1 <= n <= 1023:
        raise ValueError(f"{f:.1f} Hz is outside the SN76489 range (N={n})")
    return n


def ssg_period(f):
    tp = round(YM_CLK / (64 * f))
    if not 1 <= tp <= 4095:
        raise ValueError(f"{f:.1f} Hz is outside the SSG range (TP={tp})")
    return tp


def fm_fnum(f, clk=YM_CLK):
    """(fnum, block) with the largest F-number under 2048: the finest pitch step the chip offers. `clk` for the chip's relatives."""
    for block in range(8):
        fnum = round(f * 144 * 2 ** 20 / clk / 2 ** (block - 1))
        if fnum < 2048:
            return fnum, block
    raise ValueError(f"{f:.1f} Hz is above the FM range")


def atten_db(level):
    """A 0..1 level as the chip's 4-bit attenuation, in 2 dB steps (0 = loudest, 15 = off); returns steps."""
    if level <= 0:
        return 15
    return min(15, max(0, round(-20 * math.log10(level) / 2)))


def load(name):
    with open(os.path.join(ROOT, f"{name}.json")) as f:
        return json.load(f)


def names():
    return sorted(p[:-5] for p in os.listdir(ROOT) if p.endswith(".json"))
