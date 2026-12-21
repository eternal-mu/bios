# SPDX-License-Identifier: MPL-2.0
"""gallery: record every reliaBIOS boot animation (picture and jingle) from power-on to the game hand-off into an mp4 + png per system, and write one
static index.html. Our own prebuilt images and the repo's own test carts only, on the pinned headless emulators; audio goes to files, never to a speaker.

  python3 -I tools/emuboot/gallery.py --out DIR [--only NAME ...] [--max-seconds N] [--root DIR]

Libretro systems (every BIOS except Neo Geo) run through the emuboot host with video and audio sinks; Neo Geo runs on MAME (Geolith draws this BIOS's start
screen black), dumping each frame from Lua and the sound through -wavwrite. A clip ends 0.5 s after the cart reports its pass marker (the hand-off happened and the cart runs; a power-up RAM pattern can fake a hand-off byte, not the pass marker) (Neo Geo ends at the pass marker: the cart's next request starts the eye-catcher again; a system with no readable result block runs a fixed time). Clips whose pictures are identical to an earlier variant of the same system are skipped and listed.
Re-run after a release; `--max-seconds` shortens every clip (the smoke test uses 1).
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import html
import json
import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

if __package__ in (None, ""):      # run as a script: put tools/ first, like emuboot.py does
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    __package__ = "emuboot"

from . import generic, neogeo, provision, runner
from .libretro import Core, EmuError, MEMORY_SYSTEM_RAM

MIN_SECONDS = 2.5           # a core that runs the cart at once (a result block already set at frame 1) still shows the BIOS's own animation: never cut a clip shorter
HOLD_FRAMES = 30            # the 0.5 s hold after the hand-off (CONTRIBUTING.md "Boot length")
TARGET_HEIGHT = 720
FIXED_SECONDS = {"a5200": 3.0}       # no readable result block (the core has no RAM pointer): the animation is 1.5 s, hand-off at frame 92
# ColecoVision: the plain test cart has the header that skips the BIOS title screen, so the core hands off at once and the picture never shows; the title variant does.
CART_OVERRIDE = {"coleco": "testcarts/coleco/prebuilt/coleco-calltest-title.rom"}
# Images whose README says they draw no boot screen: not recorded, listed on the page (checked against the recordings: a black picture).
NO_SCREEN = {"lynx": "no boot screen: the 512-byte boot ROM draws nothing and adds no delay by design",
             "odyssey2": "no boot screen: the 1 KiB image draws no mark (it only clears the screen and starts a tune)",
             "a7800-pal": "no boot screen: PAL plays no animation and hands off after about 3 frames"}
NEOGEO_FPS = 59.1856
MAX_SECONDS = 30.0


class RecordError(Exception):
    pass


@dataclass
class Clip:
    name: str                 # file stem: "lynx", "neogeo-mvs-eu"
    title: str                # the card heading
    bios: str                 # the BIOS dir
    version: str
    seconds: float = 0.0
    digest: str = ""          # sha256 over the video frames: variants with the same digest look the same
    note: str = ""            # variant note
    skipped: str = ""         # why there is no clip ("identical to X", "not recorded yet: ...")
    has_audio_signal: bool = False


# ---- encoding ----

def scale_factor(height: int, target: int = TARGET_HEIGHT) -> int:
    """The integer nearest-neighbour factor that brings `height` closest to `target` without passing it (at least 1)."""
    return max(1, target // height)


def encode(video_raw: str, audio_raw: Optional[str], width: int, height: int, fps: float, rate: int, out: str, audio_fmt: str = "s16le") -> None:
    k = scale_factor(height)
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgra", "-s", "%dx%d" % (width, height), "-framerate", "%.5f" % fps, "-i", video_raw]
    if audio_raw:
        cmd += (["-f", audio_fmt, "-ar", str(rate), "-ac", "2", "-i", audio_raw] if audio_fmt != "wav" else ["-i", audio_raw])
    else:     # a core that made no sound still gets an audio stream, so every file plays the same everywhere
        cmd += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
    cmd += ["-vf", "scale=iw*%d:ih*%d:flags=neighbor,pad=ceil(iw/2)*2:ceil(ih/2)*2,format=yuv420p" % (k, k),
            "-c:v", "libx264", "-preset", "medium", "-crf", "16", "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-shortest", "-movflags", "+faststart", out]
    subprocess.run(cmd, check=True)


def poster(mp4: str, png: str, at: float) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", "%.3f" % at, "-i", mp4, "-frames:v", "1", png], check=True)


def probe_streams(path: str) -> Dict[str, float]:
    """{"video": n, "audio": n, "duration": seconds} of a media file, from ffprobe."""
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type:format=duration", "-of", "json", path], capture_output=True, text=True, check=True)
    data = json.loads(r.stdout)
    types = [s["codec_type"] for s in data.get("streams", [])]
    return {"video": types.count("video"), "audio": types.count("audio"), "duration": float(data.get("format", {}).get("duration", 0))}


def peak(raw: str, skip: int = 0) -> int:
    """The loudest sample (0..32768) of a raw signed 16-bit little-endian file, after `skip` header bytes."""
    import array
    top = 0
    with open(raw, "rb") as f:
        f.seek(skip)
        while True:
            chunk = f.read(1 << 18)
            if len(chunk) < 2:
                return top
            a = array.array("h", chunk[:len(chunk) // 2 * 2])
            if sys.byteorder == "big":
                a.byteswap()
            top = max(top, max(a), -min(a))


def has_signal(raw: str, skip: int = 0) -> bool:
    """True when the audio is more than rounding noise (a peak above 0.3 % of full scale)."""
    return peak(raw, skip) > 100


# ---- libretro systems ----

def libretro_plans(root: str, only: Optional[List[str]]) -> "tuple[list[tuple[str, generic.Plan]], list[Clip]]":
    plans, skipped = [], []
    for bios, g in runner.GENERIC.items():
        cfg = _cfg(root, bios)
        ver = cfg.get("bios", {}).get("version", "")
        if only and not any(o == bios or o.startswith(bios + "-") for o in only):
            continue
        if bios in NO_SCREEN:
            skipped.append(Clip(bios, _title(bios), bios, ver, skipped=NO_SCREEN[bios]))
            continue
        ps, why = generic.plan_for(root, bios, g["cart"], g["cores"][:1], g.get("options"), g.get("extra"), g.get("bios_in_ram", False))
        if why:
            skipped.append(Clip(bios, _title(bios), bios, ver, skipped="not recorded yet: " + why))
            continue
        for p in ps:
            if bios in CART_OVERRIDE:       # a test cart whose header lets the BIOS show its own screens
                p.cart = os.path.join(root, CART_OVERRIDE[bios])
            name = bios if p.case == "boot" else "%s-%s" % (bios, p.case.replace("boot-", ""))
            if name in NO_SCREEN:
                skipped.append(Clip(name, _title(bios) + " (%s)" % p.case.replace("boot-", "").upper(), bios, ver, skipped=NO_SCREEN[name]))
                continue
            plans.append((name, p))
    return plans, skipped


def _cfg(root: str, bios: str) -> dict:
    with open(os.path.join(root, bios, "bios.toml"), "rb") as f:
        return tomllib.load(f)


TITLES = {"a5200": "Atari 5200", "a7800": "Atari 7800", "coleco": "ColecoVision", "fds": "Famicom Disk System", "intv": "Intellivision", "lynx": "Atari Lynx",
          "neogeo": "Neo Geo", "odyssey2": "Odyssey2 / Videopac"}


def _title(bios: str) -> str:
    return TITLES.get(bios, bios)


def clip_limit(fps: float, max_seconds: float, readable: bool, fixed_seconds: float) -> int:
    """Frames to record at most. A readable cart ends the clip at its pass marker, so the check's shorter run length
    (sized for a tick counter that must not wrap) does not cut a long boot screen short."""
    limit = int(min(max_seconds, MAX_SECONDS) * fps)
    if not readable:
        limit = min(limit, int(fixed_seconds * fps))
    return limit


def record_libretro(name: str, plan: generic.Plan, bios: str, version: str, out: str, max_seconds: float) -> Clip:
    """Boot the plan's cart on its core and record to <out>/<name>.mp4 + .png."""
    clip = Clip(name, _title(bios) + ("" if plan.case == "boot" else " (%s)" % plan.case.replace("boot-", "").upper()), bios, version)
    if plan.source == "state":
        plan = generic.Plan(**dict(plan.__dict__, source="ram"))     # no result block to read: a fixed length (FIXED_SECONDS)
        readable = False
    else:
        readable = True
    with tempfile.TemporaryDirectory(prefix="gallery-") as tmp:
        sysdir = os.path.join(tmp, "system")
        os.makedirs(sysdir)
        for fname, data in plan.sysdir_files.items():
            with open(os.path.join(sysdir, fname), "wb") as f:
                f.write(data)
        cart = plan.cart
        if plan.core == "o2em" and os.path.getsize(cart) == 1024:
            cart = os.path.join(tmp, "cart.bin")
            with open(plan.cart, "rb") as src, open(cart, "wb") as dst:
                dst.write(src.read().ljust(2048, b"\0"))
        if plan.nmi is not None:
            from cvcase import cvcase
            cart = os.path.join(tmp, "cart.rom")
            with open(plan.cart, "rb") as src, open(cart, "wb") as dst:
                dst.write(cvcase.enable_nmi(src.read(), plan.nmi))
        vraw, araw = os.path.join(tmp, "v.raw"), os.path.join(tmp, "a.raw")
        vf, af = open(vraw, "wb"), open(araw, "wb")
        last: List = [None]
        got = [False]
        size = [0, 0]
        h = hashlib.sha256()

        lit = [False]

        def on_video(w, hgt, px):
            lit[0] = lit[0] or any(px[i:i + 3] != b"\0\0\0" for i in range(0, len(px), 4 * 7))
            last[0] = px
            got[0] = True
            size[0], size[1] = w, hgt

        core = Core(provision.ensure_core(plan.core), sysdir, plan.options)
        try:
            core.video_sink = on_video
            core.audio_sink = af.write
            core.load(cart)
            fps, rate = core.av_info()
            limit = clip_limit(fps, max_seconds, readable, FIXED_SECONDS.get(bios, 3.0))
            end: Optional[int] = None
            for n in range(1, limit + 1):
                got[0] = False
                core.run(1)
                if last[0] is None:
                    raise RecordError("the core drew no picture")
                vf.write(last[0])
                h.update(last[0])
                if readable and end is None and plan.probe.passed(core.memory(MEMORY_SYSTEM_RAM, plan.offset, plan.probe.size)):
                    end = n + HOLD_FRAMES
                if end is not None and n >= max(end, int(MIN_SECONDS * fps)):
                    break
            else:
                n = limit
        finally:
            core.close()
            vf.close()
            af.close()
        clip.seconds = n / fps
        clip.digest = h.hexdigest()[:16]
        if not lit[0]:
            clip.skipped = "no boot screen: the BIOS draws nothing before the hand-off on this emulator"
            return clip
        clip.has_audio_signal = has_signal(araw)
        mp4 = os.path.join(out, name + ".mp4")
        encode(vraw, araw, size[0], size[1], fps, int(rate), mp4)
        poster(mp4, os.path.join(out, name + ".png"), min(1.2, clip.seconds / 2 if clip.seconds < 1.2 else 1.2))
    return clip


# ---- Neo Geo on MAME ----

NEO_LUA = r'''
if _G.__gallery then return end
_G.__gallery = true
local frames_out = io.open(%(video)r, "wb")
local info = io.open(%(info)r, "w")
local machine = manager.machine
local sp = machine.devices[":maincpu"].spaces["program"]
local scr = machine.screens[":screen"]
local n, handoff = 0, nil
emu.register_frame_done(function()
  n = n + 1
  if not handoff and sp:read_u32(0x100024) == 0x52424f4b then handoff = n end
  local px = scr:pixels()
  if #px ~= scr.width * scr.height * 4 then info:write(string.format("X %%d %%d\n", n, #px)) end
  frames_out:write(px)
  if n == 1 then info:write(string.format("%%d %%d\n", scr.width, scr.height)) end
  if (handoff and n >= handoff) or n >= %(limit)d then
    info:write(string.format("N %%d %%s\n", n, tostring(handoff)))
    frames_out:close()
    info:close()
    machine:exit()
  end
end)
'''

NEO_VARIANTS = [("mvs", "eu"), ("mvs", "us"), ("aes", "eu")]     # MAME 0.264 has no BIOS of the same name as our Japan and Asia images; emuboot checks Europe in MAME for the same reason
NEO_REGION_NAMES = {"eu": "Europe", "us": "USA", "jp": "Japan", "as": "Asia"}


def neogeo_clips(root: str, tmp: str, out: str, max_seconds: float, only: Optional[List[str]], seen: Dict[str, str]) -> List[Clip]:
    cfg = _cfg(root, "neogeo")
    version = cfg["bios"]["version"]
    entries, images, comps, swap = runner.neogeo_inputs(root, tmp, True)
    by = {(e["system"], e["region"]): e for e in entries if "region" in e}
    with open(os.path.join(root, neogeo.CART), "rb") as f:
        cart = neogeo.with_eyecatch_flag(f.read(), 0)       # flag 0: the system draws its own boot screen before the cart
    clips: List[Clip] = []
    for system, region in NEO_VARIANTS:
        name = "neogeo-%s-%s" % (system, region)
        if only and not any(o in (name, "neogeo", "neogeo-" + system) for o in only):
            continue
        e = by.get((system, region))
        if not e:
            continue
        clip = Clip(name, "Neo Geo %s, %s" % (system.upper(), NEO_REGION_NAMES[region]), "neogeo", version)
        try:
            _record_mame(clip, e, images, comps, swap, cart, os.path.join(tmp, name), out, max_seconds)
        except (RecordError, provision.ProvisionError, subprocess.CalledProcessError, OSError) as ex:
            clip.skipped = "not recorded yet: " + str(ex).splitlines()[0][:160]
            clips.append(clip)
            continue
        if clip.skipped:
            clips.append(clip)
            continue
        twin = seen.get(clip.digest)
        if twin:
            clip.skipped = "identical to %s" % twin
            for ext in (".mp4", ".png"):
                os.unlink(os.path.join(out, name + ext))
        else:
            seen[clip.digest] = name
        clips.append(clip)
    return clips


def _record_mame(clip: Clip, entry: dict, images: Dict[str, bytes], comps: Dict[str, bytes], swap: bool, cart: bytes, tmp: str, out: str, max_seconds: float) -> None:
    system, region = entry["system"], entry["region"]
    exe, extra = provision.ensure_mame()
    sysdir = os.path.join(tmp, "system")
    roms, hashdir, home = (os.path.join(tmp, d) for d in ("roms", "hash", "home"))
    for d in (os.path.join(roms, "neogeo"), hashdir, home):
        os.makedirs(d, exist_ok=True)
    zpath = neogeo.sysdir_for_image(sysdir, system, region, images[entry["file"]], comps, swap)
    shutil.copy(zpath, os.path.join(roms, os.path.basename(zpath)))
    xml, files = neogeo.mame_softlist(cart)
    neogeo.zip_members(os.path.join(roms, "neogeo", "rbtest.zip"), files)
    with open(os.path.join(hashdir, "neogeo.xml"), "w") as f:
        f.write(xml)
    vraw, info, wav, lua = (os.path.join(tmp, n) for n in ("v.raw", "info.txt", "a.wav", "g.lua"))
    limit = int(min(max_seconds, MAX_SECONDS) * NEOGEO_FPS)
    keep = os.environ.get("GALLERY_KEEP")
    with open(lua, "w") as f:
        f.write(NEO_LUA % {"video": vraw, "info": info, "limit": limit})
    bios = neogeo.MAME_BIOS[region] if system == "mvs" else ("japan" if region == "jp" else "euro")
    cmd = [exe, "neogeo" if system == "mvs" else "aes", "rbtest", "-bios", bios, "-rompath", roms, "-hashpath", hashdir, "-homepath", home, "-inipath", home,
           "-cfg_directory", home, "-nvram_directory", home, "-snapshot_directory", home, "-video", "none", "-sound", "none", "-samplerate", "48000", "-nothrottle",
           "-skip_gameinfo", "-wavwrite", wav, "-autoboot_script", lua, "-seconds_to_run", str(int(limit / NEOGEO_FPS) + 30)]
    try:     # MAME's own output is dropped, as in emuboot: it lists the checksums of the original ROMs
        subprocess.run(cmd, env=dict(os.environ, HOME=home, **extra), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=600)
    except subprocess.TimeoutExpired:
        raise RecordError("MAME did not finish in time")
    if not (os.path.isfile(info) and os.path.isfile(vraw)):
        raise RecordError("MAME wrote no picture")
    lines = open(info).read().splitlines()
    end = [ln for ln in lines if ln.startswith("N ")]
    if not lines or not end:
        raise RecordError("MAME exited before the recording ended")
    w, h = (int(x) for x in lines[0].split())
    if keep:
        shutil.copytree(tmp, keep, dirs_exist_ok=True)
    frames, handoff = int(end[0].split()[1]), end[0].split()[2]
    if handoff == "nil" and max_seconds >= MAX_SECONDS:
        raise RecordError("the cart never saw the hand-off")
    digest = hashlib.sha256()
    with open(vraw, "rb") as f:
        while True:
            chunk = f.read(1 << 20)
            if not chunk:
                break
            digest.update(chunk)
    clip.digest = digest.hexdigest()[:16]
    clip.seconds = frames / NEOGEO_FPS
    with open(vraw, "rb") as f:
        raw = f.read()
    if not any(max(raw[c::4 * 251]) > 0x40 for c in (0, 1, 2)):
        clip.skipped = "no boot screen: the AES BIOS leaves the screen to the game" if system == "aes" else "no boot screen was drawn"
        return
    clip.has_audio_signal = os.path.isfile(wav) and os.path.getsize(wav) > 44 and has_signal(wav, 44)
    mp4 = os.path.join(out, clip.name + ".mp4")
    encode(vraw, wav if os.path.isfile(wav) else None, w, h, NEOGEO_FPS, 48000, mp4, "wav")
    poster(mp4, os.path.join(out, clip.name + ".png"), min(1.2, clip.seconds / 2 if clip.seconds < 1.2 else 1.2))


# ---- the page ----

def page(clips: List[Clip], commit: str, date: str) -> str:
    cards = []
    for c in clips:
        if c.skipped.startswith("identical"):
            continue
        if c.skipped:
            cards.append('<section class="card off"><h2>%s</h2><p class="meta">BIOS %s</p><p>%s</p></section>' % (html.escape(c.title), html.escape(c.version), html.escape(c.skipped)))
            continue
        silent = "" if c.has_audio_signal else " &middot; no sound in this boot"
        cards.append('<section class="card"><h2>%s</h2><p class="meta">BIOS %s &middot; %.1f s%s</p>'
                     '<video controls loop preload="metadata" poster="%s.png" src="%s.mp4"></video></section>'
                     % (html.escape(c.title), html.escape(c.version), c.seconds, silent, html.escape(c.name), html.escape(c.name)))
    skipped = [c for c in clips if c.skipped.startswith("identical")]
    same = ""
    if skipped:
        same = '<p class="meta">Same picture as another clip, so not repeated: %s.</p>' % html.escape(", ".join("%s (%s)" % (c.title, c.skipped) for c in skipped))
    return ('<!doctype html>\n<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>reliaBIOS boot animations</title><style>'
            'body{background:#111;color:#ddd;font:16px/1.4 system-ui,sans-serif;margin:0;padding:1.5em}h1{margin:0 0 .2em;font-size:1.6em}'
            '.meta{color:#999;font-size:.9em;margin:.2em 0 .6em}.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(340px,1fr));gap:1em;margin-top:1em}'
            '.card{background:#1b1b1b;border-radius:12px;padding:1em}.card h2{margin:0;font-size:1.1em}.card video{width:100%%;border-radius:6px;background:#000;display:block}'
            '.off{opacity:.7}</style></head><body><h1>reliaBIOS boot animations</h1>'
            '<p class="meta">Recorded from reliaBIOS main at commit %s, %s. Boot screen and jingle from power-on to the game hand-off, on our own images with our own test carts.</p>'
            '%s<div class="grid">%s</div></body></html>\n' % (html.escape(commit), html.escape(date), same, "\n".join(cards)))


def git_info(root: str) -> Tuple[str, str]:
    def git(*a):
        return subprocess.run(["git", "-C", root] + list(a), capture_output=True, text=True).stdout.strip()
    sha = git("rev-parse", "--short", "origin/main") or git("rev-parse", "--short", "HEAD")
    date = git("log", "-1", "--format=%cs", "origin/main") or git("log", "-1", "--format=%cs", "HEAD") or datetime.date.today().isoformat()
    return sha, date


def run(root: str, out: str, only: Optional[List[str]] = None, max_seconds: float = MAX_SECONDS, log=print) -> List[Clip]:
    os.makedirs(out, exist_ok=True)
    clips: List[Clip] = []
    seen: Dict[str, str] = {}
    plans, skipped = libretro_plans(root, only)
    clips += skipped
    for name, plan in plans:
        bios = next(b for b in runner.GENERIC if name == b or name.startswith(b + "-"))
        version = _cfg(root, bios).get("bios", {}).get("version", "")
        try:
            c = record_libretro(name, plan, bios, version, out, max_seconds)
        except (RecordError, EmuError, provision.ProvisionError, subprocess.CalledProcessError, OSError) as ex:
            clips.append(Clip(name, _title(bios), bios, version, skipped="not recorded yet: " + str(ex).splitlines()[0][:160]))
            log("%s: %s" % (name, clips[-1].skipped))
            continue
        twin = None if c.skipped else seen.get("%s:%s" % (bios, c.digest))
        if twin:
            c.skipped = "identical to %s" % twin
            for ext in (".mp4", ".png"):
                os.unlink(os.path.join(out, name + ext))
        else:
            if not c.skipped:
                seen["%s:%s" % (bios, c.digest)] = name
        clips.append(c)
        log("%s: %s" % (name, c.skipped or "%.1f s%s" % (c.seconds, "" if c.has_audio_signal else ", silent")))
    if not only or any(o.startswith("neogeo") for o in only):
        with tempfile.TemporaryDirectory(prefix="gallery-neo-") as tmp:
            for c in neogeo_clips(root, tmp, out, max_seconds, only, {}):
                clips.append(c)
                log("%s: %s" % (c.name, c.skipped or "%.1f s%s" % (c.seconds, "" if c.has_audio_signal else ", silent")))
    order = list(TITLES)
    clips.sort(key=lambda c: (order.index(c.bios) if c.bios in order else 99, c.name))
    sha, date = git_info(root)
    with open(os.path.join(out, "index.html"), "w") as f:
        f.write(page(clips, sha, date))
    with open(os.path.join(out, "clips.json"), "w") as f:
        json.dump([c.__dict__ for c in clips], f, indent=1)
    return clips


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", required=True)
    ap.add_argument("--only", nargs="*", help="system or clip names (lynx, neogeo, neogeo-mvs-eu, a7800-pal)")
    ap.add_argument("--max-seconds", type=float, default=MAX_SECONDS)
    ap.add_argument("--root", default=runner.root_dir())
    args = ap.parse_args(argv)
    clips = run(args.root, args.out, args.only, args.max_seconds)
    return 0 if any(not c.skipped for c in clips) else 1


if __name__ == "__main__":
    sys.exit(main())
