# SPDX-License-Identifier: MPL-2.0
"""Neo Geo: the system folders, the cart variants and the two emulator adapters (Geolith through libretro, MAME headless with a Lua probe).

The cart (testcarts/neogeo) writes a result block in work RAM at $100000: "NGRB" at +0 once the BIOS handed control to it, a vblank counter at
+$14 (long), and "RBOK" at +$24 once the boot reached the game's normal USER requests. The probe reads the first 64 bytes of it.
"""
from __future__ import annotations

import hashlib
import os
import struct
import subprocess
import tempfile
import time
import zipfile
import zlib
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from . import provision
from .libretro import Core, EmuError, MEMORY_SYSTEM_RAM
from .trace import Probe, Snap, Trace, frame_digest

CART = "testcarts/neogeo/prebuilt/reliabios-neogeo-card-test.neo"
GOLDEN = "testcarts/neogeo/golden/frames.json"
RESULT_BYTES = 0x40
FRAMES = 420                 # long enough for the MVS cart that owns its screen (header flag 1 or 2) to hand off and run
KEY_FRAMES = (10, 25, 40, 120, 239, 270, 300)   # the MVS start screen is blank for 232 blanks, so the eye-catcher (after the cart's request 0) shows from 270 on
HANDOFF_BY = 250             # the latest frame by which the MVS hand-off must arrive with the test cart (ours: 234); AES is far sooner
ALIVE_WINDOW = 10            # frames the cart's tick counter must have moved in at the end
EYECATCH_WINDOW = 150        # the MVS BIOS-run eye-catcher (header flag 0) holds the cart out of its game path for 90 frames at a time
SNAP_EVERY = 5
FLAG_OFFSET = 0x114          # the cart header's eye-catcher flag: 0 the system shows it, 1 the game does, 2 none

# The member name each emulator reads for a BIOS (system, region), from tools/release/README.md "What emulators load from a system folder".
GEOLITH_MVS = {"eu": "sp-s2.sp1", "us": "sp-u2.sp1", "jp": "japan-j3.bin", "as": "sp-45.sp1"}
MAME_BIOS = {"eu": "euro", "us": "us", "jp": "japan", "as": "asia"}


def member_name(system: str, region: str) -> str:
    if system == "mvs":
        return GEOLITH_MVS[region]
    return "neo-po.bin" if region == "jp" else "neo-epo.bin"


def container_name(system: str) -> str:
    return "neogeo.zip" if system == "mvs" else "aes.zip"


def probe() -> Probe:
    return Probe(RESULT_BYTES,
                 handed_off=lambda r: r[0:4] == b"NGRB",
                 passed=lambda r: r[0x24:0x28] == b"RBOK",
                 ticks=lambda r: struct.unpack(">I", r[0x14:0x18])[0])


# ---- the cart ----

def alive_window(system: str, case: str) -> int:
    """How far back the tick counter must have moved at the end. The MVS system eye-catcher runs after request 0 and after
    every return with function code 2, so a flag-0 cart is silent for its whole length between launches."""
    return EYECATCH_WINDOW if system == "mvs" and case == "eyecatch" else ALIVE_WINDOW


def with_eyecatch_flag(neo: bytes, value: int) -> bytes:
    """A copy of a .neo cart with the header's eye-catcher flag ($114 in the P ROM) set. The P ROM is stored word-swapped after the 4096-byte header."""
    if neo[:3] != b"NEO":
        raise ValueError("not a .neo file")
    out = bytearray(neo)
    out[4096 + (FLAG_OFFSET ^ 1)] = value
    return bytes(out)


def eyecatch_flag(neo: bytes) -> int:
    return neo[4096 + (FLAG_OFFSET ^ 1)]


def neo_parts(neo: bytes) -> Dict[str, bytes]:
    """The ROMs of a .neo file by MAME region role: p (word-swapped as stored), s, m, v, c."""
    sizes = struct.unpack_from("<6I", neo, 4)
    out, off = {}, 4096
    for name, size in zip(("p", "s", "m", "v1", "v2", "c"), sizes):
        out[name] = neo[off:off + size]
        off += size
    return out


def mame_softlist(neo: bytes) -> Tuple[str, Dict[str, bytes]]:
    """The software-list XML entry MAME needs for this cart (it loads Neo Geo carts only through a list) and the ROM files of its zip."""
    p = neo_parts(neo)
    half = len(p["c"]) // 2
    files = {"p1": p["p"], "s1": p["s"], "m1": p["m"], "v1": p["v1"], "c1": p["c"][:half], "c2": p["c"][half:]}

    def h(b: bytes) -> str:
        return 'crc="%08x" sha1="%s"' % (zlib.crc32(b) & 0xFFFFFFFF, hashlib.sha1(b).hexdigest())

    xml = ('<?xml version="1.0"?>\n<!DOCTYPE softwarelist SYSTEM "softwarelist.dtd">\n<softwarelist name="neogeo" description="reliaBIOS boot check">\n'
           '<software name="rbtest"><description>reliaBIOS boot check cart</description><year>2026</year><publisher>reliaBIOS</publisher>\n'
           '<sharedfeat name="release" value="MVS,AES" /><sharedfeat name="compatibility" value="MVS,AES" />\n<part name="cart" interface="neo_cart">\n'
           '<dataarea name="maincpu" width="16" endianness="big" size="0x%x"><rom loadflag="load16_word_swap" name="p1" offset="0" size="0x%x" %s /></dataarea>\n'
           '<dataarea name="fixed" size="0x%x"><rom name="s1" offset="0" size="0x%x" %s /></dataarea>\n'
           '<dataarea name="audiocpu" size="0x%x"><rom name="m1" offset="0" size="0x%x" %s /></dataarea>\n'
           '<dataarea name="ymsnd:adpcma" size="0x%x"><rom name="v1" offset="0" size="0x%x" %s /></dataarea>\n'
           '<dataarea name="sprites" size="0x%x"><rom loadflag="load16_byte" name="c1" offset="0" size="0x%x" %s />'
           '<rom loadflag="load16_byte" name="c2" offset="1" size="0x%x" %s /></dataarea>\n</part></software></softwarelist>\n') % (
        len(p["p"]), len(p["p"]), h(files["p1"]), len(p["s"]), len(p["s"]), h(files["s1"]), len(p["m"]), len(p["m"]), h(files["m1"]),
        len(p["v1"]), len(p["v1"]), h(files["v1"]), len(p["c"]), half, h(files["c1"]), half, h(files["c2"]))
    return xml, files


def with_parked_m1(neo: bytes) -> bytes:
    """A copy of a .neo cart with a small sound program that always idles in RAM, as a driver parked by $01 does: $01 parks and answers $01, $03 starts
    over. The test cart's own M ROM is two instructions, which run on into whatever the eye-catcher maps there: nothing to compare two boots by."""
    sizes = struct.unpack_from("<6I", neo, 4)
    at = 4096 + sizes[0] + sizes[1]
    m = bytearray(sizes[2])
    for offset, code in ((0x00, "f3 31fcff d308 c38000"),                                       # di; ld sp; NMI on; jp park
                         (0x66, "f5 db00 fe01 2808 fe03 ca0000 f1 ed45 31fcff 3e01 d30c c38000"),  # $01: answer, park; $03: from the start
                         (0x80, "3ec3 32fdff 3efd 32feff 3eff 32ffff c3fdff")):                    # park: jp $FFFD at $FFFD
        code = bytes.fromhex(code)
        m[offset:offset + len(code)] = code
    return neo[:at] + bytes(m) + neo[at + sizes[2]:]


# ---- the save state at hand-off ----

STATE_Z80 = 2103          # Geolith's state ends with the Z80 (registers, its 2 KiB of RAM, four bank words) and one more byte
STATE_RTC, STATE_YM_TIMERS, STATE_FM, STATE_ADPCM, STATE_SSG, STATE_RESAMPLER = 55, 12, 895, 305, 56, 16   # the sections before it, in order


def _unreadable(size: int) -> List[Tuple[int, int]]:
    """The fields of the state no program on either CPU can read, or that differ between any two runs."""
    z80 = size - STATE_Z80
    ssg = z80 - STATE_RESAMPLER - STATE_SSG
    fm = ssg - STATE_ADPCM - STATE_FM
    rtc = fm - STATE_YM_TIMERS - STATE_RTC
    phases = fm + STATE_FM - 24 * 13
    return ([(10, 18),                          # the Z80's and the YM2610's cycle remainders
             (rtc, rtc + STATE_RTC),            # the calendar chip: the host's clock
             (fm + 45, fm + 46),                # the key command register ($28), write only
             (fm + 517, fm + 519),              # the chip's address latch
             (fm + 546, fm + 547),              # its clock divider, which the core does not reset between the two runs of one process
             (ssg, ssg + 24), (ssg + 32, ssg + 40),   # the square and noise generators' counters
             (z80 + 18, z80 + 26), (z80 + 27, z80 + 28)]   # the Z80's shadow registers and refresh counter
            + [(phases + 13 * i, phases + 13 * i + 4) for i in range(24)])   # the FM operators' phases


def state_differences(a: bytes, b: bytes) -> List[str]:
    """Where two Geolith save states differ, outside what _unreadable names."""
    if len(a) != len(b) or len(a) < 0x30000:
        return ["no comparable save state"]
    hidden = _unreadable(len(a))
    return ["%06X" % i for i in range(len(a)) if a[i] != b[i] and not any(lo <= i < hi for lo, hi in hidden)]


# ---- system folders ----

def swap16(data: bytes) -> bytes:
    out = bytearray(data)
    out[0::2], out[1::2] = data[1::2], data[0::2]
    return bytes(out)


def zip_members(path: str, members: Dict[str, bytes]) -> None:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name in sorted(members):
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, members[name])


def sysdir_for_image(sysdir: str, system: str, region: str, image: bytes, comps: Dict[str, bytes], swap: bool = True) -> str:
    """Write the one container this system needs (neogeo.zip or aes.zip) into `sysdir`: the image under the name the emulators read for its region, plus
    the companions the system needs (MVS: sm1, sfix, zoom; AES: zoom). Returns the container's path."""
    members = {member_name(system, region): swap16(image) if swap else image, "000-lo.lo": comps["zoom"]}
    if system == "mvs":
        members["sfix.sfix"] = comps["sfix"]
        members["sm1.sm1"] = comps["sm1"]
    os.makedirs(sysdir, exist_ok=True)
    path = os.path.join(sysdir, container_name(system))
    zip_members(path, members)
    return path


# ---- emulator adapters ----

@dataclass
class Job:
    emu: str            # geolith | mame
    system: str         # mvs | aes
    region: str
    sysdir: str         # holds neogeo.zip or aes.zip
    cart: bytes         # a .neo file
    frames: int = FRAMES
    keys: Tuple[int, ...] = KEY_FRAMES


def run_geolith(job: Job, tmp: str) -> Trace:
    trace = Trace("geolith")
    try:
        so = provision.ensure_core("geolith")
        cart = os.path.join(tmp, "cart.neo")
        with open(cart, "wb") as f:
            f.write(job.cart)
        # defaults: without an answer to geolith_palette the core never builds its colour table and draws every frame black
        core = Core(so, job.sysdir, {"geolith_system_type": job.system, "geolith_region": job.region}, defaults=True)
        try:
            core.load(cart)
            for n in range(1, job.frames + 1):
                core.capture = n in job.keys
                core.run(1)
                if n % SNAP_EVERY == 0 or n in job.keys:
                    snap = Snap(n, core.memory(MEMORY_SYSTEM_RAM, 0, RESULT_BYTES))
                    if n in job.keys and core.shot:
                        w, h, px = core.shot
                        snap.digest = frame_digest(w, h, px)
                        trace.shots[n] = (w, h, px)
                    trace.snaps.append(snap)
                trace.frames_run = n
        finally:
            core.close()
    except (EmuError, provision.ProvisionError, OSError) as e:
        trace.crashed = str(e).splitlines()[0][:200]
    return trace


MAME_LUA = r'''
if _G.__emuboot then return end
_G.__emuboot = true
local out = io.open(%(out)r, "w")
local keys = {%(keys)s}
local frames, every = %(frames)d, %(every)d
local n, resets = 0, 0
local machine = manager.machine
local sp = machine.devices[":maincpu"].spaces["program"]
local scr = machine.screens[":screen"]
emu.add_machine_reset_notifier(function() if n > 0 then resets = resets + 1 end end)
emu.register_frame_done(function()
  n = n + 1
  if n %% every == 0 or keys[n] then
    local t = {}
    for i = 0, %(size)d - 1 do t[#t + 1] = string.format("%%02x", sp:read_u8(0x100000 + i)) end
    out:write(string.format("S %%d %%s\n", n, table.concat(t)))
  end
  if keys[n] then
    local f = io.open(%(pxdir)r .. "/px" .. n .. ".bin", "wb")
    f:write(scr:pixels())
    f:close()
    out:write(string.format("K %%d %%d %%d\n", n, scr.width, scr.height))
  end
  if n >= frames then
    out:write(string.format("R %%d\nD\n", resets))
    out:close()
    machine:exit()
  end
end)
'''


def run_mame(job: Job, tmp: str) -> Trace:
    trace = Trace("mame")
    try:
        exe, extra = provision.ensure_mame()
    except provision.ProvisionError as e:
        trace.crashed = str(e).splitlines()[0][:200]
        return trace
    roms, hashdir, home = (os.path.join(tmp, d) for d in ("roms", "hash", "home"))
    for d in (os.path.join(roms, "neogeo"), hashdir, home):
        os.makedirs(d, exist_ok=True)
    cont = container_name(job.system)
    with open(os.path.join(job.sysdir, cont), "rb") as src, open(os.path.join(roms, cont), "wb") as dst:
        dst.write(src.read())
    xml, files = mame_softlist(job.cart)
    zip_members(os.path.join(roms, "neogeo", "rbtest.zip"), files)
    with open(os.path.join(hashdir, "neogeo.xml"), "w") as f:
        f.write(xml)
    result = os.path.join(tmp, "result.txt")
    lua = os.path.join(tmp, "probe.lua")
    with open(lua, "w") as f:
        f.write(MAME_LUA % {"out": result, "keys": ",".join("[%d]=true" % k for k in job.keys), "frames": job.frames, "every": SNAP_EVERY,
                            "size": RESULT_BYTES, "pxdir": tmp})
    cmd = [exe, "neogeo" if job.system == "mvs" else "aes", "rbtest", "-bios", MAME_BIOS[job.region] if job.system == "mvs" else "euro",
           "-rompath", roms, "-hashpath", hashdir, "-homepath", home, "-inipath", home, "-cfg_directory", home, "-nvram_directory", home,
           "-snapshot_directory", home, "-video", "none", "-sound", "none", "-nothrottle", "-skip_gameinfo",
           "-autoboot_script", lua, "-seconds_to_run", str(job.frames // 50 + 30)]
    try:
        # MAME's own output is dropped: it lists the checksums of the ROMs it expects, and those never go in a log.
        subprocess.run(cmd, env=dict(os.environ, HOME=home, **extra), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=job.frames + 240)
    except subprocess.TimeoutExpired:
        trace.crashed = "MAME did not finish in time"
    done = False
    if os.path.isfile(result):
        with open(result) as f:
            for line in f.read().splitlines():
                t = line.split()
                if not t:
                    continue
                if t[0] == "S":
                    trace.snaps.append(Snap(int(t[1]), bytes.fromhex(t[2])))
                elif t[0] == "K":
                    n, w, h = int(t[1]), int(t[2]), int(t[3])
                    with open(os.path.join(tmp, "px%d.bin" % n), "rb") as pf:
                        px = pf.read()
                    for s in trace.snaps:
                        if s.frame == n:
                            s.digest = frame_digest(w, h, px)
                    trace.shots[n] = (w, h, px)
                elif t[0] == "R":
                    trace.resets = int(t[1])
                elif t[0] == "D":
                    done = True
    if done:
        trace.frames_run = job.frames
    elif trace.crashed is None:
        trace.crashed = "MAME exited before the run finished"
    return trace


EMUS = {"geolith": run_geolith, "mame": run_mame}
