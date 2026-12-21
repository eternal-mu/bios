# SPDX-License-Identifier: MPL-2.0
"""Parse the a5200 core's savestate (`retro_serialize`, 262,722 bytes at the pin; the core exposes no RAM pointer) into named fields.

The format is a fixed sequence by module (`emu/statesav.c`): header `ATARI5200`, version, verbose, then MAIN, CART, SIO, ANTIC, CPU (with the
64 KiB memory image and the 64 KiB attribute map), GTIA, PIA and POKEY. UBYTE is one byte, UWORD two (LSB first), INT four (magnitude in
three bytes, sign in the fourth). The SIO block holds file names of variable length, so the memory image's offset is found by walking the
modules, never hard-coded. A unit test builds a state of known content and parses it back.
"""
from __future__ import annotations

import struct
from typing import Dict, Optional

MAGIC = b"ATARI5200"
CART_SUPER = (71, 72, 73, 74)   # the bank-switched types that add one INT

ANTIC_BYTES = ["DMACTL", "CHACTL", "HSCROL", "VSCROL", "PMBASE", "CHBASE", "NMIEN", "NMIST", "IR", "anticmode", "dctr", "lastline", "need_dl", "vscrol_off"]
GTIA_BYTES = (["HPOSP%d" % i for i in range(4)] + ["HPOSM%d" % i for i in range(4)] + ["PF%dPM" % i for i in range(4)] + ["M%dPL" % i for i in range(4)]
              + ["P%dPL" % i for i in range(4)] + ["SIZEP%d" % i for i in range(4)] + ["SIZEM"] + ["GRAFP%d" % i for i in range(4)] + ["GRAFM"]
              + ["COLPM%d" % i for i in range(4)] + ["COLPF%d" % i for i in range(4)] + ["COLBK", "PRIOR", "VDELAY", "GRACTL", "consol_mask"])
PIA_BYTES = ["PACTL", "PBCTL", "PORTA", "PORTB"]


class StateError(ValueError):
    pass


class State:
    """`fields` holds every scalar by `<module>.<name>`; `mem` is the 64 KiB memory image."""

    def __init__(self, fields: Dict[str, int], mem: bytes, attrib: bytes, mem_offset: int, offsets: Optional[Dict[str, int]] = None) -> None:
        self.fields, self.mem, self.attrib, self.mem_offset = fields, mem, attrib, mem_offset
        self.offsets = offsets or {}      # where each one-byte field sits in the blob, so a test can patch a register before a run

    def __getitem__(self, name: str) -> int:
        return self.fields[name]


class _Reader:
    def __init__(self, blob: bytes) -> None:
        self.b, self.p = blob, 0

    def u8(self) -> int:
        self.p += 1
        if self.p > len(self.b):
            raise StateError("state ends early")
        return self.b[self.p - 1]

    def u16(self) -> int:
        lo = self.u8()
        return lo | (self.u8() << 8)

    def i32(self) -> int:
        v = self.u8() | (self.u8() << 8) | (self.u8() << 16)
        sign = self.u8()
        return -v if sign & 0x80 else v

    def take(self, n: int) -> bytes:
        self.p += n
        if self.p > len(self.b):
            raise StateError("state ends early")
        return self.b[self.p - n:self.p]


def parse_state(blob: bytes) -> State:
    r = _Reader(blob)
    if r.take(9) != MAGIC:
        raise StateError("not an a5200 savestate")
    f: Dict[str, int] = {"version": r.u8(), "verbose": r.u8()}
    offs: Dict[str, int] = {}

    def byte(name: str) -> None:
        f[name] = r.u8()
        offs[name] = r.p - 1
    r.take(2)
    for n in ("os", "pil", "tv", "system"):
        r.i32()
    f["cart.type"] = ctype = r.i32()
    if ctype in CART_SUPER:
        f["cart.bank"] = r.i32()
    for i in range(8):
        r.i32()
        r.take(r.u16())
    for n in ANTIC_BYTES:
        byte("antic." + n)
    f["antic.dlist"], f["antic.screenaddr"] = r.u16(), r.u16()
    for n in ("xpos", "xpos_limit", "ypos"):
        f["antic." + n] = r.i32()
    for n in ("A", "P", "S", "X", "Y", "IRQ"):
        f["cpu." + n] = r.u8()
    off = r.p
    mem = r.take(65536)
    attrib = r.take(65536)
    f["cpu.PC"] = r.u16()
    for n in GTIA_BYTES:
        byte("gtia." + n)
    f["gtia.speaker"], _ = r.i32(), r.i32()
    for n in PIA_BYTES:
        f["pia." + n] = r.u8()
    for n in ("xe_bank", "selftest", "ram256", "cartA0BF"):
        f["pia." + n] = r.i32()
    f["pia.PORTA_mask"], f["pia.PORTB_mask"] = r.u8(), r.u8()
    for n in ("KBCODE", "IRQST", "IRQEN", "SKCTL"):
        byte("pokey." + n)
    for n in ("shift", "keypressed", "d_serin", "d_serout", "d_xmtdone"):
        r.i32()
    for i in range(4):
        byte("pokey.AUDF%d" % (i + 1))
    for i in range(4):
        byte("pokey.AUDC%d" % (i + 1))
    byte("pokey.AUDCTL")
    return State(f, mem, attrib, off, offs)


def mem_offset(blob: bytes) -> int:
    """Where the memory image starts: lets a per-frame check read one RAM byte without parsing the rest."""
    return parse_state(blob).mem_offset


def consol_written(s: State) -> int:
    """Low nibble of the last CONSOL write, recovered from the core's mask (the core stores its complement)."""
    return (~s["gtia.consol_mask"]) & 0x0F
