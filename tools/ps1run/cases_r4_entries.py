# SPDX-License-Identifier: MPL-2.0
"""The entries that are alike by design: those that halt, those psx-spx lists as jumps to address 0, and the C0h numbers past the
table (psx-spx, "BIOS Function Summary")."""
from __future__ import annotations

from . import framework as fw
from .framework import ours_only

CASES, case = fw.collector()

HALTS = {
    0xa0: (0x06, 0x0b, 0x32, 0x3a, 0x40, 0x4f, 0x50, 0x53, 0x9a, 0x9b, 0xa1),
    0xb0: (0x1a, 0x1b, 0x1c, 0x1d, 0x1e, 0x1f, 0x21, 0x22, 0x23, 0x2a, 0x2b, 0x38, 0x52, 0x5a),
    0xc0: (0x0b,),
}
JUMPS_TO_ZERO = {
    0xa0: tuple(range(0xb5, 0xc0)),
    0xb0: (0x11, 0x24, 0x25, 0x26, 0x27, 0x28, 0x29, 0x2c, 0x2d, 0x2e, 0x2f, 0x30, 0x31, 0x5e, 0x5f, 0x80, 0xff),
    0xc0: (0x1e, 0x1f, 0x40, 0x7f),
}


def covers(table_numbers):
    return [(table, n) for table, numbers in table_numbers.items() for n in numbers]


def _halting(table):
    def fn(c):
        for n in HALTS[table]:
            c.m.restore()
            try:
                c.m.call(table, n, 0, 0, 0, 0, limit=20)
                stopped = False
            except fw.Stuck:
                stopped = True
            c.expect(stopped, (n, stopped))
    return fn


for _table in HALTS:
    case("calls", "%X0: the entries that halt do not return" % (_table >> 4), *[(_table, n) for n in HALTS[_table]])(_halting(_table))


@case("calls", "the entries listed as jumps to address 0 return 0 and leave the kernel working", *covers(JUMPS_TO_ZERO))
@ours_only
def jumps(c):
    before = c.m.read(0x80000000, 0x500)
    for table, numbers in JUMPS_TO_ZERO.items():
        for n in numbers:
            got = c.m.call(table, n, 1, 2, 3, 4)
            c.expect(got == 0, (table, n, got))
    c.expect(c.m.read(0x80000000, 0x500) == before)


@case("calls", "A0:52 GetSysSp returns", (0xa0, 0x52))
@ours_only
def get_sys_sp(c):
    """No program can use `GetSysSp` (`A0:52`), so any value it returns will do."""
    c.m.call(0xa0, 0x52)
    c.expect(True)


@case("calls", "C0h numbers from 80h are the B0h entries", (0xc0, 0x80))
def mirrors(c):
    """psx-spx: "C(80h..FFh) Mirrors to B(00h..7Fh)" """
    for n in (0x56, 0x57):
        got = c.m.call(0xc0, 0x80 + n), c.m.call(0xb0, n)
        c.expect(got[0] == got[1] and got[0] != 0, got)     # an address, with or without 80000000h
    first, second = (c.m.call(0xc0, 0x80 + 0x08, 0xf4000001, 4, 0x2000, 0), c.m.call(0xb0, 0x08, 0xf4000001, 4, 0x2000, 0))
    c.expect(second == first + 1, second - first)
