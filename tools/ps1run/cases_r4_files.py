# SPDX-License-Identifier: MPL-2.0
"""The current directory and the file system's small calls (psx-spx, Kernel chapter)."""
from __future__ import annotations

from . import framework as fw
from .cases_card import FAIL, call
from .cases_cd import interrupting, open_file
from .cases_r4_terminal import capture, text_at
from .host import layout, mips

CASES, _case = fw.collector()
case = interrupting(_case)


def change(c, path):
    c.m.reset_scratch()
    return call(c, 0xb0, 0x40, c.m.cstr(path))


@case("cdfiles", "files: cd returns 0 and moves; other forms and a missing directory open nothing", (0xb0, 0x40))
def cd_forms(c):
    """ "`cd` (`B0:40`) returns `0` whether it succeeds or not ... `cdrom:\\DIR` then opens names in `DIR`. It does not check that the
    directory exists, and after a missing one no name relative to it opens. The forms without the leading backslash or with a trailing one
    did not work." """
    for path, moved in (("cdrom:\\DIR1", True), ("cdrom:\\NODIR", False), ("cdrom:DIR1", False), ("cdrom:\\DIR1\\", False)):
        c.m.restore()
        c.m.interrupts_on()
        got = change(c, path)
        c.expect(got == 0, got)
        fd = open_file(c, "NESTED.TXT")
        c.expect((fd < 16) == moved, (path, fd < 16))


@case("calls", "C0:19 _ioabort prints its two strings and calls A0:B2 with 1", (0xc0, 0x19))
def io_abort(c):
    """psx-spx: "_ioabort(txt1,txt2) ... Displays the two strings on the TTY ... And does then execute _ioabort_raw(1)" """
    record = c.m.alloc(8)
    stub = c.m.stub(mips.li("t0", record), mips.sw("a0", 0, "t0"), mips.jr("ra"), mips.NOP)
    c.m.put32(0x80000200 + 4 * 0xb2, stub)
    out = capture(c)
    c.m.call(0xc0, 0x19, c.m.cstr("ab"), c.m.cstr("cd"))
    text = text_at(c, out)
    first = text.find(b"ab")
    got = first >= 0 and text.find(b"cd", first + 2) >= 0, c.m.u32(record)     # the words round them are the image's own
    c.expect(got == (True, 1), got)


@case("calls", "C0:09 SysInitKernelVariables comes back and the kernel still answers", (0xc0, 0x09))
def kernel_variables(c):
    """psx-spx: "during the boot process, the BIOS accidently overwrites the first opcode of this function ... thereafter, this function
    won't work anymore (nor would it be of any use)." """
    before = c.m.call(0xc0, 0x04)
    c.m.call(0xc0, 0x09)
    c.expect(c.m.call(0xc0, 0x04) == before < layout.EVENTS)
    c.m.interrupts_on()
    fd = open_file(c, "TINY.TXT")
    c.expect(fd < 16, fd < 16)


@case("state", "the words at 64h and 68h, and a halfword at 0 that is not zero")
def fixed_words(c):
    """ "`64h` = 0, `68h` = `FFh`" and psx-spx: "the halfword at [0] must non-zero" """
    got = c.m.u32(0x80000064), c.m.u32(0x80000068)
    c.expect(got == (0, 0xff), got)
    c.expect(c.m.u16(0x80000000) != 0)


@case("state", "the BIOS leaves DF80h-DFFFh alone")
def patch_area(c):
    """psx-spx: "0000DF80h 80h Used for BIOS Patches (ie. used by games, not used by BIOS)" """
    pattern = bytes(range(1, 0x81))
    c.m.write(0x8000df80, pattern)
    c.m.interrupts_on()
    for _ in range(3):
        open_file(c, "TINY.TXT")
        c.m.call(0xa0, 0x3f, c.m.cstr("%d%d%d%d%d%d\n"), 1, 2, 3, 4, 5)
    c.m.run(10)
    c.expect(c.m.read(0x8000df80, 0x80) == pattern)
