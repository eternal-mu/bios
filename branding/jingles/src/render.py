#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
"""reliaBIOS boot jingles renderer (MPL-2.0). Pure Python + numpy: no samples, no sound packs.

  python3 branding/jingles/src/render.py [name ...]     renders every branding/jingles/*.json (or the named ones)

Writes, per jingle, three renders into branding/jingles/audio/:
  <name>-ym2610.{wav,ogg}   retro: YM2610 SSG squares + noise, plus its FM (Neo Geo, 8 MHz)
  <name>-sn76489.{wav,ogg}  retro: the same score without the FM events, on an SN76489 (ColecoVision, 3.579545 MHz)
  <name>-modern.{wav,ogg}   modern: a warm, soft synth in a small room, length + MODERN_TAIL long
48 kHz mono, 16-bit WAV and Ogg (ffmpeg with libopus). Retro: peak-normalized to -3 dBFS. Modern: -16 LUFS
integrated, true peak at most -6.5 dBFS, every tail decayed below -60 dBFS before the file ends.

The retro renders only use what the chips can do: every pitch is snapped to the chip's divider (SN76489 10-bit N,
SSG 12-bit TP, FM 11-bit F-number + block), every level to its 4-bit attenuation steps, square volumes move once a
frame (a sound driver's software envelope, 60 Hz), and each channel plays one note at a time.

Score format (branding/jingles/<name>.json):
  {"title", "idea", "length": {"retro": s, "modern": s},
   "retro":  [event...],   voices sq1 sq2 sq3 noise (both chips) and fm1..fm4 (YM2610 only)
   "modern": [event...]}   voices pad bell pluck
  event = {"voice", "pitch": "Eb4" (noise: "hi"|"mid"|"lo"), "start": 0.12 | "bar2" | "word+0.1",
           "len": s, "level": 0..1, optional "decay": frames per 2 dB step (retro squares, default 4), "cents"}
  Beats ("bar0".."bar3", "settle", "word", "word_end") are the Grow animation's, per look (BEATS below).
"""
import json, math, os, re, shutil, subprocess, sys, wave
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import measure  # noqa: E402
from score import (ATTACK, BEATS, FMS, REL_DB, REL_TAU, RING, SN_CLK, SQUARES, release_len, YM_CLK, at, atten_db, fm_fnum, hz, load, names,  # noqa: E402
                   sn_period, ssg_period)

SR = 48000
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))
AUDIO = os.path.join(ROOT, "audio")
PEAK_DBFS = -3.0
FRAME = 1 / 60

CHIPS = ("ym2610", "sn76489")
MODERN = ("pad", "bell", "pluck")
def chip_hz(f, chip, voice):
    if voice in FMS:
        fnum, block = fm_fnum(f)
        return fnum * 2 ** (block - 1) * YM_CLK / 144 / 2 ** 20
    if chip == "sn76489":
        return SN_CLK / (32 * sn_period(f))
    return YM_CLK / (64 * ssg_period(f))


# --- oscillators -------------------------------------------------------------------------------------------------

def polyblep(t, dt):
    out = np.zeros_like(t)
    a = t < dt
    x = t[a] / dt
    out[a] = x + x - x * x - 1
    b = t > 1 - dt
    x = (t[b] - 1) / dt
    out[b] = x * x + x + x + 1
    return out


def square(f, n, phase0=0.0):
    dt = f / SR
    t = (phase0 + dt * np.arange(n)) % 1.0
    s = np.where(t < 0.5, 1.0, -1.0)
    return s + polyblep(t, dt) - polyblep((t + 0.5) % 1.0, dt)


def lfsr_noise(n, shift_hz, bits=15, taps=(0, 1), seed=1):
    """Chip-style white noise: a linear feedback shift register clocked at shift_hz, held between shifts."""
    steps = int(n * shift_hz / SR) + 2
    reg, out = seed, np.empty(steps)
    for i in range(steps):
        out[i] = 1.0 if reg & 1 else -1.0
        fb = ((reg >> taps[0]) ^ (reg >> taps[1])) & 1
        reg = (reg >> 1) | (fb << (bits - 1))
    idx = (np.arange(n) * shift_hz / SR).astype(int)
    return out[idx]


NOISE_RATE = {  # shift clock per noise setting; SN76489: clk/512, /1024, /2048; SSG: NP 4, 10, 24 (clk/(64*NP))
    "sn76489": {"hi": SN_CLK / 512, "mid": SN_CLK / 1024, "lo": SN_CLK / 2048},
    "ym2610": {"hi": YM_CLK / (64 * 4), "mid": YM_CLK / (64 * 10), "lo": YM_CLK / (64 * 24)},
}


def stepped_env(e, n):
    """Per-frame software envelope: start at the event's attenuation, one 2 dB step down every `decay` frames."""
    a0, decay = atten_db(e["level"]), e.get("decay", 4)
    frames = np.arange(n) * (1 / SR) / FRAME
    steps = np.minimum(15, a0 + (frames // decay).astype(int))
    return np.where(steps >= 15, 0.0, 10 ** (-2 * steps / 20))


def fm_voice(f, n, e):
    """Two operators of a YM2610 channel (modulator -> carrier, the other pair muted): a struck, decaying bell/bass.
    The modulation index and the carrier level fall with hardware-style exponential (dB-linear) decays."""
    t = np.arange(n) / SR
    ratio = e.get("ratio", 2.0)
    index = e.get("index", 2.5) * np.exp(-t / e.get("bright", 0.18))
    mod = np.sin(2 * np.pi * f * ratio * t)
    car = np.sin(2 * np.pi * f * t + index * mod)
    tl = 10 ** (-2 * atten_db(e["level"]) / 20)  # total level also on a 4-bit-ish grid for parity with the SSG
    attack = np.minimum(1.0, t / 0.004)
    release = np.minimum(1.0, (n - np.arange(n)) / (0.02 * SR))  # key-off: a fast release, no click
    return car * tl * attack * release * np.exp(-t / e.get("ring", 0.45))


# --- modern synth ------------------------------------------------------------------------------------------------
# Warm and soft: few upper partials, raised-cosine attacks, and a long exponential release after each note's `len`
# that is rendered out in full (to below -60 dB), never cut. The file runs MODERN_TAIL past the score's length so the
# last chord, the room and the closing low-pass all decay to silence before it ends.

MODERN_TAIL = 0.6       # s of tail after the score's length: the file is length + MODERN_TAIL long
LUFS_TARGET = -16.0     # integrated loudness of a modern render
TRUE_PEAK_MAX = -6.3    # dBFS; true-peak ceiling (0.3 dB under the -6 dBTP target: margin for the lossy encode)


def modern_env(n, n_rel, attack, ring):
    """Raised-cosine attack, exponential decay (`ring`), then the release for n_rel samples after the note's n."""
    t = np.arange(n + n_rel) / SR
    env = 0.5 - 0.5 * np.cos(np.pi * np.minimum(1.0, t / attack)) if attack > 0 else np.ones_like(t)
    env *= np.exp(-t / ring)
    env[n:] *= np.exp(-(t[n:] - t[n]) / REL_TAU)
    k = min(len(env), int(0.01 * SR))
    env[-k:] *= 0.5 + 0.5 * np.cos(np.pi * np.arange(1, k + 1) / k)  # last 10 ms (already below REL_DB) to 0
    return env


def soft_note(f, n, e, voice):
    """One modern note: n samples of `len`, plus its release tail."""
    n_rel = int(round(release_len() * SR))
    t = np.arange(n + n_rel) / SR
    w = 2 * np.pi * f * t + 2 * np.pi * ((f * 0.6180339887) % 1)  # a per-pitch start phase: chord notes don't peak together
    if voice == "pad":  # a sine, a quieter one a few cents up (slow, shallow beating) and a soft octave
        s = (np.sin(w) + 0.3 * np.sin(w * 1.0015) + 0.12 * np.sin(2 * w)) / 1.42
        ring = e.get("ring", RING["pad"])
    elif voice == "bell":  # soft mallet: harmonic FM that settles to a sine, one quick inharmonic shimmer
        s = np.sin(w + 0.7 * np.exp(-t / 0.08) * np.sin(w)) + 0.1 * np.exp(-t / 0.12) * np.sin(2.76 * w)
        ring = e.get("ring", RING["bell"])
    elif voice == "pluck":  # sine with a short, quiet second harmonic
        s = np.sin(w) + 0.2 * np.exp(-t / 0.04) * np.sin(2 * w)
        ring = e.get("ring", RING["pluck"])
    else:
        raise ValueError(f"unknown modern voice {voice!r}")
    return s * modern_env(n, n_rel, e.get("attack", ATTACK[voice]), ring) * e["level"]


def room(x, rt60=0.6, wet=0.14, predelay=0.012):
    """A small, dark room: x convolved with exponentially decaying, low-passed noise (seeded, so renders repeat)."""
    n = int(rt60 * SR)
    t = np.arange(n) / SR
    ir = np.random.default_rng(11).standard_normal(n) * 10 ** (-3 * t / rt60)  # -60 dB at rt60
    a = math.exp(-2 * math.pi * 2500 / SR)
    for i in range(1, n):  # one-pole low-pass at 2.5 kHz: the walls eat the highs
        ir[i] = (1 - a) * ir[i] + a * ir[i - 1]
    ir[:int(0.004 * SR)] *= np.linspace(0, 1, int(0.004 * SR))
    ir /= math.sqrt((ir ** 2).sum())
    ir = np.concatenate([np.zeros(int(predelay * SR)), ir])
    m = len(x) + len(ir) - 1
    nfft = 1 << (m - 1).bit_length()
    wet_sig = np.fft.irfft(np.fft.rfft(x, nfft) * np.fft.rfft(ir, nfft), nfft)[:len(x)]
    return x + wet * wet_sig


def closing_lowpass(x, t0, f0=9000.0, f1=1200.0):
    """One-pole low-pass, open (f0) until t0, then closing exponentially to f1 at the end of the file."""
    n0, n = int(t0 * SR), len(x)
    fc = np.full(n, f0)
    fc[n0:] = f0 * (f1 / f0) ** (np.arange(n - n0) / max(1, n - n0 - 1))
    a = np.exp(-2 * np.pi * fc / SR)
    y, prev = np.empty_like(x), 0.0
    for i in range(n):
        prev = (1 - a[i]) * x[i] + a[i] * prev
        y[i] = prev
    return y


# --- scores ------------------------------------------------------------------------------------------------------

def validate(score, name="score"):
    """Hard constraints; raises ValueError. Returns a list of the problems found (empty when fine)."""
    bad = []
    for look in ("retro", "modern"):
        L = score["length"][look]
        if not 1.5 <= L <= 2.5:
            bad.append(f"{name} {look}: length {L} s outside 1.5-2.5 s")
        for e in score[look]:
            s = at(e["start"], look)
            if s < 0 or s + e["len"] > L + 1e-9:
                bad.append(f"{name} {look}: {e} runs outside 0..{L} s")
            ok = (SQUARES + ("noise",) + FMS) if look == "retro" else MODERN
            if e["voice"] not in ok:
                bad.append(f"{name} {look}: voice {e['voice']} not in {ok}")
            if not 0 < e["level"] <= 1:
                bad.append(f"{name} {look}: level {e['level']} not in (0, 1]")
    by = {}
    for e in score["retro"]:  # one note at a time per chip channel
        by.setdefault(e["voice"], []).append((at(e["start"], "retro"), e["len"]))
        if e["voice"] in SQUARES:
            f = hz(e["pitch"], e.get("cents", 0))
            for p in (sn_period, ssg_period):
                try:
                    p(f)
                except ValueError as x:
                    bad.append(f"{name}: {x}")
        elif e["voice"] in FMS:
            fm_fnum(hz(e["pitch"], e.get("cents", 0)))
        elif e["pitch"] not in ("hi", "mid", "lo"):
            bad.append(f"{name}: noise pitch {e['pitch']} not hi/mid/lo")
    for v, spans in by.items():
        spans.sort()
        for (a, la), (b, _) in zip(spans, spans[1:]):
            if a + la > b + 1e-9:
                bad.append(f"{name}: {v} overlaps itself at {b:.3f} s (one note at a time per channel)")
    return bad


def render(score, kind):
    """kind: 'ym2610' | 'sn76489' | 'modern'. Returns float samples, unnormalized (see master())."""
    look = "modern" if kind == "modern" else "retro"
    n_total = int(round((score["length"][look] + (MODERN_TAIL if look == "modern" else 0)) * SR))
    mix = np.zeros(n_total)
    for e in score[look]:
        v = e["voice"]
        if kind == "sn76489" and v in FMS:
            continue
        s0 = int(round(at(e["start"], look) * SR))
        n = min(int(round(e["len"] * SR)), n_total - s0)
        if n <= 0:
            continue
        if kind == "modern":
            f = hz(e["pitch"], e.get("cents", 0))
            sig = soft_note(f, n, e, v)
            if s0 + len(sig) > n_total:
                raise ValueError(f"{e} would have its release tail cut at the end of the file")
            mix[s0:s0 + len(sig)] += sig
            continue
        elif v == "noise":
            bits, taps = (15, (0, 1)) if kind == "sn76489" else (17, (0, 3))
            sig = lfsr_noise(n, NOISE_RATE[kind][e["pitch"]], bits, taps) * stepped_env(e, n)
        elif v in FMS:
            sig = fm_voice(chip_hz(hz(e["pitch"], e.get("cents", 0)), kind, v), n, e)
        else:
            sig = 0.5 * (square(chip_hz(hz(e["pitch"], e.get("cents", 0)), kind, v), n) + 1) * stepped_env(e, n)
        mix[s0:s0 + n] += sig
    if kind == "modern":  # no end fade: the tail has decayed on its own (test_render checks)
        return closing_lowpass(room(mix), BEATS["modern"]["word"])
    mix = dc_block(mix)
    fade = int(0.03 * SR)
    mix[-fade:] *= np.linspace(1, 0, fade)
    return mix


def dc_block(x, fc=20.0):
    """The console's output capacitor: a one-pole high-pass (the chips' square outputs are unipolar)."""
    a = 1 / (1 + 2 * math.pi * fc / SR)
    y, px, py = np.empty_like(x), 0.0, 0.0
    for i, v in enumerate(x):
        py = a * (py + v - px)
        px = v
        y[i] = py
    return y


def normalize(x, dbfs=PEAK_DBFS):
    peak = np.abs(x).max()
    if peak == 0:
        raise ValueError("silent render")
    return x * (10 ** (dbfs / 20) / peak)


def master(x, kind):
    """Retro: peak-normalized to -3 dBFS. Modern: to LUFS_TARGET integrated, lowered further if its true peak would
    pass TRUE_PEAK_MAX (a plain gain, no limiter)."""
    if kind != "modern":
        return normalize(x)
    if not np.abs(x).max():
        raise ValueError("silent render")
    x = x * 10 ** ((LUFS_TARGET - measure.lufs(x)) / 20)
    tp = measure.true_peak_db(x)
    return x * 10 ** (min(0.0, TRUE_PEAK_MAX - tp) / 20)


def write_wav(path, x):
    pcm = np.clip(np.round(x * 32767), -32768, 32767).astype("<i2")
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def write_ogg(wav, ogg):
    ff = shutil.which("ffmpeg")
    if not ff:
        raise SystemExit("ffmpeg with libopus is needed for the Ogg files")
    subprocess.run([ff, "-v", "error", "-y", "-i", wav, "-c:a", "libopus", "-b:a", "64k", "-vbr", "on",
                    "-map_metadata", "-1", "-fflags", "+bitexact", "-flags:a", "+bitexact", ogg], check=True)


def build(which=None):
    os.makedirs(AUDIO, exist_ok=True)
    done = []
    for name in which or names():
        score = load(name)
        bad = validate(score, name)
        if bad:
            raise SystemExit("\n".join(bad))
        for kind in CHIPS + ("modern",):
            x = master(render(score, kind), kind)
            base = os.path.join(AUDIO, f"{name}-{kind}")
            write_wav(base + ".wav", x)
            write_ogg(base + ".wav", base + ".ogg")
            done.append(f"{name}-{kind}")
    return done


if __name__ == "__main__":
    for d in build(sys.argv[1:] or None):
        print(d)
