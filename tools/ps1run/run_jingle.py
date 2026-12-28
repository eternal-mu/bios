# SPDX-License-Identifier: MPL-2.0
"""The boot jingle on the PlayStation cores. Each boots the test disc twice, with the image and with the same image muted (one word of the player patched, so
nothing else moves), records the sound to memory (nothing is ever played) and checks:
  - the recording: the right notes at the right times, on the picture, nothing clipped, silence by the hand-off (tools/emuboot/jingle.py);
  - the hand-off is on the same frame as without the sound;
  - every SPU register reads the same from the disc's program;
  - no piece of the sample is left in the machine's state (sound RAM, main RAM).

    python3 -I tools/ps1run/run_jingle.py [--bios ps1/prebuilt/ps1.bin] [--core beetle|rearmed] [--region na|eu|jp] [--wav DIR]
"""
from __future__ import annotations

import argparse
import array
import ctypes as C
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [os.path.dirname(HERE), ROOT, os.path.join(ROOT, "testcarts", "ps1"), os.path.join(ROOT, "branding", "jingles", "src")]
import encode   # noqa: E402
import export   # noqa: E402
import synth    # noqa: E402
from emuboot import jingle  # noqa: E402
from ps1run import host    # noqa: E402

ON_WORD = struct.pack("<I", 0x4A4E474C)         # ps1/src/boot/jingle.c
SPU_REGISTERS = [0x1F801C00 + at for at in range(0, 0x200, 2)]
AFTER = 60                                      # frames recorded past the hand-off


def muted(image: bytes) -> bytes:
    if image.count(ON_WORD) != 1:
        raise SystemExit("the image does not hold the player's switch word exactly once")
    return image.replace(ON_WORD, bytes(4))


def sample_pieces():
    """Some 64-byte pieces of the sample the image carries: any of them in the state after the hand-off is the sample left behind."""
    data = encode.spu_adpcm(synth.modern(export.SAMPLE_RATE, export.SAMPLE_SECONDS))
    return [data[at:at + 64] for at in range(0x200, len(data) - 0x1000, 0x800)]


def state(m) -> bytes:
    size = m.lib.retro_serialize_size()
    out = C.create_string_buffer(size)
    if not m.lib.retro_serialize(out, size):
        raise SystemExit("the core gave no save state")
    return out.raw


def boot(core: str, region: str, image: bytes, pieces):
    with host.temp_dir() as tmp:
        m = host.open_machine(core, region, tmp, image, host.probe_exe())
        pcm, lit = array.array("h"), None
        try:
            m.audio_sink = pcm.frombytes
            fps, rate = m.av_info()
            while m.handoff_frame is None:
                if m.frame >= host.BOOT_LIMIT:
                    raise SystemExit("%s: no hand-off" % core)
                m.run()
                if lit is None:
                    width, height, pixels = m.picture()
                    if pixels and len({v & 0xFFFFFF for v in set(memoryview(pixels).cast("I"))}) > 1:     # more than the bare ground: the mark
                        lit = m.frame
                if m.u32(host.layout.RESULT) == host.layout.MAGIC:
                    m.handoff_frame = m.frame
            left = state(m)
            registers = []
            for i in range(0, len(SPU_REGISTERS), 32):
                registers += m.ops([(host.layout.OP_READ16, at, 0) for at in SPU_REGISTERS[i:i + 32]])
            while m.frame < m.handoff_frame + AFTER:
                m.run()
            return {"pcm": pcm, "rate": int(rate), "fps": fps, "lit": lit, "handoff": m.handoff_frame, "registers": registers,
                    "left": [left.count(p) for p in pieces]}
        finally:
            m.close()


def check(core: str, region: str, image: bytes, pieces, wav=None):
    """[(name, ok, detail)]"""
    real, quiet = boot(core, region, image, pieces), boot(core, region, muted(image), pieces)
    if wav:
        os.makedirs(wav, exist_ok=True)
        jingle.save(os.path.join(wav, "ps1-%s-%s.wav" % (core, region)), real["pcm"], real["rate"])
    out = [(c.id, c.ok, c.detail) for c in jingle.judge("ps1", real["pcm"], real["rate"], real["fps"], real["lit"])]
    out.append(("same hand-off frame", real["handoff"] == quiet["handoff"], "%d with the sound, %d without" % (real["handoff"], quiet["handoff"])))
    differ = ["%03X %04X/%04X" % (at & 0xFFF, a, b) for at, a, b in zip(SPU_REGISTERS, real["registers"], quiet["registers"]) if a != b]
    out.append(("same SPU registers", not differ, "%d read; differ: %s" % (len(SPU_REGISTERS), " ".join(differ[:8]) or "none")))
    out.append(("no sample left", real["left"] == quiet["left"], "%d pieces; with %s without %s" % (len(pieces), sum(real["left"]), sum(quiet["left"]))))
    return out


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--bios", default=os.path.join(ROOT, "ps1", "prebuilt", "ps1.bin"))
    p.add_argument("--core", choices=("beetle", "rearmed"), action="append")
    p.add_argument("--region", choices=("na", "eu", "jp"), action="append")
    p.add_argument("--wav")
    a = p.parse_args(argv)
    with open(a.bios, "rb") as f:
        image = f.read()
    pieces, failed = sample_pieces(), False
    for core in a.core or ("beetle", "rearmed"):
        for region in a.region or ("na", "eu"):
            for name, ok, detail in check(core, region, image, pieces, a.wav):
                failed = failed or not ok
                print("%-8s %-3s %-22s %s  %s" % (core, region, name, "PASS" if ok else "FAIL", detail))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
