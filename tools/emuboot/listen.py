# SPDX-License-Identifier: MPL-2.0
"""What a recording of a startup must sound like: the jingle's notes at their pitch and time, nothing clipped, a comfortable level and silence after
the hand-off. Works on the samples only, never on sound registers. Pure Python. Nothing here plays anything.

`notes` are (name, start in seconds from the first note, length in seconds, frequency): the first note's sound is time 0."""
from __future__ import annotations

import cmath
import math
from typing import List, Optional, Sequence, Tuple

CENTS = 30              # how far a note may be off
SPAN, STEP = 120, 5     # the search around a note, in cents
AUDIBLE = 0.004         # of full scale: below this is silence
QUIET = 0.01            # what may remain after the hand-off (a core's output filter settling)
LEVEL = (0.06, 0.75)    # the peak of the whole jingle, of full scale: about a game's music, never near full scale
WINDOW = 0.12           # the longest stretch of a note that is measured
HELD = 6                # 10 ms windows of sound in a row before it counts as having started


def onset(samples: Sequence[float], rate: int) -> Optional[float]:
    """Where sound starts and stays for HELD 10 ms windows: a core's power-on click, or a step its output filter is still settling from, is not a note."""
    w = rate // 100
    held = 0
    for k in range(len(samples) // w):
        seg = samples[k * w:(k + 1) * w]
        held = held + 1 if max(seg) - min(seg) > 2 * AUDIBLE else 0
        if held == HELD:
            first = (k - HELD + 1) * w
            return next(i for i in range(first, first + w) if abs(samples[i] - samples[first]) > AUDIBLE or abs(samples[first]) > AUDIBLE) / rate
    return None


def _amplitude(seg: Sequence[float], rate: int, f: float) -> float:
    """The amplitude of the sine at f in seg (Hann window, Goertzel)."""
    n = len(seg)
    w = 2 * math.pi * f / rate
    coeff = 2 * math.cos(w)
    s1 = s2 = 0.0
    total = 0.0
    for i, x in enumerate(seg):
        h = 0.5 - 0.5 * math.cos(2 * math.pi * i / (n - 1))
        total += h
        s1, s2 = x * h + coeff * s1 - s2, s1
    return 2 * abs(s1 - cmath.exp(-1j * w) * s2) / total


def pitch(seg: Sequence[float], rate: int, expected: float) -> Tuple[float, float]:
    """(cents off `expected`, amplitude) of the strongest tone within SPAN cents of it."""
    offsets = range(-SPAN, SPAN + 1, STEP)
    amps = [_amplitude(seg, rate, expected * 2 ** (c / 1200)) for c in offsets]
    i = max(range(len(amps)), key=amps.__getitem__)
    cents = -SPAN + i * STEP
    if 0 < i < len(amps) - 1:                            # a parabola through the peak and its neighbours
        a, b, c = amps[i - 1], amps[i], amps[i + 1]
        if a - 2 * b + c:
            cents += STEP * 0.5 * (a - c) / (a - 2 * b + c)
    return cents, amps[i]


def check(samples: Sequence[float], rate: int, notes: List[tuple], quiet_from: Optional[float] = None) -> List[Tuple[str, bool, str]]:
    """[(check, ok, detail)]. `quiet_from`: seconds from the first note after which there is silence."""
    start = onset(samples, rate)
    if start is None:
        return [("sound", False, "the recording is silent")]
    peak = max(map(abs, samples))
    out = [("sound", True, "first at %.3f s" % start)]
    for name, on, length, f in notes:
        span = max(0.05, min(length, WINDOW))

        def cut(a: float, b: float) -> Sequence[float]:
            return samples[max(0, int((start + a) * rate)):int((start + b) * rate)]

        seg = cut(on + 0.008, on + span)
        if len(seg) < 0.03 * rate:
            out.append((name, False, "the recording ends before the note"))
            continue
        cents, amp = pitch(seg, rate, f)
        before = 0.0
        if on >= 0.02:
            w = min(span, on) - 0.008
            before = _amplitude(cut(on - w - 0.006, on - 0.006), rate, f * 2 ** (cents / 1200))
        ok = abs(cents) <= CENTS and amp >= max(0.006, 0.03 * peak) and before <= 0.6 * amp
        out.append((name, ok, "%+.0f cents at %.3f s, amplitude %.3f (%.3f before it)" % (cents, on, amp, before)))
    out.append(("not clipped", peak < 0.995, "peak %.3f" % peak))
    out.append(("level", LEVEL[0] <= peak <= LEVEL[1], "peak %.3f of full scale (%.1f dBFS)" % (peak, 20 * math.log10(peak))))
    if quiet_from is not None:
        rest = max(map(abs, samples[int((start + quiet_from) * rate):]), default=0.0)
        out.append(("silent after", rest < QUIET, "%.4f after %.2f s" % (rest, quiet_from)))
    return out
