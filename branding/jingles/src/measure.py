# SPDX-License-Identifier: MPL-2.0
"""Jingle measurements (MPL-2.0), numpy only: peak, true peak, BS.1770 loudness, spectral centroid, tail level, clicks.

  python3 branding/jingles/src/measure.py [name ...]     measures each modern render (renders it, writes nothing)
"""
import math, os, sys
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
SR = 48000  # render.SR; render imports this module, so it is not imported back here


def db(v):
    return 20 * math.log10(max(float(v), 1e-12))


def peak_db(x):
    return db(np.abs(x).max())


def true_peak_db(x, over=4):
    """Inter-sample peak: the signal band-limited and upsampled 4x by zero-padding its spectrum (BS.1770 Annex 2)."""
    n = len(x)
    pad = np.concatenate([x, np.zeros(1024)])  # room for the ringing past the last sample
    spec = np.fft.rfft(pad)
    up = np.fft.irfft(spec, len(pad) * over) * over
    return db(np.abs(up).max())


def _biquad(x, b, a):
    y = np.empty_like(x)
    x1 = x2 = y1 = y2 = 0.0
    b0, b1, b2 = b
    _, a1, a2 = a
    for i, v in enumerate(x):
        o = b0 * v + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
        x2, x1, y2, y1 = x1, v, y1, o
        y[i] = o
    return y


def lufs(x):
    """Integrated loudness (ITU-R BS.1770-4, mono, 48 kHz): K-weighting, 400 ms blocks at 75 % overlap, gated."""
    k = _biquad(x, (1.53512485958697, -2.69169618940638, 1.19839281085285), (1, -1.69065929318241, 0.73248077421585))
    k = _biquad(k, (1.0, -2.0, 1.0), (1, -1.99004745483398, 0.99007225036621))
    blk, hop = int(0.4 * SR), int(0.1 * SR)
    if len(k) < blk:
        k = np.concatenate([k, np.zeros(blk - len(k))])
    ms = np.array([np.mean(k[i:i + blk] ** 2) for i in range(0, len(k) - blk + 1, hop)])
    loud = -0.691 + 10 * np.log10(np.maximum(ms, 1e-20))
    ms = ms[loud > -70]
    if not len(ms):
        return -70.0
    rel = -0.691 + 10 * math.log10(ms.mean()) - 10
    ms = ms[-0.691 + 10 * np.log10(ms) > rel]
    return -0.691 + 10 * math.log10(ms.mean())


def centroid_hz(x):
    """Spectral centroid of a segment (Hann window, magnitude-weighted)."""
    mag = np.abs(np.fft.rfft(x * np.hanning(len(x))))
    f = np.fft.rfftfreq(len(x), 1 / SR)
    return float((f * mag).sum() / max(mag.sum(), 1e-20))


def hf_share(x, above=4000.0):
    """Share of a segment's energy above `above` Hz."""
    p = np.abs(np.fft.rfft(x * np.hanning(len(x)))) ** 2
    f = np.fft.rfftfreq(len(x), 1 / SR)
    return float(p[f >= above].sum() / max(p.sum(), 1e-30))


def tail_db(x, secs=0.05):
    """Peak level of the last `secs` seconds."""
    return peak_db(x[-int(secs * SR):])


def max_step(x):
    """Largest sample-to-sample jump: a click shows as a step far above what the band-limited signal does."""
    return float(np.abs(np.diff(x)).max())


def report(x):
    end = x[-int(0.6 * SR):]
    last500 = x[-int(0.5 * SR):]
    return {
        "secs": len(x) / SR, "peak": peak_db(x), "true_peak": true_peak_db(x), "lufs": lufs(x),
        "end_centroid": centroid_hz(last500), "end600_centroid": centroid_hz(end), "end600_hf": hf_share(end),
        "end600_peak": peak_db(end), "tail50": tail_db(x), "last": abs(float(x[-1])), "dc": float(x.mean()),
        "max_step": max_step(x),
    }


def main(which):
    sys.path.insert(0, HERE)
    import render
    for name in which or render.names():
        r = report(render.master(render.render(render.load(name), "modern"), "modern"))
        print(f"{name}-modern " + " ".join(f"{k}={v:.4g}" for k, v in r.items()))


if __name__ == "__main__":
    main(sys.argv[1:])
