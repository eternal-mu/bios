# SPDX-License-Identifier: MPL-2.0
"""The boot jingle as an emulator plays it: boot a BIOS's test cart, record the core's audio to memory (nothing is ever played) and judge the recording
with listen.py against the notes the exporter gives that chip. Run by `emuboot.py matrix <bios>` (one item per core), or by hand:

    emuboot.py jingle <bios> [--wav out.wav] [--core name]
"""
from __future__ import annotations

import array
import dataclasses
import os
import sys
import wave
from typing import Optional

from . import listen, picture, provision
from .libretro import Core, EmuError, MEMORY_SYSTEM_RAM
from .trace import Check, Trace

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "branding", "jingles", "src")
if SRC not in sys.path:
    sys.path.append(SRC)
import export  # noqa: E402
import score   # noqa: E402
import synth   # noqa: E402

FRAMES = 700            # the longest a boot is recorded for
AFTER = 60              # frames recorded past the hand-off
ON_PICTURE = 6          # frames between the first note and the first lit frame, either way

# bios: the chip the exporter voices it for ("modern": a sample of the modern voicing, `end` in seconds; tools/ps1run/run_jingle.py records it), the frames its startup gives the jingle, and the matrix's image case that has a startup picture
SYSTEMS = {
    "fds": {"chip": "2a03", "end": export.FDS_END},
    "a7800": {"chip": "tia", "end": export.A7800_END},
    "ps1": {"chip": "modern", "end": export.SAMPLE_SECONDS},
    "saturn": {"chip": "modern", "end": export.SAMPLE_SECONDS},
    "neogeo": {"chip": "ym2610", "end": export.NEO_END, "picture_after": 60, "after": 200},   # MVS only (runner.neogeo_jingle). The test cart goes back to the attract cycle at once, whose eye-catcher the recording runs through: it is silent. Its first frames show what video memory held at power-on; the screen is then blank until the eye-catcher
    "coleco": {"chip": "sn76489", "end": export.COLECO_END, "frames": 900},   # its title screen holds 770 frames (coleco/README.md)
}


def expected(bios: str, fps: float):
    """[(name, seconds after the first note, length in seconds, the score's frequency)], in the order they strike per voice."""
    s = SYSTEMS[bios]
    if s["chip"] == "modern":       # a sample plays at its own rate, whatever the picture's frame rate
        return [("%s %s" % (voice, pitch), start, length, score.hz(pitch)) for voice, pitch, start, length in synth.lines()]
    tones = export.tones(s["chip"], export.load("converge"), s["end"])
    return [("%s %s" % (t.voice, t.pitch), t.frame / fps, t.frames / fps, score.hz(t.pitch)) for t in tones if t.voice != "noise"]


def quiet_from(bios: str, fps: float) -> float:
    s = SYSTEMS[bios]
    return s["end"] + 0.1 if s["chip"] == "modern" else s["end"] / fps + 0.15


def record(plan, tmp: str, picture_after: int = 0, states: Optional[list] = None, after: int = AFTER, frames: int = FRAMES):
    """Boot the plan's cart: (stereo int16 samples, rate, fps, first frame with a picture, hand-off frame)."""
    sysdir = os.path.join(tmp, "system")
    os.makedirs(sysdir, exist_ok=True)
    for name, data in plan.sysdir_files.items():
        with open(os.path.join(sysdir, name), "wb") as f:
            f.write(data)
    pcm = array.array("h")
    lit = [None, False]             # the frame, and whether the last one drawn has more than one colour
    core = Core(provision.ensure_core(plan.core), sysdir, plan.options, defaults=plan.core == "geolith")    # as neogeo.run_geolith
    try:
        def look(w, h, px):
            lit[1] = len(set(memoryview(px).cast("I")[::3])) > 1

        core.video_sink = look
        core.audio_sink = pcm.frombytes
        core.load(plan.cart)
        fps, rate = core.av_info()
        handoff = noise = None
        for n in range(1, frames + 1):
            core.run(1)
            if lit[0] is None and lit[1] and n > picture_after:
                lit[0], core.video_sink = n, None
            block = core.memory(MEMORY_SYSTEM_RAM, plan.offset, plan.probe.size) if handoff is None else None
            if n == 1 and plan.probe.handed_off(block):
                noise = block          # no cart has run yet: that is what RAM held at power-on, until it changes
            if handoff is None and block != noise and plan.probe.handed_off(block):
                handoff = n
                if states is not None:
                    states.append(core.serialize())
            if handoff is not None and n >= handoff + after:
                break
    finally:
        core.close()
    return pcm, int(rate), fps, lit[0], handoff


def mono(pcm) -> list:
    return [(a + b) / 65536 for a, b in zip(pcm[::2], pcm[1::2])]


def judge(bios: str, pcm, rate: int, fps: float, lit: Optional[int]):
    samples = mono(pcm)
    checks = [Check(*c) for c in listen.check(samples, rate, expected(bios, fps), quiet_from(bios, fps))]
    start = listen.onset(samples, rate)
    if start is not None:
        apart = None if lit is None else start * fps - (lit - 1)
        checks.append(Check("on the picture", apart is not None and abs(apart) <= ON_PICTURE,
                            "no picture" if apart is None else "the first note is %+.1f frames from the first lit frame" % apart))
    return checks


def save(path: str, pcm, rate: int) -> None:
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm.tobytes())


def run(bios: str, plan, tmp: str, wav: Optional[str] = None, states: Optional[list] = None) -> Trace:
    trace = Trace(plan.core)
    try:
        s = SYSTEMS[bios]
        pcm, rate, fps, lit, handoff = record(plan, tmp, s.get("picture_after", 0), states, s.get("after", AFTER), s.get("frames", FRAMES))
        if wav:
            save(wav, pcm, rate)
        trace.checks = judge(bios, pcm, rate, fps, lit)
        trace.checks.append(Check("hand-off", handoff is not None, "frame %s" % handoff))
    except (EmuError, provision.ProvisionError, OSError) as e:
        trace.crashed = str(e).splitlines()[0][:200]
    return trace


def plans(plans_for_bios, bios: str):
    """The plans that record: every core's run of the image that has a startup picture (not the second image of a BIOS, which plays nothing)."""
    found = [p for p in plans_for_bios if bios in SYSTEMS and p.case == "boot"]
    layout = picture.LAYOUTS.get(bios)
    if layout and layout.cart:          # the usual test cart skips the title screen: the cart the drawn picture is looked at with
        root = os.path.dirname(os.path.dirname(os.path.dirname(SRC)))
        found = [dataclasses.replace(p, cart=os.path.join(root, layout.cart)) for p in found]
    return found
