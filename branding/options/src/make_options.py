#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
"""reliaBIOS brand options page (MPL-2.0): the L2 mark in palette and boot options.

Needs Pillow and rsvg-convert:  python3 branding/options/src/make_options.py
Original geometry only; the wordmark's pixel font is the vendored OFL Press Start 2P (brand_core.py).
"""
import colorsys, json, os, re, subprocess, tempfile
from PIL import Image, ImageDraw
from make_fonts import FONTS
from brand_core import (FONT, WORD, RECTS, BAR_STAGGER, BAR_GROW, WORD_T, WORD_STEP, WORD_GAP, BOOT_WORD_PX, ink_cols, word_layout, word_rows)  # noqa: F401

OUT = os.path.normpath(os.path.join(os.path.dirname(__file__), ".."))

TILE = ["XXXXXXXX", "XXXXXXXX", "........", "XXXXX...", "XXXXX...", "........", "XX....XX", "XX....XX"]

# name, primary (the mark), accent, dark ground, light ground
PALETTES = {
 "P2": ("Phosphor", "#23913F", "#7CFC9A", "#07110A", "#F1F7F0"),
 "P4": ("Signal", "#1E86B8", "#6FE3F2", "#06111A", "#EEF6FA"),
 "P10": ("Grape", "#8E5BB5", "#E2C6F5", "#140B1C", "#F8F2FC"),
}
BOOTS = {"B4": "Grow"}
KEYS = {"B4": (.3, .75, 1.6)}
HEAD = "P4"
FHEAD = "rbsans"  # default wordmark font (make_fonts.FONTS key)

def hex2rgb(h): return tuple(int(h[i:i+2], 16) for i in (1, 3, 5))
def rgb2hex(c): return "#%02X%02X%02X" % tuple(c)

def luminance(h):
    c = [v/255 for v in hex2rgb(h)]
    c = [v/12.92 if v <= 0.03928 else ((v+0.055)/1.055)**2.4 for v in c]
    return 0.2126*c[0] + 0.7152*c[1] + 0.0722*c[2]

def contrast(a, b):
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la+0.05)/(lb+0.05)

def shade(h, against, target=4.5, step=-0.005):
    """Same hue, lightness moved (darker: step<0, lighter: step>0) until it reaches target contrast."""
    hh, l, sat = colorsys.rgb_to_hls(*[v/255 for v in hex2rgb(h)])
    while contrast(h, against) < target and 0 < l < 1:
        l = min(1, max(0, l + step))
        h = rgb2hex(round(v*255) for v in colorsys.hls_to_rgb(hh, l, sat))
    return h

def mix(a, b, f): return rgb2hex(round(x + (y-x)*f) for x, y in zip(hex2rgb(a), hex2rgb(b)))

def modern(p):
    """Modern palette from a retro one: light-mode shade (>=4.5:1 on white and the light ground),
    dark-mode shade (>=4.5:1 on the dark ground) and a soft gradient end toward the accent."""
    _, pri, acc, dk, lt = PALETTES[p]
    light = shade(shade(pri, "#FFFFFF"), lt)
    dark = shade(pri, dk, step=0.005)
    return {"light": light, "dark": dark, "glow": mix(dark, acc, 0.55), "bg0": mix(dk, dark, 0.12),
            "pri": pri, "acc": acc, "dk": dk, "lt": lt}

def colors(p): return modern(p) if isinstance(p, str) else p

def svg(fg, bg=None, pad=0):
    v = f"{-pad} {-pad} {64+2*pad} {64+2*pad}"
    b = f'<rect x="{-pad}" y="{-pad}" width="{64+2*pad}" height="{64+2*pad}" fill="{bg}"/>' if bg else ""
    r = "".join(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fg}"/>' for x, y, w, h in RECTS)
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{v}">{b}{r}</svg>'

RX = 2  # modern: subtle rounding of bar ends; bounding boxes stay exactly L2's

def modern_svg(p, on="light", pad=0, ground=True):
    m = colors(p); v = f"{-pad} {-pad} {64+2*pad} {64+2*pad}"
    bg = f'<rect x="{-pad}" y="{-pad}" width="{64+2*pad}" height="{64+2*pad}" fill="{m["lt" if on == "light" else "dk"]}"/>' if ground and pad else ""
    if on == "light":
        defs, fill, glow = "", m["light"], ""
    else:
        defs = (f'<defs><linearGradient id="g" x1="0" y1="1" x2="1" y2="0"><stop offset="0" stop-color="{m["dark"]}"/>'
                f'<stop offset="1" stop-color="{m["glow"]}"/></linearGradient>'
                f'<filter id="f" x="-30%" y="-30%" width="160%" height="160%"><feGaussianBlur stdDeviation="3"/></filter></defs>')
        fill = "url(#g)"
        glow = f'<g filter="url(#f)" opacity=".45">{bars(m["dark"])}</g>'
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{v}">{defs}{bg}{glow}{bars(fill)}</svg>'

def bars(fill, extra=""):
    return "".join(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{RX}" fill="{fill}"{extra}/>' for x, y, w, h in RECTS)

def retro_png(size, fg, bg=None, pad=0):
    """Hard-edged retro raster: the 8x8 tile at 16 px, L2's rects on whole pixels at larger sizes."""
    fg = hex2rgb(fg) + (255,)
    if size == 16 and not pad:
        return bitmap(TILE, 2, fg)
    u = size / (64 + 2*pad)
    assert all(float(v).is_integer() for r in RECTS for v in ((r[0]+pad)*u, (r[1]+pad)*u, r[2]*u, r[3]*u)), size
    im = Image.new("RGBA", (size, size), (hex2rgb(bg) + (255,)) if bg else (0, 0, 0, 0)); dr = ImageDraw.Draw(im)
    for x, y, w, h in RECTS:
        dr.rectangle([int((x+pad)*u), int((y+pad)*u), int((x+pad+w)*u) - 1, int((y+pad+h)*u) - 1], fill=fg)
    return im

CYCLE = 3.0  # modern boots: about 1.5 s of motion, a hold on the mark, a fade, then loop
EMPH = "0.05 0.7 0.1 1"  # M3 emphasized decelerate
LIN, ACCEL, STD = "0 0 1 1", "0.3 0 0.8 0.15", "0.2 0 0 1"

def anim(attr, keys):
    """SMIL animate over the shared cycle; keys = [(t, value, spline into the next key)]."""
    if keys[0][0] > 0: keys = [(0, keys[0][1], LIN)] + keys
    if keys[-1][0] < CYCLE: keys = keys + [(CYCLE, keys[-1][1], LIN)]
    kt = ";".join(f"{t/CYCLE:.4f}" for t, _, _ in keys); vals = ";".join(str(v) for _, v, _ in keys)
    spl = ";".join(sp for _, _, sp in keys[:-1])
    return (f'<animate attributeName="{attr}" dur="{CYCLE}s" repeatCount="indefinite" calcMode="spline" '
            f'keyTimes="{kt}" values="{vals}" keySplines="{spl}"/>')

def modern_boot(kind, p, W=640, H=448, font="Inter, 'Segoe UI', Roboto, system-ui, sans-serif"):
    m = colors(p); sx, sy, k = (W-128)/2, H/2 - 128 - 12, 2
    parts = []
    for i, (x, y, w, h) in enumerate(RECTS):
        if kind == "B4":  # bars grow from the left, staggered like a chart animating in
            t0 = 0.1 + i*0.1
            a = anim("width", [(t0, 0, EMPH), (t0 + 0.55, w, LIN)])
            parts.append(f'<rect x="{x}" y="{y}" width="0" height="{h}" rx="{RX}" fill="url(#g)">{a}</rect>')
    body = "".join(parts)
    wstart = 0.85; wy = H/2 + 62
    word = (f'<text x="{W/2}" y="{wy + 10}" text-anchor="middle" font-family="{font}" '
            f'font-size="44" font-weight="600" letter-spacing="1" fill="{m["lt"]}" opacity="0">{WORD}'
            + anim("opacity", [(wstart, 0, STD), (wstart + 0.5, 1, LIN)])
            + anim("y", [(wstart, wy + 10, EMPH), (wstart + 0.5, wy, LIN)]) + "</text>")
    fade = anim("opacity", [(2.55, 1, STD), (2.85, 0, LIN)])
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">'
            f'<defs><linearGradient id="g" gradientUnits="userSpaceOnUse" x1="0" y1="64" x2="64" y2="0">'
            f'<stop offset="0" stop-color="{m["dark"]}"/><stop offset="1" stop-color="{m["glow"]}"/></linearGradient>'
            f'<radialGradient id="bg" cx=".5" cy=".42" r=".7"><stop offset="0" stop-color="{m["bg0"]}"/>'
            f'<stop offset="1" stop-color="{m["dk"]}"/></radialGradient>'
            f'<filter id="f" x="-30%" y="-60%" width="160%" height="220%"><feGaussianBlur stdDeviation="3"/></filter></defs>'
            f'<rect width="{W}" height="{H}" fill="url(#bg)"/><g opacity="1">{fade}'
            f'<g transform="translate({sx} {sy}) scale({k})">{body}</g>{word}</g></svg>')

MODERN_BOOTS = ("B4",)
VARS = {k: f"var(--{k})" for k in modern(HEAD)}  # page-side palette: set by the swatch you pick
MASK = ((255, 0, 0), (0, 255, 0), (0, 0, 255), (0, 0, 0))  # retro boots: primary, accent, word on black

def inline(svgtext, pre):
    """An SVG for the page: unique ids, and CSS-variable colours moved into style so they apply."""
    s = re.sub(r'id="(\w+)"', rf'id="{pre}\1"', svgtext); s = re.sub(r'url\(#(\w+)\)', rf'url(#{pre}\1)', s)
    def tag(m):  # one style attribute per element: a second one would be dropped by the browser (fill fell back to black)
        t = m.group(0); props = re.findall(r'(fill|stop-color|font-family)="(var\(--\w+\))"', t)
        if not props:
            return t
        t = re.sub(r'\s(?:fill|stop-color|font-family)="var\(--\w+\)"', '', t)
        css = ";".join(f"{k}:{v}" for k, v in props)
        if re.search(r'\sstyle="', t):
            return re.sub(r'\sstyle="([^"]*)"', lambda n: f' style="{n.group(1).rstrip(";")};{css}"', t, count=1)
        return re.sub(r'^<(\w+)', rf'<\1 style="{css}"', t, count=1)
    return re.sub(r'<[^<>]+>', tag, s)

def mask_matrix(p):
    """feColorMatrix mapping a mask frame (R=primary, G=accent, B=word weights over black) to palette p."""
    _, pri, acc, dk, lt = PALETTES[p]; P, A, W, D = (hex2rgb(c) for c in (pri, acc, lt, dk))
    rows = [[(P[i]-D[i])/255, (A[i]-D[i])/255, (W[i]-D[i])/255, 0, D[i]/255] for i in range(3)] + [[0, 0, 0, 1, 0]]
    return " ".join(f"{v:.4f}".rstrip("0").rstrip(".") for r in rows for v in r)

def render(svgtext, png, w):
    with tempfile.NamedTemporaryFile("w", suffix=".svg", delete=False) as f: f.write(svgtext)
    subprocess.run(["rsvg-convert", "-w", str(w), "-o", png, f.name], check=True); os.remove(f.name)

def bitmap(rows, scale, color):
    im = Image.new("RGBA", (len(rows[0])*scale, len(rows)*scale), (0, 0, 0, 0)); dr = ImageDraw.Draw(im)
    for r, row in enumerate(rows):
        for c, ch in enumerate(row):
            if ch == "X": dr.rectangle([c*scale, r*scale, (c+1)*scale-1, (r+1)*scale-1], fill=color)
    return im

_MARK = {}
def mark(size, color):
    if (size, color) not in _MARK:
        with tempfile.TemporaryDirectory() as td:
            render(svg("#%02X%02X%02X" % color), f"{td}/m.png", size)
            _MARK[size, color] = Image.open(f"{td}/m.png").convert("RGBA")
    return _MARK[size, color].copy()

def frame(kind, t, W, H, pri, acc, wcol, bg, cell=16, ws=BOOT_WORD_PX):
    im = Image.new("RGB", (W, H), bg)
    sz = cell*8
    ww = len(word_rows()[0])*ws
    sx, sy = (W-sz)//2, H//2 - sz - ws*2
    wx, wy = (W-ww)//2, H//2 + ws*3
    u = sz / 64; dr = ImageDraw.Draw(im)
    for i, (x, y, w, h) in enumerate(RECTS):  # bars grow left to right, staggered, one pixel per step with an ease-out (60 fps).
        # Stays tile-implementable: a bar end is a partial-fill tile, 8 variants (1-8 px), so <= 8 extra tiles.
        x0 = max(0, min(1, (t - i*BAR_STAGGER) / BAR_GROW)); w = round(w*(1 - (1 - x0)**3))  # whole mark units = 1 tile pixel
        if w > 0: dr.rectangle([sx + x*u, sy + y*u, sx + (x+w)*u - 1, sy + (y+h)*u - 1], fill=pri)
    # wordmark fades up once the bars settle: 4 palette steps (no alpha, tile-doable), rising one font pixel per step
    if t >= WORD_T:
        k = min(3, int((t - WORD_T) / WORD_STEP)); lvl = (k + 1) / 4
        col = tuple(round(b + (c - b)*lvl) for c, b in zip(wcol, bg))
        w = bitmap(word_rows(), ws, col + (255,)); im.paste(w, (wx, wy + (3 - k)*ws), w)
    return im

def build():
    d = os.path.join(OUT, "img"); os.makedirs(d, exist_ok=True)
    _, pri, acc, dk, lt = PALETTES[HEAD]
    render(svg(pri), f"{OUT}/logo.svg.png", 512); os.replace(f"{OUT}/logo.svg.png", f"{d}/L2-512.png")
    with open(f"{OUT}/L2.svg", "w") as f: f.write(svg(pri))
    for w in (16, 64): render(svg(pri), f"{d}/L2-{w}.png", w)
    bitmap(TILE, 1, hex2rgb(pri) + (255,)).save(f"{d}/L2-8x8.png")
    for p in PALETTES:
        retro_png(240, PALETTES[p][1], PALETTES[p][3], 8).save(f"{d}/{p}-retro-dark.png")
        retro_png(240, PALETTES[p][1], PALETTES[p][4], 8).save(f"{d}/{p}-retro-light.png")
        for on in ("dark", "light"):
            with open(f"{d}/{p}-modern-{on}.svg", "w") as f: f.write(modern_svg(p, on, 8))
    for b in MODERN_BOOTS:
        with open(f"{d}/{b}-modern.svg", "w") as f: f.write(modern_boot(b, HEAD))
    for look in ("retro", "modern"):
        ld = os.path.join(OUT, "looks", look); os.makedirs(ld, exist_ok=True)
        if look == "retro":
            with open(f"{ld}/mark.svg", "w") as f: f.write(svg(pri).replace("<svg ", '<svg shape-rendering="crispEdges" ', 1))
            for w in (16, 32, 64, 512): retro_png(w, pri).save(f"{ld}/mark-{w}.png")
        else:
            with open(f"{ld}/mark.svg", "w") as f: f.write(modern_svg(HEAD, "light"))
            with open(f"{ld}/mark-on-dark.svg", "w") as f: f.write(modern_svg(HEAD, "dark", 8, ground=False))
            for w in (16, 32, 64, 512): render(modern_svg(HEAD, "light"), f"{ld}/mark-{w}.png", w)
    for b in BOOTS:  # one mask encoding per boot; the page recolours it to any palette with an SVG filter
        fps = 60; n = fps*2  # 60 fps, ~1.1 s of motion then a hold, 2 s loop
        fr = [frame(b, i/fps, 640, 448, *MASK) for i in range(n)]
        fr[0].save(f"{d}/{b}-mask.webp", save_all=True, append_images=fr[1:], duration=1000//fps, loop=0, lossless=True)
        for j, t in enumerate(KEYS[b]): fr[min(n-1, int(t*fps))].save(f"{d}/{b}-k{j+1}-mask.png")

def toggle(sec):
    return (f'<div class="tg" role="group" aria-label="Look"><button aria-pressed="true" data-sec="{sec}" data-look="retro">Retro</button>'
            f'<button aria-pressed="false" data-sec="{sec}" data-look="modern">Modern</button></div>')

def page():
    sw = "".join(f'<button class="sw" data-p="{p}" aria-pressed="{str(p == HEAD).lower()}" aria-label="{p} {n}">'
                 f'<span class="r"><img class="px" src="img/{p}-retro-dark.png" width="120" alt=""><img class="px" src="img/{p}-retro-light.png" width="120" alt=""></span>'
                 f'<span class="m"><img src="img/{p}-modern-dark.svg" width="120" alt=""><img src="img/{p}-modern-light.svg" width="120" alt=""></span>'
                 f'<span class="cap">{p} {n}<br><code class="r">{a} {b} {c} {e}</code>'
                 f'<code class="m">{modern(p)["light"]} {modern(p)["dark"]} {modern(p)["glow"]}</code></span></button>'
                 for p, (n, a, b, c, e) in PALETTES.items())
    retro_boot = lambda b, w=480: f'<img class="px mk" src="img/{b}-mask.webp" width="{w}" alt="">'
    modern_inline = lambda b, pre: inline(modern_boot(b, VARS, font="var(--wf)"), pre)
    crisp = lambda bg: svg(VARS["pri"], bg, 8).replace("<svg ", '<svg shape-rendering="crispEdges" width="160" ', 1)
    lock = lambda on, pre, cls="": (f'<span class="lk{cls}" style="background:var(--{"dk" if on == "dark" else "lt"});color:var(--{"lt" if on == "dark" else "dk"})">'
                                    f'{inline(modern_svg(VARS, on).replace("<svg ", '<svg width="56" ', 1), pre)}<span>{WORD}</span></span>')
    faces = "".join(f"@font-face{{font-family:'WM {k}';src:url(../fonts/{k}.woff2) format('woff2');font-weight:600;font-display:block}}" for k in FONTS)
    looks = (f'<div class="look"><h3>Retro</h3><div class="pair">{inline(crisp(VARS["dk"]), "rd")}{inline(crisp(VARS["lt"]), "rl")}</div>'
             f'{retro_boot("B4")}</div>'
             f'<div class="look"><h3>Modern</h3><div class="pair">{lock("dark", "md", " big")}{lock("light", "ml", " big")}</div>'
             f'{modern_inline("B4", "lm")}</div>')
    pal = {p: dict(modern(p), mask=mask_matrix(p)) for p in PALETTES}
    root = ";".join(f"--{k}:{v}" for k, v in modern(HEAD).items())
    html = f'''<!doctype html>
<!-- SPDX-License-Identifier: MPL-2.0 --><meta charset="utf-8"><title>reliaBIOS</title>
<style>{faces}:root{{{root};--wf:'WM {FHEAD}'}} body{{font:15px system-ui,sans-serif;background:#16181d;color:#e8e6e1;margin:32px}}
img,svg{{display:block}} .px{{image-rendering:pixelated}} .mk{{filter:url(#mask)}} h3{{margin:0 0 8px;font-weight:600}}
#looks{{display:flex;flex-wrap:wrap;gap:40px}} .pair{{display:flex;gap:12px;margin-bottom:12px}} .boot svg,.look>svg{{width:480px;height:auto}}
.grid{{display:flex;flex-wrap:wrap;gap:16px}} figure{{margin:0}} figure img{{display:inline-block}}
figcaption,.cap{{display:block;font-size:13px;color:#bbb;margin:4px 0;text-align:left}} .boot div{{display:flex;gap:6px;margin-top:6px}}
.sw{{font:inherit;color:inherit;background:none;border:0;padding:6px;border-radius:12px;cursor:pointer;outline:2px solid transparent}}
.sw>span:not(.cap){{display:flex;gap:4px}} .sw:hover{{background:#22252c}} .sw[aria-pressed=true]{{outline-color:#e8e6e1;background:#22252c}}
.sw:focus-visible{{outline:3px solid #6FE3F2}}
.sec{{display:flex;align-items:center;gap:16px}} .tg{{display:flex;border:1px solid #444;border-radius:20px;overflow:hidden}}
.tg button{{font:inherit;color:#e8e6e1;background:none;border:0;padding:6px 16px;cursor:pointer}}
.tg button[aria-pressed=true]{{background:#e8e6e1;color:#16181d}} .tg button:focus-visible{{outline:2px solid #6FE3F2;outline-offset:-2px}}
.lk{{display:flex;align-items:center;gap:10px;padding:12px 18px;border-radius:8px;font:600 26px/1 var(--wf);letter-spacing:.5px}} .lk.big{{font-size:40px;padding:16px 26px}} .lk.big svg{{width:84px}}
[data-look=retro] .m,[data-look=modern] .r{{display:none!important}}</style>
<svg width="0" height="0" style="position:absolute"><filter id="mask" color-interpolation-filters="sRGB"><feColorMatrix type="matrix" values="{mask_matrix(HEAD)}"/></filter></svg>
<p><strong>Final choice: L2, P2, Grow, RB Sans</strong> (the set is in <a href="../README.md">branding/</a>)</p><h2>Looks</h2><section id="looks">{looks}</section>
<div class="sec"><h2>Palettes</h2>{toggle("pal")}</div><section id="pal" data-look="retro"><div class="grid">{sw}</div></section>

<script>const PAL = {json.dumps(pal)};
function pick(p) {{
  const c = PAL[p]; for (const k in c) if (k !== "mask") document.documentElement.style.setProperty("--" + k, c[k]);
  document.querySelector("#mask feColorMatrix").setAttribute("values", c.mask);
  for (const s of document.querySelectorAll(".sw")) s.setAttribute("aria-pressed", s.dataset.p === p);
}}
for (const s of document.querySelectorAll(".sw")) s.onclick = () => pick(s.dataset.p);
for (const b of document.querySelectorAll(".tg button")) b.onclick = () => {{
  document.getElementById(b.dataset.sec).dataset.look = b.dataset.look;
  for (const o of b.parentNode.children) o.setAttribute("aria-pressed", o === b);
}};
const q = new URLSearchParams(location.search);
if (q.get("look")) for (const s of ["pal"]) document.querySelector(`[data-sec=${{s}}][data-look=${{q.get("look")}}]`)?.click();
if (PAL[q.get("p")]) pick(q.get("p"));
</script>
'''
    with open(f"{OUT}/index.html", "w") as f: f.write(html)

if __name__ == "__main__":
    build(); page()
