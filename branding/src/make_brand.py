#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
"""reliaBIOS final brand set (MPL-2.0): L2 mark, P2 Phosphor, Grow boot, RB Sans (modern) and the Press Start 2P pixel wordmark (retro, OFL, branding/fonts).

python3 branding/src/make_brand.py      Needs Pillow (WebP), fontTools + brotli, rsvg-convert.
Everything under branding/{marks,lockups,icons,github,readme,boot} plus tokens.{json,css} is written here; nothing is hand-edited.
Geometry, palette maths and the Grow frames come from ../options/src/make_options.py (one copy of each fact).
"""
import io, json, os, re, subprocess, sys
from PIL import Image
from fontTools.ttLib import TTFont
from fontTools.pens.svgPathPen import SVGPathPen

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "options", "src"))
import make_options as m  # noqa: E402

B = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
P = "P2"
NAME, PRI, ACC, DK, LT = m.PALETTES[P]
MOD = m.modern(P)
SIZES = (16, 32, 64, 128, 256, 512, 1024)
LOCKUP_W = (128, 256, 512, 1024)  # a lockup under 128 px wide is unreadable: use the mark there
TAGLINE = "Open-source console BIOS replacements"
GITHUB = {"dark": "#0D1117", "light": "#FFFFFF"}  # GitHub page grounds the README header sits on

# colour roles: one table, used by every export, the tokens and the check
ROLES = {
    "dark": {"ground": DK, "mark": PRI, "mark-glow": MOD["glow"], "word": LT, "muted": m.mix(LT, DK, 0.3), "accent": ACC},
    "light": {"ground": LT, "mark": MOD["light"], "word": DK, "muted": m.mix(DK, LT, 0.3), "accent": MOD["light"]},
}
FONT_FILE = os.path.join(B, "fonts", "rbsans.woff2")
PX = 4    # retro wordmark: one font pixel = 4 mark units (the mark is a 64-unit grid, one tile pixel = 8)
FS = 40   # modern wordmark font size in mark units: cap height 28 = 7 font pixels x 4, same as the retro word
GAP = 20  # mark to word, horizontal; 16 stacked
PAD = 4   # export margin in mark units (room for the modern glow); clear space beyond this is in the guide

# ---------- text as outlines (no font needed to view an export) ----------
_font = None
def text_path(s, size, letter=0.0):
    """(svg path d, width, cap height) for s in RB Sans 600 at size, baseline at y=0, x from 0."""
    global _font
    _font = _font or TTFont(FONT_FILE)
    gs, cmap, upm = _font.getGlyphSet(), _font.getBestCmap(), _font["head"].unitsPerEm
    k, x, d = size / upm, 0.0, []
    for ch in s:
        g = cmap[ord(ch)]; pen = SVGPathPen(gs)
        gs[g].draw(pen)
        if pen.getCommands():
            d.append(f'<path transform="translate({x:.2f} 0) scale({k:.5f} {-k:.5f})" d="{pen.getCommands()}"/>')
        x += gs[g].width * k + letter
    return "".join(d), x - letter, _font["OS/2"].sCapHeight * k

def pixel_word(color, px=PX):
    rows = m.word_rows()
    r = "".join(f'<rect x="{c*px}" y="{y*px}" width="{px}" height="{px}"/>'
                for y, row in enumerate(rows) for c, ch in enumerate(row) if ch == "X")
    return f'<g fill="{color}">{r}</g>', len(rows[0]) * px, 7 * px

# ---------- marks ----------
def retro_mark_body(on): return "".join(f'<rect x="{x}" y="{y}" width="{w}" height="{h}"/>' for x, y, w, h in m.RECTS), ROLES[on]["mark"]

def mark_g(look, on, pre):
    """The mark as an SVG fragment in a 64-unit box (with its own defs, ids prefixed)."""
    if look == "retro":
        body, c = retro_mark_body(on)
        return f'<g fill="{c}" shape-rendering="crispEdges">{body}</g>'
    s = m.modern_svg(MOD, on)
    s = re.sub(r'id="(\w+)"', rf'id="{pre}\1"', s); s = re.sub(r'url\(#(\w+)\)', rf'url(#{pre}\1)', s)
    return re.sub(r"^<svg[^>]*>|</svg>$", "", s)

def doc(w, h, body, extra="", x0=0, y0=0):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x0} {y0} {w} {h}" width="{w}" height="{h}"{extra}>'
            f'<title>reliaBIOS</title>{body}</svg>\n')

def mark_svg(look, on, ground=False):
    bg = f'<rect width="64" height="64" fill="{ROLES[on]["ground"]}"/>' if ground else ""
    return doc(64, 64, bg + mark_g(look, on, "m"))

# ---------- lockups ----------
def word(look, on):
    if look == "retro":
        g, w, h = pixel_word(ROLES[on]["word"]); return g, w, h, h  # top-aligned: (fragment, width, height, baseline)
    d, w, cap = text_path(m.WORD, FS, 0.5)
    return f'<g fill="{ROLES[on]["word"]}">{d}</g>', w, cap, cap

def lockup(look, on, kind):
    """(svg fragment, width, height): horizontal or stacked, origin top-left, no padding."""
    g, ww, wh, base = word(look, on); mk = mark_g(look, on, f"{look[0]}{on[0]}{kind[0]}")
    if kind == "horizontal":
        W, H = 64 + GAP + ww, 64
        return (f'{mk}<g transform="translate({64 + GAP} {32 - wh/2 + (base if look == "modern" else 0):.2f})">{g}</g>', W, H)
    W = max(64, ww); H = 64 + 16 + wh
    return (f'<g transform="translate({(W-64)/2:.2f} 0)">{mk}</g>'
            f'<g transform="translate({(W-ww)/2:.2f} {80 + (base if look == "modern" else 0):.2f})">{g}</g>', W, H)

def lockup_svg(look, on, kind):
    g, w, h = lockup(look, on, kind)
    crisp = ' shape-rendering="crispEdges"' if look == "retro" else ""
    return doc(round(w + 2*PAD, 2), h + 2*PAD, g, crisp, -PAD, -PAD)

# ---------- raster ----------
def rsvg(svgtext, w, h=None):
    cmd = ["rsvg-convert", "-w", str(w)] + (["-h", str(h)] if h else [])
    return Image.open(io.BytesIO(subprocess.run(cmd, input=svgtext.encode(), capture_output=True, check=True).stdout)).convert("RGBA")

def retro_mark_png(size, on, ground=False):
    bg = ROLES[on]["ground"] if ground else None
    if size == 16:  # the 8x8 tile doubled: the only honest 16 px L2
        t = m.bitmap(m.TILE, 2, m.hex2rgb(ROLES[on]["mark"]) + (255,))
        if not bg: return t
        im = Image.new("RGBA", (16, 16), m.hex2rgb(bg) + (255,)); im.alpha_composite(t); return im
    if all(float(v * size / 64).is_integer() for r in m.RECTS for v in r):
        return m.retro_png(size, ROLES[on]["mark"], bg)
    return rsvg(mark_svg("retro", on, ground), size)  # crispEdges: whole pixels, no soft edge

# ---------- boot ----------
def retro_boot(path, scale=2):
    W, H = 640*scale, 448*scale; fps, n = 60, 120
    c = [m.hex2rgb(x) for x in (PRI, ACC, LT, DK)]
    fr = [m.frame("B4", i/fps, W, H, *c, cell=16*scale, ws=m.BOOT_WORD_PX*scale) for i in range(n)]
    fr[0].save(path, save_all=True, append_images=fr[1:], duration=1000//fps, loop=0, lossless=True)

def modern_boot(scale=2):
    s = m.modern_boot("B4", P)
    d, w, cap = text_path(m.WORD, 44, 1)
    W, H = 640, 448; wy = H/2 + 62
    t0 = 0.85
    op = m.anim("opacity", [(t0, 0, m.STD), (t0 + 0.5, 1, m.LIN)])
    mv = m.anim("transform", [(t0, f"0 10", m.EMPH), (t0 + 0.5, "0 0", m.LIN)]).replace(
        '<animate attributeName="transform"', '<animateTransform attributeName="transform" type="translate"')
    g = (f'<g opacity="0">{op}<g>{mv}<g transform="translate({(W - w)/2:.2f} {wy})" fill="{LT}">{d}</g></g></g>')
    s = re.sub(r"<text .*?</text>", lambda _: g, s, flags=re.S)
    s = s.replace(f'width="{W}" height="{H}"', f'width="{W*scale}" height="{H*scale}"', 1)
    return s.replace(">", "><title>reliaBIOS boot (Grow)</title>", 1) + "\n"

# ---------- composed images ----------
def header_svg(on):
    g, w, h = lockup("modern", on, "horizontal")
    k = 1.5; tag, tw, cap = text_path(TAGLINE, 32)
    W, H = 1200, 200; x = (W - w*k)/2
    return doc(W, H, f'<g transform="translate({x:.2f} 24) scale({k})">{g}</g>'
               f'<g fill="{ROLES[on]["muted"]}" transform="translate({(W - tw)/2:.2f} {24 + 64*k + 30 + cap:.2f})">{tag}</g>')

def social_svg():
    W, H = 1280, 640
    g, w, h = lockup("modern", "dark", "stacked"); k = 3.2
    tag, tw, cap = text_path(TAGLINE, 30)
    y = (H - (h*k + 48 + cap)) / 2
    return doc(W, H, f'<defs><radialGradient id="bg" cx=".5" cy=".42" r=".7"><stop offset="0" stop-color="{MOD["bg0"]}"/>'
                     f'<stop offset="1" stop-color="{DK}"/></radialGradient></defs><rect width="{W}" height="{H}" fill="url(#bg)"/>'
                     f'<g transform="translate({(W - w*k)/2:.2f} {y:.2f}) scale({k})">{g}</g>'
                     f'<g fill="{ROLES["dark"]["muted"]}" transform="translate({(W - tw)/2:.2f} {y + h*k + 48 + cap:.2f})">{tag}</g>')

# ---------- tokens ----------
def tokens():
    t = {"name": "reliaBIOS", "mark": "L2", "palette": {"id": P, "name": NAME, "primary": PRI, "accent": ACC, "dark": DK, "light": LT,
         "primary-on-light": MOD["light"], "glow": MOD["glow"], "ground-glow": MOD["bg0"]},
         "roles": ROLES,
         "font": {"family": "RB Sans", "weight": 600, "file": "fonts/rbsans.woff2", "licence": "SIL OFL 1.1 (fonts/rbsans-OFL.txt)",
                  "fallback": "system-ui, sans-serif", "wordmark-letter-spacing-em": round(0.5 / FS, 4)},
         "grid": {"mark-units": 64, "tile": "8x8", "tile-pixel-units": 8, "retro-font": "Press Start 2P (OFL), 8x8 cell, cap 7, kerned: ink width + 1 px gap",
                  "retro-font-pixel-units": PX, "bars": [dict(zip("xywh", r)) for r in m.RECTS], "modern-corner-radius-units": m.RX},
         "motion": {"boot": "Grow", "retro": "bars ease out one pixel per step at 60 fps, staggered 80 ms, word fades up in 4 palette steps",
                    "modern-cycle-s": m.CYCLE, "emphasized-decelerate": m.EMPH, "standard": m.STD}}
    css = [":root {"]
    css += [f"  --rb-{k}: {v};" for k, v in t["palette"].items() if k not in ("id", "name")]
    for on, r in ROLES.items(): css += [f"  --rb-{on}-{k}: {v};" for k, v in r.items()]
    css += ["  --rb-font: 'WM rbsans', system-ui, sans-serif;  /* WM rbsans: @font-face on fonts/rbsans.woff2 (OFL: the subset is renamed RB Sans) */", "  --rb-font-weight: 600;", f"  --rb-grid: {64};", "}",
            "@media (prefers-color-scheme: dark) { :root { --rb-ground: var(--rb-dark-ground); --rb-mark: var(--rb-dark-mark); --rb-word: var(--rb-dark-word); } }",
            "@media (prefers-color-scheme: light) { :root { --rb-ground: var(--rb-light-ground); --rb-mark: var(--rb-light-mark); --rb-word: var(--rb-light-word); } }"]
    return json.dumps(t, indent=2) + "\n", "/* SPDX-License-Identifier: MPL-2.0 */\n/* reliaBIOS design tokens (generated by src/make_brand.py) */\n" + "\n".join(css) + "\n"

# ---------- build ----------
def put(rel, data):
    p = os.path.join(B, rel); os.makedirs(os.path.dirname(p), exist_ok=True)
    if isinstance(data, Image.Image): data.save(p, optimize=True)
    else:
        with open(p, "w") as f: f.write(data)

def expected():
    """Every file the set must contain (the check uses this list)."""
    f = []
    for look in ("retro", "modern"):
        for on in ("dark", "light"):
            f += [f"marks/{look}/mark-{on}.svg"] + [f"marks/{look}/mark-{on}-{s}.png" for s in SIZES]
            for kind in ("horizontal", "stacked"):
                f += [f"lockups/{look}/{kind}-{on}.svg"] + [f"lockups/{look}/{kind}-{on}-{w}.png" for w in LOCKUP_W]
    f += ["icons/favicon.ico", "icons/favicon.svg", "icons/apple-touch-icon.png", "github/social-preview.png", "github/social-preview.svg",
          "readme/header-dark.svg", "readme/header-light.svg", "boot/grow-retro@2x.webp", "boot/grow-modern@2x.svg", "tokens.json", "tokens.css"]
    return f

def build():
    for look in ("retro", "modern"):
        for on in ("dark", "light"):
            put(f"marks/{look}/mark-{on}.svg", mark_svg(look, on))
            for s in SIZES:
                put(f"marks/{look}/mark-{on}-{s}.png", retro_mark_png(s, on) if look == "retro" else rsvg(mark_svg(look, on), s))
            for kind in ("horizontal", "stacked"):
                sv = lockup_svg(look, on, kind); put(f"lockups/{look}/{kind}-{on}.svg", sv)
                for w in LOCKUP_W: put(f"lockups/{look}/{kind}-{on}-{w}.png", rsvg(sv, w))
    # favicon: retro mark on the dark ground (reads on light and dark tabs; whole pixels at 16/32/48)
    ico = [retro_mark_png(s, "dark", ground=True) for s in (16, 32, 48)]
    os.makedirs(os.path.join(B, "icons"), exist_ok=True)
    ico[2].save(os.path.join(B, "icons/favicon.ico"), sizes=[(16, 16), (32, 32), (48, 48)], append_images=ico[:2])
    put("icons/favicon.svg", mark_svg("retro", "dark", ground=True))
    touch = doc(64, 64, f'<rect x="-8" y="-8" width="80" height="80" fill="{DK}"/>' + mark_g("modern", "dark", "t"), x0=-8, y0=-8).replace(
        'viewBox="-8 -8 64 64" width="64" height="64"', 'viewBox="-8 -8 80 80" width="80" height="80"')
    put("icons/apple-touch-icon.png", rsvg(touch, 180).convert("RGB"))
    so = social_svg(); put("github/social-preview.svg", so); put("github/social-preview.png", rsvg(so, 1280, 640).convert("RGB"))
    for on in ("dark", "light"): put(f"readme/header-{on}.svg", header_svg(on))
    os.makedirs(os.path.join(B, "boot"), exist_ok=True)
    retro_boot(os.path.join(B, "boot/grow-retro@2x.webp")); put("boot/grow-modern@2x.svg", modern_boot())
    j, c = tokens(); put("tokens.json", j); put("tokens.css", c)

if __name__ == "__main__":
    build(); print(f"{len(expected())} files in {B}")
