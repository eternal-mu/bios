#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
"""Jingles preview page (MPL-2.0): python3 branding/jingles/src/page.py  ->  branding/jingles/index.html

The jingle sits beside the retro and the modern Grow animation (P2 Phosphor, the final palette); a play button per
voicing restarts the matching animation and plays the audio from t = 0. Nothing autoplays.
Styles follow the brand options page; the animation comes from make_options (read only, never edited here).
"""
import html, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "options", "src"))
import make_options as m  # noqa: E402
import render  # noqa: E402

P = "P2"
VOICINGS = (("ym2610", "retro", "Retro · YM2610", "Neo Geo: SSG squares, noise and FM"),
            ("sn76489", "retro", "Retro · SN76489", "ColecoVision: 3 squares and noise"),
            ("modern", "modern", "Modern", "Soft synth"))


def page():
    cards = []
    for name in render.names():
        s = render.load(name)
        btns = "".join(
            f'<button class="play" data-a="{name}-{k}" data-look="{look}" title="{html.escape(tip)}">'
            f'<span aria-hidden="true">▶</span> {lab}</button>'
            f'<audio id="{name}-{k}" preload="none" src="audio/{name}-{k}.ogg"></audio>'
            for k, look, lab, tip in VOICINGS)
        cards.append(f'<article class="opt"><h3>{html.escape(s["title"])}</h3><p>{html.escape(s["idea"])}</p>'
                     f'<div class="btns">{btns}</div></article>')
    modern = m.modern_boot("B4", P, font="'WM rbsans', system-ui, sans-serif").replace("<svg ", '<svg id="modern" ', 1)
    root = ";".join(f"--{k}:{v}" for k, v in m.modern(P).items())
    beats = json.dumps(render.BEATS)
    out = f'''<!doctype html><!-- SPDX-License-Identifier: MPL-2.0 --><meta charset="utf-8"><title>reliaBIOS boot jingles</title>
<style>@font-face{{font-family:'WM rbsans';src:url(../fonts/rbsans.woff2) format('woff2');font-weight:600;font-display:block}}
:root{{{root}}} body{{font:15px system-ui,sans-serif;background:#16181d;color:#e8e6e1;margin:32px}}
img,svg{{display:block}} .px{{image-rendering:pixelated}} .mk{{filter:url(#mask)}} h3{{margin:0 0 8px;font-weight:600}}
.wrap{{display:grid;grid-template-columns:auto 1fr;gap:40px;align-items:start}}
.boots{{position:sticky;top:24px;display:flex;flex-direction:column;gap:16px}} .boots figure{{margin:0}}
.boots img,.boots svg{{width:400px;height:auto;border-radius:8px}}
figcaption{{display:block;font-size:13px;color:#bbb;margin:4px 0}}
.opt{{background:#1d2026;border-radius:12px;padding:16px 20px;margin-bottom:16px;max-width:640px}} .opt p{{color:#bbb;margin:0 0 12px}}
.btns{{display:flex;flex-wrap:wrap;gap:8px}}
.play{{font:inherit;color:#e8e6e1;background:none;border:1px solid #444;border-radius:20px;padding:6px 16px;cursor:pointer}}
.play:hover{{background:#22252c}} .play[aria-pressed=true]{{background:#e8e6e1;color:#16181d}}
.play:focus-visible{{outline:3px solid #6FE3F2;outline-offset:2px}} .note{{color:#bbb;font-size:13px;max-width:640px}}</style>
<svg width="0" height="0" style="position:absolute"><filter id="mask" color-interpolation-filters="sRGB"><feColorMatrix type="matrix" values="{m.mask_matrix(P)}"/></filter></svg>
<h2>Boot jingles</h2>
<p class="note">The boot jingle, converge, synced to the Grow animation, in three voicings. Press a voicing to restart its animation with the sound; nothing plays on its own. Retro voicings use only what the chips can play. Source, renderer and playback notes: README.md.</p>
<div class="wrap"><div class="boots">
<figure><img id="retro" class="px mk" src="../options/img/B4-k3-mask.png" width="400" alt="Retro Grow animation"><figcaption>Retro Grow</figcaption></figure>
<figure>{modern}<figcaption>Modern Grow</figcaption></figure></div>
<section id="opts">{"".join(cards)}</section></div>
<script>const BEATS = {beats};  // the animation's beats the scores use (render.py)
const POSTER = "../options/img/B4-k3-mask.png", ANIM = "../options/img/B4-mask.webp";
const retro = document.getElementById("retro"), modern = document.getElementById("modern");
let timer = 0, run = 0;
function rest() {{ modern.pauseAnimations(); modern.setCurrentTime(1.6); retro.src = POSTER; }}
function stopAll() {{
  clearTimeout(timer);
  for (const a of document.querySelectorAll("audio")) {{ a.pause(); a.currentTime = 0; }}
  for (const b of document.querySelectorAll(".play")) b.setAttribute("aria-pressed", "false");
}}
for (const b of document.querySelectorAll(".play")) b.onclick = () => {{
  const a = document.getElementById(b.dataset.a), was = b.getAttribute("aria-pressed") === "true";
  stopAll(); rest(); if (was) return;
  b.setAttribute("aria-pressed", "true");
  if (b.dataset.look === "retro") retro.src = ANIM + "?r=" + (++run);  // a fresh copy starts at frame 0
  else {{ modern.setCurrentTime(0); modern.unpauseAnimations(); }}
  a.currentTime = 0; a.play();
  timer = setTimeout(() => {{ b.setAttribute("aria-pressed", "false"); if (b.dataset.look === "retro") retro.src = POSTER; else modern.pauseAnimations(); }},
                     b.dataset.look === "retro" ? 1950 : 2500);
}};
rest();
</script>
'''
    with open(os.path.join(render.ROOT, "index.html"), "w") as f:
        f.write(out)


if __name__ == "__main__":
    page()
