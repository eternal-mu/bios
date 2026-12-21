#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
"""Boot videos (MPL-2.0): each jingle on the retro and the modern Grow animation, H.264 + AAC MP4, 1280x896 at 60 fps.

  python3 branding/jingles/src/video.py OUTDIR [name ...]

Frames come from the brand generator, as branding/boot/ is made: branding/src/make_brand.py (P2 Phosphor, the
retro frames from make_options.frame, the modern Grow SVG with the outlined RB Sans wordmark). The modern SVG is SMIL,
so each frame is that SVG frozen at time t (sample_smil) and rasterized with rsvg-convert. Animation t = 0 is audio
t = 0: the scores' beats are the animation's (render.BEATS). Retro videos carry the YM2610 render, modern the modern one.
The checkout must hold branding/src/make_brand.py (it does in this repo); without it the script stops with an error.
Videos are not committed; they are build outputs.
"""
import io, os, re, subprocess, sys, wave
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import render  # noqa: E402

REPO = os.path.normpath(os.path.join(HERE, "..", "..", ".."))
FPS, SCALE = 60, 2
W, H = 640 * SCALE, 448 * SCALE
DUR = {"retro": 2.4, "modern": 3.0}  # retro: word done at 0.975 s, then a hold; modern: one full cycle, ends on the ground
AUDIO_KIND = {"retro": "ym2610", "modern": "modern"}


def load_brand():
    src = os.path.join(REPO, "branding", "src")
    if not os.path.exists(os.path.join(src, "make_brand.py")):
        sys.exit(f"video.py: {os.path.join(src, 'make_brand.py')} is missing: run this from a full checkout of the repo")
    sys.path.insert(0, src)
    import make_brand
    return make_brand


# --- SMIL sampling ------------------------------------------------------------------------------------------------

def bezier_y(x1, y1, x2, y2, p):
    """keySpline: y at the x = p of a cubic Bezier from (0,0) to (1,1)."""
    lo, hi = 0.0, 1.0
    for _ in range(40):
        s = (lo + hi) / 2
        x = 3 * (1 - s) ** 2 * s * x1 + 3 * (1 - s) * s * s * x2 + s ** 3
        lo, hi = (s, hi) if x < p else (lo, s)
    s = (lo + hi) / 2
    return 3 * (1 - s) ** 2 * s * y1 + 3 * (1 - s) * s * s * y2 + s ** 3


def anim_value(attrs, t):
    """Value of one <animate> (calcMode spline, repeatCount indefinite) at time t, as a string."""
    dur = float(attrs["dur"].rstrip("s"))
    kt = [float(v) for v in attrs["keyTimes"].split(";")]
    vals = [[float(c) for c in v.split()] for v in attrs["values"].split(";")]
    spl = [[float(c) for c in s.split()] for s in attrs.get("keySplines", "").split(";") if s.strip()]
    p = (t % dur) / dur
    i = max(j for j in range(len(kt)) if kt[j] <= p)
    if i >= len(kt) - 1:
        v = vals[-1]
    else:
        f = 0.0 if kt[i + 1] == kt[i] else (p - kt[i]) / (kt[i + 1] - kt[i])
        f = bezier_y(*spl[i], f) if attrs.get("calcMode") == "spline" else f
        v = [a + (b - a) * f for a, b in zip(vals[i], vals[i + 1])]
    return " ".join(f"{c:.4f}" for c in v)


ANIM = r'<animate(?:Transform)?\s[^<>]*?/>'


def sample_smil(svg, t):
    """The SVG frozen at time t: each animate's value is written onto its parent (the tag it directly follows)."""
    def fix(m):
        open_tag, anims = m.group(1), re.findall(ANIM, m.group(2))
        for a in anims:
            attrs = dict(re.findall(r'([\w:-]+)="([^"]*)"', a))
            name, v = attrs["attributeName"], anim_value(attrs, t)
            if a.startswith("<animateTransform"):
                name, v = "transform", f'{attrs.get("type", "translate")}({v})'
            pat = rf'\s{name}="[^"]*"'
            open_tag = (re.sub(pat, f' {name}="{v}"', open_tag, count=1) if re.search(pat, open_tag)
                        else open_tag[:-1].rstrip("/") + f' {name}="{v}">')
        return open_tag
    out = re.sub(rf'(<\w+[^<>]*>)((?:{ANIM})+)', fix, svg)
    assert "<animate" not in out, "an animate element was not sampled"
    return out


# --- frames and muxing --------------------------------------------------------------------------------------------

def retro_frames(b, dur):
    c = [b.m.hex2rgb(x) for x in (b.PRI, b.ACC, b.LT, b.DK)]
    for i in range(round(dur * FPS)):
        yield b.m.frame("B4", i / FPS, W, H, *c, cell=16 * SCALE, ws=b.m.BOOT_WORD_PX * SCALE).convert("RGB")


def modern_frames(b, dur):
    svg = b.modern_boot(SCALE)
    for i in range(round(dur * FPS)):
        png = subprocess.run(["rsvg-convert", "-w", str(W), "-h", str(H)], input=sample_smil(svg, i / FPS).encode(),
                             capture_output=True, check=True).stdout
        yield Image.open(io.BytesIO(png)).convert("RGB")


def mux(frames, wav, dur, out):
    ff = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                           "-r", str(FPS), "-i", "-", "-i", wav, "-af", "apad", "-t", f"{dur}",
                           "-c:v", "libx264", "-preset", "slow", "-crf", "16", "-pix_fmt", "yuv420p",
                           "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart",
                           "-map_metadata", "-1", out], stdin=subprocess.PIPE)
    for im in frames:
        assert im.size == (W, H)
        ff.stdin.write(im.tobytes())
    ff.stdin.close()
    if ff.wait():
        raise SystemExit(f"ffmpeg failed for {out}")
    os.chmod(out, 0o644)


def build(outdir, which=None):
    b = load_brand()
    os.makedirs(outdir, exist_ok=True)
    made = []
    for name in which or render.names():
        for look in ("retro", "modern"):
            wav = os.path.join(render.AUDIO, f"{name}-{AUDIO_KIND[look]}.wav")
            if not os.path.exists(wav):
                render.build([name])
            with wave.open(wav) as w:
                assert w.getframerate() == render.SR and w.getnframes() / render.SR <= DUR[look]
            frames = retro_frames(b, DUR[look]) if look == "retro" else modern_frames(b, DUR[look])
            out = os.path.join(outdir, f"reliabios-{name}-{look}.mp4")
            mux(frames, wav, DUR[look], out)
            made.append(out)
    return made


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    for p in build(os.path.expanduser(sys.argv[1]), sys.argv[2:] or None):
        print(p)
