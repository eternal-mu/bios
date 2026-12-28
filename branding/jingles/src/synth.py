# SPDX-License-Identifier: MPL-2.0
"""The modern voicing as plain 16-bit samples, for the chips that play samples. The standard library only: a BIOS build needs nothing more than Python.

The notes are render.py's (the same partials, envelopes and times, held to it by test_render.py); what it adds behind them (a room, a closing low-pass, a
loudness target) is left out, and the whole is faded to silence by `seconds`, inside the startup picture's hold. The score's beat names are read on the beats
of the picture that is on screen (BEATS: the brand's Grow, word at 0.6 s), not on the modern video's."""
import math

from score import ATTACK, REL_TAU, RING, at, hz, load, release_len

PEAK = 0.45          # of full scale: about as loud as the other systems
BEATS = "retro"      # the picture the startups draw now (score.BEATS); "modern" once one draws the modern animation
FADE = 0.3           # s: the fade that ends the sound


def note(f, n, e, voice, rate):
    """One modern note: n samples of its `len`, plus its release tail. render.soft_note, one sample at a time."""
    total = n + int(round(release_len() * rate))
    phase = 2 * math.pi * ((f * 0.6180339887) % 1)
    taper = min(total, int(0.01 * rate))
    out = []
    for i in range(total):
        t = i / rate
        w = 2 * math.pi * f * t + phase
        if voice == "pad":
            s = (math.sin(w) + 0.3 * math.sin(w * 1.0015) + 0.12 * math.sin(2 * w)) / 1.42
        elif voice == "bell":
            s = math.sin(w + 0.7 * math.exp(-t / 0.08) * math.sin(w)) + 0.1 * math.exp(-t / 0.12) * math.sin(2.76 * w)
        elif voice == "pluck":
            s = math.sin(w) + 0.2 * math.exp(-t / 0.04) * math.sin(2 * w)
        else:
            raise ValueError("unknown modern voice %r" % voice)
        env = envelope(t, n / rate, e, voice)
        if i >= total - taper:
            env *= 0.5 + 0.5 * math.cos(math.pi * (i - (total - taper) + 1) / taper)
        out.append(s * env * e["level"])
    return out


def envelope(t, held, e, voice):
    """A note's level (0 to 1) `t` seconds after it strikes, `held` seconds long before its release."""
    attack = e.get("attack", ATTACK[voice])
    env = 0.5 - 0.5 * math.cos(math.pi * min(1.0, t / attack)) if attack > 0 else 1.0
    env *= math.exp(-t / e.get("ring", RING[voice]))
    return env * math.exp(-(t - held) / REL_TAU) if t > held else env


def _mix(rate, seconds):
    """The score's notes summed and faded, before the level is set."""
    mix = [0.0] * int(round(seconds * rate))
    for e in load("converge")["modern"]:
        start = int(round(at(e["start"], BEATS) * rate))
        if start >= len(mix):
            continue
        for i, v in enumerate(note(hz(e["pitch"], e.get("cents", 0)), int(round(e["len"] * rate)), e, e["voice"], rate)[:len(mix) - start]):
            mix[start + i] += v
    fade = int(round(FADE * rate))
    for i in range(fade):
        mix[len(mix) - fade + i] *= 0.5 + 0.5 * math.cos(math.pi * (i + 1) / fade)
    return mix


def modern(rate, seconds):
    """[int], `seconds` long: the modern score, the last FADE seconds fading to 0."""
    mix = _mix(rate, seconds)
    top = max(map(abs, mix))
    return [int(round(v * PEAK * 32767 / top)) for v in mix]


def envelopes(fps, seconds, rate=22050):
    """[(event, start frame, [amplitude of full scale at each frame from 0])]: the same notes for a chip that plays one short wave a note and sets its level
    once a frame. Levels are scaled as modern() scales its sample, so both sound as loud."""
    gain = PEAK / max(map(abs, _mix(rate, seconds)))
    frames, out = int(round(seconds * fps)), []
    for e in load("converge")["modern"]:
        start = int(round(at(e["start"], BEATS) * fps))
        line = [0.0] * frames
        for k in range(start, frames):
            left = seconds - (k + 0.5) / fps
            fade = 0.5 - 0.5 * math.cos(math.pi * max(0.0, left) / FADE) if left < FADE else 1.0
            line[k] = envelope((k - start + 0.5) / fps, e["len"], e, e["voice"]) * fade * e["level"] * gain
        out.append((e, start, line))
    return out


def lines():
    """[(voice, pitch, start s, len s)]: the falling line (sq1) and the climbing one (sq2) as the modern score plays them, for the recording checks. The last
    note of each is the word's: the bell's D5 and the pad's D4."""
    score = load("converge")["modern"]
    plucks = [e for e in score if e["voice"] == "pluck"]
    last = [next(e for e in score if e["voice"] == v and e["pitch"] == p) for v, p in (("bell", "D5"), ("pad", "D4"))]
    falling, climbing = plucks[:len(plucks) // 2], plucks[len(plucks) // 2:]
    return [(voice, e["pitch"], at(e["start"], BEATS), e["len"]) for voice, line in (("sq1", falling + last[:1]), ("sq2", climbing + last[1:])) for e in line]
