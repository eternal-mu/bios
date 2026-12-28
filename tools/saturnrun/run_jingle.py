# SPDX-License-Identifier: MPL-2.0
"""The boot jingle on the Saturn cores. Each boots the test disc twice, with the image and with the same image muted (one word of the player patched,
so nothing else moves), records the sound to memory (nothing is ever played) and checks:
  - the recording: the right notes at the right times, on the picture, nothing clipped, silence by the hand-off (tools/emuboot/jingle.py);
  - the disc's program starts on the same frame as without the sound;
  - work RAM, and the registers the disc's program recorded, read the same;
  - on Beetle Saturn, the whole save state (registers, sound RAM, video RAM): only the variables EXPECTED names may differ.

    python3 -I tools/saturnrun/run_jingle.py [--bios saturn/prebuilt/saturn.bin] [--core beetle|yaba] [--wav DIR]
"""
from __future__ import annotations

import argparse
import array
import ctypes as C
import os
import struct
import sys
from typing import Dict, List

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [os.path.dirname(HERE), os.path.join(ROOT, "branding", "jingles", "src")]
from emuboot import jingle  # noqa: E402
from saturnrun import host, suites  # noqa: E402
from saturnrun.layout import L  # noqa: E402
from saturnrun.model import Check  # noqa: E402

ON_WORD = struct.pack(">I", 0x4A4E474C)         # saturn/jingle.h
AFTER = 60                                      # frames recorded past the disc's program
STACK = (0x06001C00, 0x06002000)                # the boot stack: dead by the hand-off, the program brings its own
EXPECTED = {                                    # save-state variables a sound cannot help moving, none of them a register or memory a program reads
    name: why for why, names in (
        ("the two images differ in the switch word", ("BIOS_HASH/sr_dig.b",)),
        ("the host's clock, read at each boot", ("SMPC/OREG", "SMPC/RTC.raw")),
        ("cycle timestamps and sub-cycle phase: the player takes a little time",
         ("CDB/DriveCounter", "CDB/PeriodicIdleCounter", "MAIN/event_times", "MAIN/UpdateInputLastBigTS", "SCU/BBus_SH2_WriteFinishT", "SCU/BBus_SH2_WriteFinishTS",
          "SH2-M/BSC.sdram_finish_time", "SH2-M/FRT_WDT_ClockDivider", "SH2-M/FRT_WDT_NextTS", "SH2-M/WB_until", "SH2-M/write_finish_timestamp", "SMPC/JRS.TimeCounter",
          "SMPC/RTC.ClockAccum", "SOUND/run_until_time", "VDP2/Latched_HCNT", "VDP2/Latched_VCNT", "VDP2/lastts")),
        ("what the SH-2 cache last held: the hand-off purges it", ("SH2-M/(uint32*)Cache->Data", "SH2-M/Cache->Tag")),
        ("where a released slot's playback stood; its next key on starts over", ("SCSP/Slots->CurrentAddr", "SCSP/Slots->PhaseWhacker")),
        ("work RAM: compared word by word above, the dead boot stack aside", ("MAIN/WorkRAMH",)),
    ) for name in names
}

TVSTAT = L.O_SNAP + 4 * [s.name for s in L.SNAPSHOT].index("vdp2_tvstat")    # in the disc's result block
HBLNK = 4                                       # its bit 2: whether the read fell in horizontal blank


def phase_free(data: bytes, block: int = 0) -> bytes:
    """`data`, with the result block at `block`, without where in the scanline the disc read VDP2's status: the hand-off is held to the frame."""
    at = block + TVSTAT + 3
    return data[:at] + bytes([data[at] & ~HBLNK]) + data[at + 1:]

NEAR = 64           # CPU cycles, about 2 microseconds: the two runs are at the same place, the player having moved where a V-blank poll landed
PHASE = ("SH2-M/timestamp", "SH2-M/PC", "SH2-M/Pipe_ID", "SH2-M/Pipe_IF", "SH2-M/BSC.last_mem_addr", "SH2-M/FRT.FRC", "SH2-M/FRT.lastts", "VDP2/HCounter")


def differing(a: Dict[str, bytes], b: Dict[str, bytes]) -> List[str]:
    """The save-state variables that differ and have no reason to. Where the CPU stands within a few cycles (PHASE) is one, only when it is that near."""
    stamp = [int.from_bytes(s.get("SH2-M/timestamp", b""), "little", signed=True) for s in (a, b)]
    left_out = set(EXPECTED) | (set(PHASE) if abs(stamp[0] - stamp[1]) <= NEAR else set())
    return sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k) and k not in left_out)


def muted(image: bytes) -> bytes:
    if image.count(ON_WORD) != 1:
        raise host.HostError("the image does not hold the player's switch word exactly once")
    return image.replace(ON_WORD, bytes(4))


def state(m) -> bytes:
    size = m.lib.retro_serialize_size()
    out = C.create_string_buffer(size)
    if not m.lib.retro_serialize(out, size):
        raise host.HostError("the core gave no save state")
    return out.raw


def boot(core: str, image: bytes) -> dict:
    def drive(m):
        pcm = bytearray()
        m.audio_sink = pcm.extend
        entry = None
        for frame in range(1, suites.MAX_BOOT_FRAMES + 1):
            m.run(1)
            stage = m.u32(L.RES + L.O_STAGE)
            if entry is None and L.STAGE_ENTRY <= stage <= L.STAGE_READY:
                entry = frame
            if stage == L.STAGE_READY and m.u32(L.RES) == L.MAGIC:
                break
        else:
            raise host.HostError("no hand-off")
        left = state(m)
        ram = m.read(host.LWRAM, host.BANK) + m.read(host.HWRAM, host.BANK)
        block = m.read(L.RES, L.O_SNAP + 4 * len(L.SNAPSHOT))
        while frame < entry + AFTER:
            m.run(1)
            frame += 1
        fps, rate = m.av_info()
        return {"pcm": bytes(pcm), "rate": int(rate), "fps": fps, "lit": m.blank.index(False) + 1 if False in m.blank else None,
                "entry": entry, "state": left, "ram": ram, "block": block}
    return host.session(image, suites.disc_path(), drive, core)


def variables(left: bytes) -> Dict[str, bytes]:
    """The variables of a Mednafen save state by "section/name": a 16-byte header starting MDFNSVST, then sections of a 32-byte name and a size, each
    holding variables of a length-prefixed name and a size."""
    if not left.startswith(b"MDFNSVST"):
        return {}
    out, at, end = {}, 32, struct.unpack_from("<I", left, 20)[0] & 0x7FFFFFFF
    while at + 36 <= min(end, len(left)):
        section = left[at:at + 32].rstrip(b"\x00").decode("latin-1")
        size = struct.unpack_from("<I", left, at + 32)[0]
        at, stop = at + 36, at + 36 + size
        while at < stop:
            name = left[at + 1:at + 1 + left[at]].decode("latin-1")
            at += 1 + left[at]
            n = struct.unpack_from("<I", left, at)[0]
            out["%s/%s" % (section, name)] = left[at + 4:at + 4 + n]
            at += 4 + n
        at = stop
    return out


def check(image: bytes, core: str, wav=None) -> List[Check]:
    real, quiet = boot(core, image), boot(core, muted(image))
    pcm = array.array("h", real["pcm"])
    if wav:
        os.makedirs(wav, exist_ok=True)
        jingle.save(os.path.join(wav, "saturn-%s.wav" % core), pcm, real["rate"])
    out = [Check("jingle: " + c.id, c.ok, c.detail) for c in jingle.judge("saturn", pcm, real["rate"], real["fps"], real["lit"])]
    out.append(Check("jingle: same hand-off frame", real["entry"] == quiet["entry"], "%d with the sound, %d without" % (real["entry"], quiet["entry"])))
    for run in (real, quiet):
        run["ram"] = phase_free(run["ram"], host.BANK + L.RES - host.HWRAM)
        run["block"] = phase_free(run["block"])
    words = [host.LWRAM + at if at < host.BANK else host.HWRAM + at - host.BANK for at in range(0, len(real["ram"]), 4)
             if real["ram"][at:at + 4] != quiet["ram"][at:at + 4]]
    live = ["%08X" % a for a in words if not STACK[0] <= a < STACK[1]]
    out.append(Check("jingle: same work RAM", not live, "differ: %s; %d words of the dead boot stack left aside" % (" ".join(live[:12]) or "none", len(words) - len(live))))
    out.append(Check("jingle: same registers at the disc's program", real["block"] == quiet["block"], "the disc's record of them"))
    a, b = variables(real["state"]), variables(quiet["state"])
    if a:
        differ = differing(a, b)
        out.append(Check("jingle: same save state", not differ, "%d variables; differ beyond the expected: %s" % (len(a), " ".join(differ[:20]) or "none")))
    return out


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--bios", default=os.path.join(ROOT, "saturn", "prebuilt", "saturn.bin"))
    p.add_argument("--core", choices=("beetle", "yaba"), action="append")
    p.add_argument("--wav")
    a = p.parse_args(argv)
    with open(a.bios, "rb") as f:
        image = f.read()
    failed = False
    for core in a.core or ("beetle", "yaba"):
        for c in check(image, core, wav=a.wav):
            failed = failed or not c.ok
            print("%-6s %-46s %s  %s" % (core, c.name, "PASS" if c.ok else "FAIL", c.detail))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
