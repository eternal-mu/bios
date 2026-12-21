#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
"""Pure builders for the 7800 test carts that are data, not code: the a78 header, the empty carts, a raw 2600
image wrapped for the a78 slot, and the footer variants of `handoff` that a fuzz run patches in. Standard library only; the assembled carts come from build.sh.

  a7800cart.py build [outdir]     writes empty-ff.a78 and empty-00.a78 (the assembled carts are build.sh's)

A footer case changes `$FFF8`, `$FFF9`, the three vectors and the signature bytes of a copy of `handoff`; nothing is committed per case.
"""
from __future__ import annotations

import os
import random
import sys
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

HEADER_SIZE = 128
MAGIC = b"ATARI7800"
END_MAGIC = b"ACTUAL CART DATA STARTS HERE"
TITLE = b"RELIABIOS PROBE"
CART_BASE = 0xC000               # the 16 KiB test carts fill $C000-$FFFF
SIG_LO, SIG_HI = 0xFF80, 0xFFF7  # the signature range: filler in the test carts
FOOTER_REGION, FOOTER_RANGE = 0xFFF8, 0xFFF9
VEC_NMI, VEC_RESET, VEC_IRQ = 0xFFFA, 0xFFFC, 0xFFFE
SIGNED_TOP = 0xFF7F              # the top of the range `$FFF9` names, whatever its high nibble


class CartError(ValueError):
    pass


def make_header(rom_size: int, pal: bool = False, title: bytes = TITLE, cart_type: int = 0) -> bytes:
    """The version-3 a78 header of 128 bytes: the same bytes `header.inc` assembles."""
    h = bytearray(HEADER_SIZE)
    h[0] = 3
    h[1:1 + len(MAGIC)] = MAGIC
    h[17:17 + len(title)] = title[:32]
    h[49:53] = rom_size.to_bytes(4, "big")
    h[53:55] = cart_type.to_bytes(2, "big")
    h[55] = 1                    # controller 1: 7800 joystick
    h[56] = 1                    # controller 2
    h[57] = 1 if pal else 0      # TV type bit 0: PAL
    h[100:100 + len(END_MAGIC)] = END_MAGIC
    return bytes(h)


@dataclass
class Header:
    rom_size: int
    cart_type: int
    pal: bool
    title: bytes


def parse_header(blob: bytes) -> Optional[Header]:
    """The header of an a78 file, or None for a headerless image (a raw .bin)."""
    if len(blob) < HEADER_SIZE or blob[1:10] != MAGIC:
        return None
    return Header(int.from_bytes(blob[49:53], "big"), int.from_bytes(blob[53:55], "big"), bool(blob[57] & 1), bytes(blob[17:49]).rstrip(b"\0"))


def is_pal(blob: bytes) -> bool:
    h = parse_header(blob)
    return bool(h and h.pal)


def wrap_raw(raw: bytes, pal: bool = False) -> bytes:
    """A raw .bin (a 2600 image, or a headerless 7800 one) behind a header of cart type 0, so the a78 slot takes it."""
    if parse_header(raw) is not None:
        return raw
    if not raw:
        raise CartError("an empty file is not a cart")
    return make_header(len(raw), pal) + raw


def as_pal(cart: bytes) -> bytes:
    """The same cart with the header's TV type set to PAL, so a PAL BIOS can take any cart (the ROM is untouched). A headerless blob is wrapped first."""
    cart = wrap_raw(cart, pal=True)
    if parse_header(cart).pal:
        return cart
    return cart[:57] + bytes([cart[57] | 1]) + cart[58:]


def as_ntsc(cart: bytes) -> bytes:
    """The same cart with the header's TV type set to NTSC (the PAL one's mirror): a run on the NTSC image takes every cart under one region, so a PAL-header cart is not compared
    on an image that is not its own. A headerless blob is wrapped first."""
    cart = wrap_raw(cart, pal=False)
    if not parse_header(cart).pal:
        return cart
    return cart[:57] + bytes([cart[57] & ~1]) + cart[58:]


def footer_predicate(cart: bytes) -> bool:
    """The default footer predicate over a whole cart file (header or not): the cart's last 8 bytes carry `$FFF8`, `$FFF9` and the reset vector."""
    rom = rom_of(cart)
    if len(rom) < 8:
        return False
    return predicate(rom[-8], rom[-7], rom[-4] | rom[-3] << 8)


def empty_cart(fill: int, size: int = 4096) -> bytes:
    """A cart with no program: `size` bytes of one value. The footer rules cannot hold for either fill."""
    return make_header(size) + bytes([fill]) * size


def rom_of(cart: bytes) -> bytes:
    return cart[HEADER_SIZE:] if parse_header(cart) else cart


def offset_of(addr: int, size: int = 0x4000) -> int:
    """File offset of a 7800 address in a cart ROM that ends at $FFFF."""
    base = 0x10000 - size
    if not base <= addr <= 0xFFFF:
        raise CartError("address $%04X is outside the %d-byte cart" % (addr, size))
    return HEADER_SIZE + addr - base


def read16(cart: bytes, addr: int) -> int:
    o = offset_of(addr, len(cart) - HEADER_SIZE)
    return cart[o] | (cart[o + 1] << 8)


# ---- the default footer predicate: whether the footer makes the BIOS start the cart in 7800 mode

def predicate(region: int, rng: int, reset: int) -> bool:
    a = (region >> 4) == 0xF and bool(region & 1)
    b = (rng >> 4) >= 4 and (rng & 0xF) in (3, 7)
    c = (reset >> 8) >= (((rng >> 4) << 4) & 0xFF)
    return a and b and c


@dataclass
class FooterCase:
    index: int
    kind: str
    region: int
    rng: int
    nmi: int
    reset: int
    irq: int
    sig: Tuple[int, bytes] = (SIG_LO, b"")     # (address, bytes) patched into the signature range; empty: left as filler

    @property
    def default_7800(self) -> bool:
        """The default predicate holds (the open BIOS goes 7800 with an unsigned cart)."""
        return predicate(self.region, self.rng, self.reset)

    @property
    def label(self) -> str:
        return "footer-%04d" % self.index


KINDS = ("valid", "a-fail", "b-low-nibble", "b-high-nibble", "c-fail", "vectors-out", "random", "valid-signature-noise")


def footer_case(seed: int, index: int) -> FooterCase:
    """Case `index` of the seed: the same seed and index give the same footer on every run and host. The kinds cycle, so every term of the predicate is hit."""
    rnd = random.Random(seed * 1_000_003 + index)
    kind = KINDS[index % len(KINDS)]
    hi = rnd.choice([0xF, 0xF, 0xE, 0xD, 0x8, 0x4])
    region = 0xF0 | rnd.choice([1, 3, 5, 7, 9, 0xB, 0xD, 0xF])
    rng = (hi << 4) | rnd.choice([3, 7])
    reset = rnd.randrange(max((rng >> 4) << 12, 0xC000), SIGNED_TOP + 1)   # the high byte reaches the range's start: predicate term C
    nmi = rnd.randrange(0xF000, SIGNED_TOP + 1)
    irq = rnd.randrange(0xF000, SIGNED_TOP + 1)
    sig = (SIG_LO, b"")
    if kind == "a-fail":
        region = rnd.choice([0x00, 0x7F, 0xE1, 0xF0, 0xF2, 0xFE, rnd.randrange(256) & 0xFE])
    elif kind == "b-low-nibble":
        rng = (rng & 0xF0) | rnd.choice([0, 1, 2, 4, 5, 6, 8, 9, 0xA, 0xB, 0xC, 0xD, 0xE, 0xF])
    elif kind == "b-high-nibble":
        rng = (rnd.randrange(0, 4) << 4) | rnd.choice([3, 7])
    elif kind == "c-fail":
        reset = rnd.randrange(0x0000, max((rng >> 4) << 12, 1))
    elif kind == "vectors-out":
        nmi, irq = rnd.randrange(0, 0xC000), rnd.randrange(0, 0xC000)
    elif kind == "random":
        region, rng = rnd.randrange(256), rnd.randrange(256)
        nmi, reset, irq = rnd.randrange(0x10000), rnd.randrange(0x10000), rnd.randrange(0x10000)
    elif kind == "valid-signature-noise":
        n = rnd.randrange(1, SIG_HI - SIG_LO + 2)
        start = rnd.randrange(SIG_LO, SIG_HI + 2 - n)
        sig = (start, bytes(rnd.randrange(256) for _ in range(n)))
    return FooterCase(index, kind, region, rng, nmi, reset, irq, sig)


def footer_cases(seed: int, count: int) -> List[FooterCase]:
    return [footer_case(seed, i) for i in range(count)]


def code_end(rom: bytes, size: int = 0x4000) -> int:
    """The address after the last non-filler byte below the signature range: where a landing pad may start without touching the cart's code."""
    base = 0x10000 - size
    top = SIG_LO - base
    while top > 0 and rom[top - 1] == 0xFF:
        top -= 1
    return base + top


def apply_case(base: bytes, case: FooterCase) -> bytes:
    """`base` (the built handoff cart) with the case's footer. A reset vector that points at free ROM gets a `JMP <original entry>` there, so the
    cart still arrives at its first instruction and records where it came from; a vector into the code or outside the ROM is left as it is."""
    size = len(base) - HEADER_SIZE
    out = bytearray(base)
    entry = read16(base, VEC_RESET)
    free_from = code_end(base[HEADER_SIZE:], size)
    v = case.reset
    if v != entry and CART_BASE <= v <= SIG_LO - 3 and (v < 0xF000 or v >= free_from):
        o = offset_of(v, size)
        out[o:o + 3] = bytes((0x4C, entry & 0xFF, entry >> 8))
    def put(addr, value):
        o = offset_of(addr, size)
        out[o:o + 2] = (value & 0xFFFF).to_bytes(2, "little")
    out[offset_of(FOOTER_REGION, size)] = case.region
    out[offset_of(FOOTER_RANGE, size)] = case.rng
    put(VEC_NMI, case.nmi)
    put(VEC_RESET, case.reset)
    put(VEC_IRQ, case.irq)
    addr, data = case.sig
    if data:
        o = offset_of(addr, size)
        out[o:o + len(data)] = data
    return bytes(out)


CARRY_BASE = 0xDFFA              # the six bytes the PAL footer loader's vector compare reads next to the vectors
CARRY_INDEXES = (5, 4, 0)        # the pairs a variant makes differ: the last, the second and the first (a vector of $00 has no "below")


def carry_variants(base: bytes) -> List[Tuple[str, bytes]]:
    """Seven copies of a 16 KiB cart with `$DFFA-$DFFF` patched against its own vectors `$FFFA-$FFFF`, for the PAL carry compare (last byte first, to the first
    pair that differs; all equal: carry set): `equal`, then for the last, second and first byte `above` (the patched byte is above the vector byte: carry clear) and
    `below` (carry set). The bytes after the differing one match the vector, the bytes before it differ the other way where they can, so a compare in the wrong order
    gives the other carry."""
    size = len(base) - HEADER_SIZE
    if size != 0x4000:
        raise CartError("the carry variants need a 16 KiB cart")
    vec = base[offset_of(0xFFFA, size):offset_of(0xFFFA, size) + 6]
    o = offset_of(CARRY_BASE, size)
    out = [("equal", base[:o] + vec + base[o + 6:])]
    for i in CARRY_INDEXES:
        for name, step in (("above", 1), ("below", -1)):
            if not 0 <= vec[i] + step <= 0xFF:
                raise CartError("vector byte %d has no %s value" % (i, name))
            patch = bytearray(vec)
            patch[i] = vec[i] + step
            for j in range(i):
                if 0 <= vec[j] - step <= 0xFF:
                    patch[j] = vec[j] - step
            cart = bytearray(base)
            cart[o:o + 6] = patch
            out.append(("%s-%d" % (name, i), bytes(cart)))
    return out


def build(outdir: str) -> List[str]:
    os.makedirs(outdir, exist_ok=True)
    made = []
    for name, fill in (("empty-ff", 0xFF), ("empty-00", 0x00)):
        path = os.path.join(outdir, name + ".a78")
        with open(path, "wb") as f:
            f.write(empty_cart(fill))
        made.append(path)
    return made


def main(argv: Optional[List[str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] != "build":
        print(__doc__, file=sys.stderr)
        return 2
    here = os.path.dirname(os.path.abspath(__file__))
    for p in build(argv[1] if len(argv) > 1 else os.path.join(here, "prebuilt")):
        print(p)
    return 0


if __name__ == "__main__":
    sys.exit(main())
