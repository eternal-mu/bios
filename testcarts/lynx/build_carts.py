# SPDX-License-Identifier: MPL-2.0
"""Build every Lynx test cart into one directory (called by build.sh).

Plaintext loaders come from probes/*.s (ca65 + ld65, no ROM involved); the signer wraps them in encrypted frames. Output: <name>.bin raw
128 KiB carts, the cc65 homebrew cart as cc65.lnx when cl65 is available, and carts.json (name -> what it is for).
Usage: build_carts.py <outdir> <tool prefix for ca65/ld65> [--cl65 <path>] [--cc65-sample <file.c>]
"""
from __future__ import annotations

import argparse
import json
import os
import random
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lynxcart as L  # noqa: E402

PROBES = {
    "probeA": ("spin: JMP $0200 (hand-off state, boot duration)", 1),
    "probeB": ("pointer: read 32 bytes with RCART0 into $1000", 1),
    "probeC": ("hardware copy: $FC00-$FDFF to $1200/$1300", 1),
    "probeD": ("IRQ: timer 1 interrupt enabled, CLI, spin", 1),
    "probeG": ("zero page and stack copy: $0000-$00FF to $1200, $0100-$01FF to $1300", 1),
    "probeF": ("RAM scan: count the non-zero bytes of every 8th page into $1200+page", 1),
}


ENTRY = "probeH"                  # ROM entry points: its own cart (entry_cart), not one of the one-frame probes above
ENTRY_PAGE = 2                    # the cart page ($FE00 seek input) where probe H's second frame starts
ENTRY_NOTE = "entry points: $FE00 seeks twice, $FE4A loads a 2-block frame from page 2 and hands off again"


def assemble(prefix: str, name: str, tmp: str) -> bytes:
    obj, out = os.path.join(tmp, name + ".o"), os.path.join(tmp, name + ".bin")
    subprocess.run([prefix + "ca65", "-I", os.path.join(HERE, "probes"), "-o", obj, os.path.join(HERE, "probes", name + ".s")], check=True)
    subprocess.run([prefix + "ld65", "-C", os.path.join(HERE, "probes", "probe.cfg"), "-o", out, obj], check=True)
    with open(out, "rb") as f:
        return f.read()


def counter(n: int) -> bytes:
    return bytes(i & 0xFF for i in range(n))


def marker(k: int, blocks: int, last_zero: bool = False) -> bytes:
    body = bytearray([0xB0 + k] * (blocks * L.PLAIN))
    if last_zero:
        body[-1] = 0
    return bytes(body)


def entry_frame() -> bytes:
    """Probe H's second frame: 2 blocks of deterministic bytes, the last one zero (the ROM then jumps to $0200)."""
    return L.terminate(random.Random("lynx-probeH-frame").randbytes(2 * L.PLAIN))


def entry_cart(loader: bytes, n: int, d: int) -> bytes:
    """Probe H's cart: the loader as frame 1 at the start, the second frame at the start of page ENTRY_PAGE, deterministic noise elsewhere
    (the bytes a seek lands on are then distinguishable from each other)."""
    image = bytearray(random.Random("lynx-probeH-noise").randbytes(L.CART_SIZE))
    first = L.encrypt_frame(L.terminate(L.pad(loader, 5)), n, d)
    second = L.encrypt_frame(entry_frame(), n, d)
    image[:len(first)] = first
    at = ENTRY_PAGE * 512
    image[at:at + len(second)] = second
    return bytes(image)


def carts(code: dict, n: int, d: int) -> dict:
    """name -> (image, note)."""
    out = {}
    for name, (note, blocks) in PROBES.items():
        out[name] = (L.build_cart([L.terminate(L.pad(code[name], blocks))], n, d, counter(256)), note)
    out[ENTRY] = (entry_cart(code[ENTRY], n, d), ENTRY_NOTE)
    probe_ptr = code["probeB"]
    # Frame probes (H1 to H3): frame 1 is the pointer probe, later frames are markers that show where they land.
    # The ROM stops loading at the first frame whose last byte is zero (lynxcart.py), so the last frame ends in one; the "-zero" probes
    # end frame 1 in one and put frames after it, to show they are never read.
    for frames, blocks, zero in ((1, 1, False), (1, 3, False), (2, 1, False), (2, 3, False), (2, 5, False), (3, 1, False), (2, 1, True), (2, 3, True)):
        plain = [L.pad(probe_ptr, blocks, 0x55)]
        plain += [marker(k, blocks, k == frames - 1 and not zero) for k in range(1, frames)]
        if zero or frames == 1:
            plain[0] = L.terminate(plain[0])
        name = "frames-%df-b%d%s" % (frames, blocks, "-zero" if zero else "")
        out[name] = (L.build_cart(plain, n, d, counter(256), strict=not zero), "frame probe: %d frame(s) of %d block(s)%s" % (
            frames, blocks, ", frame 1 ends in a zero byte, so the rest is never read" if zero else ", the last ends in a zero byte"))
    # Which byte ends a frame: zeros at the end of blocks 1 and 2 of a 3-block frame, a nonzero last byte, then a 1-block frame ending in zero.
    mid = bytearray(L.pad(probe_ptr, 3, 0x55))
    mid[L.PLAIN - 1] = mid[2 * L.PLAIN - 1] = 0
    out["frames-zero-mid"] = (L.build_cart([bytes(mid), marker(1, 1, True)], n, d, counter(256), strict=False),
                              "frame probe: a 3-block frame with zero at the end of blocks 1 and 2 only, then a 1-block frame ending in zero")
    out["unterminated"] = (L.build_cart([L.pad(code["probeA"], 1)], n, d, counter(256), strict=False), "one frame whose last byte is not zero: the ROM keeps reading")
    out["nocart-ff"] = (b"\xFF" * L.CART_SIZE, "no cart: all $FF")
    out["nocart-00"] = (b"\x00" * L.CART_SIZE, "no cart: all $00")
    good = L.encrypt_frame(L.terminate(L.pad(code["probeA"], 1)), n, d)
    for count in (0xFA, 0xF0, 0x00):  # 6, 16 and 256 blocks: over the 5 a frame may have
        out["badcount-%02x" % count] = (bytes([count]) + good[1:] + b"\xFF" * (L.CART_SIZE - len(good)), "bad count byte %02x" % count)
    out["blockbig"] = (bytes([0xFF]) + b"\xFF" * L.ENC + b"\xFF" * (L.CART_SIZE - L.ENC - 1), "one block whose value is at or above N")
    return out


def build_cc65(outdir: str, cl65: str, sample: str) -> bool:
    cc65 = os.path.dirname(os.path.dirname(os.path.abspath(cl65)))
    env = dict(os.environ, CC65_HOME=os.path.join(cc65, "share", "cc65"))
    path = os.path.join(outdir, "cc65.lnx")
    r = subprocess.run([cl65, "-t", "lynx", "-Wl", "-D,__LOWCODE_SIZE__=0", "-o", path, sample], env=env, capture_output=True, text=True)
    if r.returncode == 0:
        pad_to_header_size(path)
    return r.returncode == 0


def pad_to_header_size(path: str) -> None:
    """A .lnx header declares bank 0's size (bytes 4-5, in 256-byte units); a real cart image is that long. cc65 writes only the code, and a
    core reads the missing bytes as unmapped, so the cart is padded with $FF to the declared size."""
    with open(path, "rb") as f:
        data = f.read()
    if data[:4] != b"LYNX":
        return
    want = 64 + int.from_bytes(data[4:6], "little") * 256
    if len(data) < want:
        with open(path, "wb") as f:
            f.write(data.ljust(want, b"\xff"))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("outdir")
    ap.add_argument("prefix", help="ca65/ld65 prefix from build/toolchains.sh 6502 (may be empty)")
    ap.add_argument("--cl65")
    ap.add_argument("--cc65-sample")
    a = ap.parse_args(argv)
    n, d = L.load_keys()
    os.makedirs(a.outdir, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="lynxcarts-") as tmp:
        code = {name: assemble(a.prefix, name, tmp) for name in [*PROBES, ENTRY]}
    notes = {}
    for name, (image, note) in carts(code, n, d).items():
        with open(os.path.join(a.outdir, name + ".bin"), "wb") as f:
            f.write(image)
        notes[name] = note
    if a.cl65 and a.cc65_sample and build_cc65(a.outdir, a.cl65, a.cc65_sample):
        notes["cc65"] = "cc65 homebrew: signed minimal bootloader then plain code that reads RCART0"
    with open(os.path.join(a.outdir, "carts.json"), "w") as f:
        json.dump(notes, f, indent=1, sort_keys=True)
    print("%d carts in %s" % (len(notes), a.outdir))
    return 0


if __name__ == "__main__":
    sys.exit(main())
