# SPDX-License-Identifier: MPL-2.0
"""The lid closed again, and a disc swapped under a running program."""
from __future__ import annotations

from . import framework as fw
from .cases_card import FAIL, call
from .cases_cd import interrupting, open_file
from .host import mkdisc

CASES, _case = fw.collector()
case = interrupting(_case)
SETTLE = 1500            # ReARMed goes on reporting the lid open for most of this after it has closed


@case("cdfiles", "drive: after the lid closes CdGetStatus returns 12h, then 02h", (0xa0, 0xa6))
def status_after_lid(c):
    """ "After the lid has been closed again, the first `CdGetStatus` returns `12h` and the next `02h`." """
    c.m.set_tray(True)
    c.m.run(60)
    got = call(c, 0xa0, 0xa6)
    c.expect(got == 0x10, got)
    c.m.set_tray(False)
    c.m.run(SETTLE)
    got = call(c, 0xa0, 0xa6), call(c, 0xa0, 0xa6)
    c.expect(got == (0x12, 0x02), got)


def swap(c) -> None:
    c.m.boot()
    c.m.call(0xb0, 0x18)
    c.m.interrupts_on()
    fd = open_file(c, "SECOND.TXT")
    c.expect(fd == FAIL, fd == FAIL)
    c.m.set_tray(True)
    c.m.run(60)
    c.m.select_disc(1)
    c.m.set_tray(False)
    c.m.run(SETTLE)


@_case("cdfiles", "files: an open straight after a disc change reads the new disc", (0xb0, 0x32), boot="swap")
def open_changed(c):
    """ "A changed disc: `open` or `cd` made straight after the change reads the new disc's directory." """
    swap(c)
    fd = open_file(c, "SECOND.TXT")
    c.expect(fd < 16, fd < 16)
    out = c.m.alloc(2048)
    got = call(c, 0xb0, 0x34, fd, out, 2048)
    c.expect(got != FAIL and c.m.read(out, len(mkdisc.SECOND)) == mkdisc.SECOND, got != FAIL)


@_case("cdfiles", "files: a cd straight after a disc change reads the new disc", (0xb0, 0x40), boot="swap")
def cd_changed(c):
    swap(c)
    call(c, 0xb0, 0x40, c.m.cstr("cdrom:\\DIR1"))
    fd = open_file(c, "NESTED.TXT")
    c.expect(fd < 16, fd < 16)
    call(c, 0xb0, 0x40, c.m.cstr("cdrom:\\"))
    fd = open_file(c, "SECOND.TXT")
    c.expect(fd < 16, fd < 16)
