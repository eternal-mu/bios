# SPDX-License-Identifier: MPL-2.0
"""Hand-off to the disc's program and the kernel state it finds. Judged only where psx-spx promises something (BIOS Memory Map, SYSTEM.CNF, the PS-EXE
header); the registers nothing is promised about are recorded, one check a register, and not judged."""
from __future__ import annotations

from . import framework as fw
from .host import layout, probe_exe

CASES, case = fw.collector()

KERNEL_MEMORY = (0xE000, 0x10000)       # "Kernel Memory; ExCBs, EvCBs, and TCBs allocated via B(00h)"


def phys(address: int) -> int:
    return address & 0x1fffffff


@case("handoff", "the disc's program is running")
def running(c):
    c.expect(c.m.handoff_frame is not None and c.m.u32(layout.RESULT) == layout.MAGIC)


@case("handoff", "sp and fp are SYSTEM.CNF's STACK")
def stack(c):
    snap = c.m.snapshot()
    c.expect(snap["sp"] == layout.STACK, snap["sp"])
    c.expect(snap["fp"] == layout.STACK, snap["fp"])


@case("handoff", "gp is the program header's")
def gp(c):
    value = c.m.snapshot()["gp"]
    c.expect(value == 0, value)


@case("handoff", "the program is loaded whole at its address")
def loaded(c):
    body = probe_exe()[2048:]
    for at in range(0, len(body), 2048):
        c.expect(c.m.read(layout.LOAD + at, len(body[at:at + 2048])) == body[at:at + 2048])


@case("state", "RAM size word at 60h is 2")
def ram_size(c):
    c.expect(c.m.u32(0x80000060) == 2, c.m.u32(0x80000060))


@case("state", "exception and call vectors hold code")
def vectors(c):
    for at in (0x80, 0xa0, 0xb0, 0xc0):
        c.expect(any(c.m.read(0x80000000 + at, 16)))


def table(c, at: int, size: int) -> None:
    """A table of tables pair: the address is the image's own (in kernel memory), the size is documented."""
    base, got = c.m.u32(0x80000000 + at), c.m.u32(0x80000000 + at + 4)
    c.expect(got == size, got)
    c.expect(KERNEL_MEMORY[0] <= phys(base) and phys(base) + size <= KERNEL_MEMORY[1])


@case("state", "exception chain table: 4 entries")
def excb(c):
    table(c, 0x100, 4 * 8)


@case("state", "process table: 1 entry")
def pcb(c):
    table(c, 0x108, 4)


@case("state", "thread table sized by SYSTEM.CNF's TCB")
def tcb(c):
    table(c, 0x110, layout.THREADS * 0xc0)


@case("state", "event table sized by SYSTEM.CNF's EVENT")
def evcb(c):
    table(c, 0x120, layout.EVENTS * 0x1c)


@case("state", "file and device tables: 16 and 10 entries")
def files(c):
    for at, size in ((0x140, 16 * 0x2c), (0x150, 10 * 0x50)):
        base, got = c.m.u32(0x80000000 + at), c.m.u32(0x80000000 + at + 4)
        c.expect(got == size, got)
        c.expect(phys(base) < 0x10000 and phys(base) >= 0x500)


@case("state", "command line at 180h is empty for a BOOT line without arguments")
def command_line(c):
    c.expect(c.m.u8(0x80000180) == 0)


# Registers as the program found them: nothing public promises them, so they are only recorded.
COMPARED = {"a0": 0xffffffff, "a1": 0xffffffff, "sr": 0xffffffff, "i_mask": 0x7ff, "dpcr": 0xffffffff, "dicr": 0x00ffffff, "gpustat": 0x00ffffff,
            "spucnt": 0xffff, "spu_main_l": 0xffff, "spu_main_r": 0xffff, "spu_cd_l": 0xffff, "spu_cd_r": 0xffff, "spu_reverb_l": 0xffff,
            "spu_reverb_r": 0xffff, "gte_ofx": 0xffffffff, "gte_ofy": 0xffffffff, "gte_h": 0xffff, "gte_zsf3": 0xffff, "gte_zsf4": 0xffff,
            "timer1_mode": 0x3ff}


def _compared(name, mask):
    def fn(c):
        value = c.m.snapshot()[name] & mask
        c.expect(True, value)
    CASES.append(fw.Case("state", "%s at hand-off" % name, fn, record_only=True))


for _name, _mask in COMPARED.items():
    _compared(_name, _mask)
