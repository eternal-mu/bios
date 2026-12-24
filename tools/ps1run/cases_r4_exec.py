# SPDX-License-Identifier: MPL-2.0
"""LoadTest, Load and LoadExec (psx-spx, "BIOS File Execute and Flush Cache")."""
from __future__ import annotations

from . import framework as fw
from .cases_card import call
from .cases_cd import interrupting
from .host import layout, mips

CASES, _case = fw.collector()
case = interrupting(_case)

SUB_STACK_BASE, SUB_STACK_OFFSET = 0x8009d000, 0x400


@case("cdfiles", "LoadTest and Load return 1 for a program and for a long file of any bytes, 0 for none or a few bytes", (0xa0, 0x41), (0xa0, 0x42))
def returns(c):
    """ "`LoadTest` (`A0:41`) and `Load` (`A0:42`) return 1 on success and 0 for a missing file or a file of a few bytes. A long file of
    arbitrary bytes returned 1 from both: the header is not validated." """
    vectors = c.m.read(0x80000000, 0x500)
    for name, expected in (("SUB.EXE", 1), ("DATA.BIN", 1), ("TINY.TXT", 0), ("NOTHERE.EXE", 0)):
        for number in (0x41, 0x42):
            c.m.reset_scratch()
            header = c.m.alloc(64)
            got = call(c, 0xa0, number, c.m.cstr("cdrom:%s;1" % name), header)
            c.expect(got == expected, (name, number, got))
    c.expect(c.m.read(0x80000000, 0x500) == vectors)


def load_exec(c, name: str) -> int:
    """Calls A0:51 from a stub that leaves a mark should the call come back, and runs on. Returns the mark's address."""
    mark = c.m.alloc(4)
    stub = c.m.stub(mips.li("t2", 0xa0), mips.jalr("t2"), mips.addiu("t1", "zero", 0x51), mips.li("t0", mark), mips.addiu("t1", "zero", 1),
                    mips.sw("t1", 0, "t0"), mips.branch(-1), mips.NOP)
    path = c.m.cstr(name)
    c.m.write(layout.SUB_OUT, bytes(16))
    try:
        c.m.fn(stub, path, SUB_STACK_BASE, SUB_STACK_OFFSET, limit=300)
    except fw.Stuck:
        pass
    return mark


@case("cdfiles", "LoadExec runs the program on the stack asked for", (0xa0, 0x51))
def exec_on_stack(c):
    """ "`LoadExec` (`A0:51`) starts the program with `a0` = 1, `a1` = 0 on the stack asked for. When it returns [...] the boot file
    is not started again" """
    mark = load_exec(c, "cdrom:sub.exe")
    for _ in range(900):
        if c.m.u32(layout.SUB_OUT + 12):
            break
        c.m.run(1)
    seen = tuple(c.m.u32(layout.SUB_OUT + 4 * i) for i in range(4))
    c.expect(seen == (1, 0, layout.SUB_GP, SUB_STACK_BASE + SUB_STACK_OFFSET), seen)
    c.expect(not c.m.u32(mark))


@case("cdfiles", "LoadExec of a missing file does not come back to its caller", (0xa0, 0x51))
def exec_missing(c):
    mark = load_exec(c, "cdrom:NOTHERE.EXE;1")
    c.m.run(600)
    c.expect(not c.m.u32(mark))
