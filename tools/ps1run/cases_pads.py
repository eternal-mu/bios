# SPDX-License-Identifier: MPL-2.0
"""The joypad functions (psx-spx, "BIOS Joypad Functions"; the button halfword is "Standard Digital/Analog Controllers")."""
from __future__ import annotations

from . import framework as fw
from .cases_system import B

CASES, case = fw.collector()

# libretro's button numbers, in the order of the controller's bits (0 = select ... 15 = square); -1: a digital pad has no such switch
BITS = (2, -1, -1, 3, 4, 7, 5, 6, 12, 13, 10, 11, 9, 8, 0, 1)
TYPES = (0x20000000, 0x20000001)
PRIORITY_2 = 2


def chain_length(c, priority: int) -> int:
    """Elements on an exception chain: the heads are eight bytes apart, from the address at 100h; an element's first word is the next one."""
    at, n = c.m.u32(c.m.u32(0x80000100) + 8 * priority), 0
    while at and n < 32:
        at, n = c.m.u32(at), n + 1
    return n


def irq_state(c):
    """(SR bit 0, SR bit 10)."""
    sr = c.m.status_register()
    return bool(sr & 1), bool(sr & 0x400)


def held(c, mask: int) -> int:
    """The libretro button mask that holds down the controller bits set in `mask`."""
    return sum(1 << BITS[bit] for bit in range(16) if mask >> bit & 1 and BITS[bit] >= 0)


def pick(c) -> int:
    """Some buttons to hold, never two opposite directions."""
    mask = c.rng.getrandbits(16) & ~0x0006
    for a, b in ((4, 6), (5, 7)):
        if mask >> a & mask >> b & 1:
            mask &= ~(1 << b)
    return mask


def state(mask: int) -> bytes:
    return (~mask & 0xffff).to_bytes(2, "little")


def pads(c):
    one, two = c.m.alloc(0x22), c.m.alloc(0x22)
    c.m.write(one, b"\xaa" * 0x22)
    c.m.write(two, b"\xaa" * 0x22)
    B(c, 0x12, one, 0x22, two, 0x22)
    return one, two


def started(c):
    one, two = pads(c)
    B(c, 0x13)
    c.m.interrupts_on()
    return one, two


@case("pads", "InitPAD2 zero-fills the buffers", (0xb0, 0x12))
def init(c):
    for at in pads(c):
        c.expect(c.m.read(at, 0x22) == bytes(0x22))


@case("pads", "StartPAD2 reads both pads every vertical blank", (0xb0, 0x13))
def start(c):
    buffers = started(c)
    for _ in range(3):
        masks = pick(c), pick(c)
        c.m.buttons = [held(c, m) for m in masks]
        c.m.run(4)
        for at, mask in zip(buffers, masks):
            # Read by the program, which runs between interrupt handlers: a frame can end while a pad is still being transferred.
            got = c.m.read32(at).to_bytes(4, "little")
            c.expect(got == b"\0\x41" + state(mask), got)


@case("pads", "StopPAD2 leaves the buffers alone", (0xb0, 0x14))
def stop(c):
    one, two = started(c)
    c.m.run(4)
    B(c, 0x14)
    c.m.write(one, b"\x55" * 4)
    c.m.buttons = [held(c, pick(c)), 0]
    c.m.run(6)
    c.expect(c.m.read(one, 4) == b"\x55" * 4)


@case("pads", "PAD_init2 returns 2 for its two types and 0 otherwise", (0xb0, 0x15))
def init2(c):
    for kind in (0, 1, 0x20000002, c.rng.getrandbits(32) | 0x80000000):
        got = B(c, 0x15, kind, c.m.alloc(4), 0, 0)
        c.expect(got == 0, got)
    for kind in TYPES:
        c.m.restore()
        got = B(c, 0x15, kind, c.m.alloc(4), 0, 0)
        c.expect(got == 2, got)


def swapped(mask: int) -> int:
    """PAD_dr's halfword for one pad: the first button byte in the upper half."""
    value = ~mask & 0xffff
    return (value & 0xff) << 8 | value >> 8


@case("pads", "PAD_init2 keeps button_dest up to date", (0xb0, 0x15))
def destination(c):
    dest = c.m.alloc(4)
    B(c, 0x15, TYPES[0], dest, 0, 0)
    c.m.interrupts_on()
    for _ in range(3):
        masks = pick(c), pick(c)
        c.m.buttons = [held(c, m) for m in masks]
        c.m.run(5)
        got = c.m.u32(dest)
        c.expect(got == swapped(masks[0]) | swapped(masks[1]) << 16, got)


@case("pads", "PAD_dr returns both pads' buttons", (0xb0, 0x16))
def read(c):
    dest = c.m.alloc(4)
    B(c, 0x15, TYPES[1], dest, 0, 0)
    c.m.interrupts_on()
    for _ in range(3):
        masks = pick(c), pick(c)
        c.m.buttons = [held(c, m) for m in masks]
        c.m.run(5)
        got = B(c, 0x16)
        c.expect(got == swapped(masks[0]) | swapped(masks[1]) << 16, got)


@case("pads", "ChangeClearPAD comes back", (0xb0, 0x5b))
def change_clear(c):
    for flag in (0, 1, 0):
        B(c, 0x5b, flag)
        c.expect(True)
