# SPDX-License-Identifier: MPL-2.0
"""The disc drive: its setup, calls and events. Each check quotes its
line."""
from __future__ import annotations

from . import framework as fw
from .cases_card import FAIL, call
from .cases_cd import SECTOR, cd_event, completed, disc, interrupting, msf, open_file, user
from .cases_kernel import B, enable, open_event, test_event
from .cases_pads import chain_length
from .host import layout, mips, mkdisc

CASES, _case = fw.collector()
case = interrupting(_case)

CLASS = 0xf0000003
SPECS = (0x10, 0x20, 0x40, 0x80, 0x8000)


def events(c):
    """(class, status, spec, mode) of the first five event blocks (psx-spx, "BIOS Control Blocks": 1Ch bytes, table address at 120h)."""
    at = c.m.u32(0x80000120)
    return [tuple(c.m.u32(at + 0x1c * i + off) for off in (0, 4, 8, 12)) for i in range(5)]


def five_open(c) -> bool:
    return all(cls == CLASS and status in (0x2000, 0x4000) and spec == want and mode == 0x2000
               for (cls, status, spec, mode), want in zip(events(c), SPECS))


def status_of(c, event) -> int:
    return c.m.u32(c.m.u32(0x80000120) + 0x1c * (event & 0xffff) + 4)


def stuck(c, table, number, *args) -> bool:
    """Whether the call never comes back. The probe is lost with it, so this is the last thing a check does on the machine."""
    try:
        c.m.call(table, number, *args, limit=60)
    except fw.Stuck:
        return True
    return False


def watched(c, spec):
    event = open_event(c, CLASS, spec)
    enable(c, event)
    return event


def together(c, entry, event):
    """A call and a test of an event in the same pass of the program: (returned, was it delivered already)."""
    table, number, *args = entry
    return c.m.ops([(layout.OP_CALL, table, number, *args), (layout.OP_CALL, 0xb0, 0x0b, event)])


def register(c, address: int) -> int:
    """A hardware register, read by the program."""
    return c.m.fn(c.m.stub(mips.li("t0", address), mips.lw("v0", 0, "t0"), mips.jr("ra"), mips.NOP), limit=60)


def i_mask(c) -> int:
    return register(c, 0x1f801074) & 0x7ff


def reads(c) -> bool:
    fd = open_file(c, "TINY.TXT")
    dst = c.m.alloc(SECTOR)
    call(c, 0xb0, 0x34, fd, dst, SECTOR)
    call(c, 0xb0, 0x36, fd)
    return fd < 16 and c.m.read(dst, 4) == mkdisc.TINY


@case("cdfiles", "drive: at hand-off five events are open and priority 0 holds the drive's two elements")
def at_handoff(c):
    """"the first five event blocks are open and enabled: class F0000003h, specs 10h, 20h, 40h, 80h, 8000h in that order, mode 2000h.
    Priority 0 of the exception chains holds three elements, two of them for the drive." """
    for i, ((cls, status, spec, mode), want) in enumerate(zip(events(c), SPECS)):
        c.expect((cls, spec, mode) == (CLASS, want, 0x2000) and status in (0x2000, 0x4000), (i, hex(status)))
    c.expect(chain_length(c, 0) == 3, chain_length(c, 0))


@case("cdfiles", "drive: _96_remove takes everything down and _96_init puts it back", (0xa0, 0x54), (0xa0, 0x56), (0xa0, 0x71), (0xa0, 0x72))
def remove_init(c):
    """"_96_remove frees the five blocks and takes the two elements off; it returns with interrupts disabled and I_MASK unchanged.
    _96_init after it returns 1, opens the same five blocks, puts the elements back and returns with interrupts enabled." """
    for init, remove in ((0x54, 0x56), (0x71, 0x72)):
        c.m.interrupts_on()
        before = i_mask(c)
        call(c, 0xa0, remove)
        sr = c.m.status_register()
        after = i_mask(c)
        c.expect(not sr & 1 and before == after, (sr & 1, hex(before), hex(after)))
        c.expect(chain_length(c, 0) == 1 and all(e[1] == 0 for e in events(c)), chain_length(c, 0))
        got = call(c, 0xa0, init)
        c.expect(got == 1 and c.m.status_register() & 1, got)
        c.expect(chain_length(c, 0) == 3 and five_open(c), chain_length(c, 0))
        c.expect(reads(c))


@case("cdfiles", "drive: DequeueCdIntr and EnqueueCdIntr", (0xa0, 0xa2), (0xa0, 0xa3))
def queue(c):
    """"DequeueCdIntr (A0:A3) takes the same two elements off and EnqueueCdIntr (A0:A2, returns 0) puts them back." """
    call(c, 0xa0, 0xa3)
    c.expect(chain_length(c, 0) == 1, chain_length(c, 0))
    got = call(c, 0xa0, 0xa2)
    c.expect(got == 0 and chain_length(c, 0) == 3, (got, chain_length(c, 0)))


@case("cdfiles", "drive: A0:90-93 and 95 return 0, A0:96-99 return 1",
      (0xa0, 0x90), (0xa0, 0x91), (0xa0, 0x92), (0xa0, 0x93), (0xa0, 0x95), (0xa0, 0x96), (0xa0, 0x97), (0xa0, 0x98), (0xa0, 0x99))
def inner(c):
    """"A0:90 to 93 return 0 when called with interrupts off, and disc reads work after them [...] A0:95 returns 0 and resets the drive: an
    open made straight after it never returns, one made 5 frames later works. A0:96 to 99 return 1." """
    c.m.syscall(1)
    for number in (0x90, 0x91, 0x92, 0x93):
        got = call(c, 0xa0, number, 0, 0, 0)
        c.expect(got == 0, (hex(number), got))
    c.m.interrupts_on()
    c.expect(reads(c))
    got = call(c, 0xa0, 0x95, 0, 0, 0)
    c.expect(got == 0, got)
    c.m.run(8)
    c.expect(reads(c))
    for number in (0x96, 0x97, 0x98, 0x99):
        got = call(c, 0xa0, number)
        c.expect(got == 1, (hex(number), got))


@case("cdfiles", "drive: SetCdromIrqAutoAbort keeps a value for each of three types", (0xa0, 0x9e))
def auto_abort(c):
    """"SetCdromIrqAutoAbort(type, value) keeps one value for each of types 0, 1 and 2, returns the one it replaces, and starts with
    1, 1 and 4." """
    for kind, start in enumerate((1, 1, 4)):
        got = call(c, 0xa0, 0x9e, kind, 7 + kind)
        c.expect(got == start, (kind, got))
    for kind in range(3):
        got = call(c, 0xa0, 0x9e, kind, 0)
        c.expect(got == 7 + kind, (kind, got))


@case("cdfiles", "drive: the error code before and after a drive error", (0xa0, 0x94))
def error_code(c):
    """"CdromGetInt5errCode(p, q) stores 0 and 0 before any drive error. After one, the drive's status byte and error code (lid open:
    11h, 80h)." "Lid open: CdGetStatus returns 10h; a seek delivers 8000h." """
    first, second = c.m.data(b"\xff" * 4), c.m.data(b"\xff" * 4)
    call(c, 0xa0, 0x94, first, second)
    c.expect((c.m.u8(first), c.m.u8(second)) == (0, 0), (c.m.u8(first), c.m.u8(second)))
    failed = watched(c, 0x8000)
    where = msf(c, disc(c.region)[1][b"DATA.BIN"][0])
    c.m.set_tray(True)
    try:
        c.m.run(30)
        got = call(c, 0xa0, 0xa6)
        c.expect(got == 0x10, hex(got))
        got = call(c, 0xa0, 0x78, where)
        c.expect(completed(c, failed), got)
        call(c, 0xa0, 0x94, first, second)
        c.expect((c.m.u8(first), c.m.u8(second)) == (0x11, 0x80), (hex(c.m.u8(first)), hex(c.m.u8(second))))
    finally:
        c.m.set_tray(False)


@case("cdfiles", "drive: CdAsyncGetStatus and CdAsyncSetMode report after they return", (0xa0, 0x7c), (0xa0, 0x81))
def after_return(c):
    """"CdAsyncGetStatus(p) returns 1 and, with interrupts on, has stored the drive status (02h with a disc at rest) when it returns; a 20h event
    follows from the drive's interrupt, not yet there on return and there a frame later. CdAsyncSetMode returns 1, 20h likewise." """
    done = cd_event(c)
    out = c.m.data(b"\xff" * 4)
    for entry in ((0xa0, 0x7c, out), (0xa0, 0x81, 0x80)):
        got, ready = together(c, entry, done)
        stored = c.m.u8(out)
        c.m.run(1)
        after = test_event(c, done)
        c.expect((got, ready, after, stored) == (1, 0, 1, 0x02), (got, ready, after, hex(stored)))


@case("cdfiles", "drive: CdAsyncSeekL and CdAsyncReadSector report later", (0xa0, 0x78), (0xa0, 0x7e))
def later(c):
    """"CdAsyncSeekL returns 1, 20h later. CdAsyncReadSector(n, buf, mode) returns 1 for n of 1 or more, puts n sectors in buf, and
    delivers only 20h, later." """
    image, found = disc(c.region)
    done = cd_event(c)
    others = [watched(c, spec) for spec in (0x10, 0x40, 0x80, 0x8000)]
    for _ in range(3):
        first, n = found[b"DATA.BIN"][0] + c.rng.randrange(20), c.rng.randrange(1, 5)
        got, ready = together(c, (0xa0, 0x78, msf(c, first)), done)
        c.expect((got, ready) == (1, 0) and completed(c, done), (got, ready))
        dst = c.m.alloc(n * SECTOR)
        got, ready = together(c, (0xa0, 0x7e, n, dst, 0x80), done)
        arrived = completed(c, done)
        c.expect((got, ready) == (1, 0) and arrived and c.m.read(dst, n * SECTOR) == b"".join(user(image, first + i) for i in range(n)),
                 (got, ready, arrived))
    c.expect(not any(test_event(c, e) for e in others))
    c.expect(reads(c))                                                        # and the drive is free for the files afterwards


@case("cdfiles", "drive: CdAsyncReadSector refuses a count of 0 or less", (0xa0, 0x7e))
def no_count(c):
    """"for n of 0 or -1 it returns 0 and delivers nothing." """
    every = [watched(c, spec) for spec in SPECS]
    dst = c.m.alloc(SECTOR)
    for n in (0, FAIL):
        got = call(c, 0xa0, 0x7e, n, dst, 0x80)
        c.m.run(60)
        c.expect(got == 0 and not any(test_event(c, e) for e in every), got)


@case("cdfiles", "drive: an address that is not BCD delivers 8000h", (0xa0, 0x78))
def not_bcd(c):
    """"A seek past the end of the disc or to an address that is not BCD delivers 8000h." """
    failed = watched(c, 0x8000)
    call(c, 0xa0, 0x78, c.m.data(b"\xaa\xbb\xcc\x00"))
    c.expect(completed(c, failed))


@case("cdfiles", "drive: CdReadSector and CdGetStatus return and report", (0xa0, 0xa5), (0xa0, 0xa6))
def read_and_status(c):
    """"CdReadSector(n, lba, buf) returns n and delivers 20h. CdGetStatus returns the drive status (02h) and delivers 20h once." """
    image, found = disc(c.region)
    done = cd_event(c)
    first, dst = found[b"DATA.BIN"][0], c.m.alloc(2 * SECTOR)
    got = call(c, 0xa0, 0xa5, 2, first, dst)
    c.expect(got == 2 and test_event(c, done) and c.m.read(dst, 2 * SECTOR) == user(image, first) + user(image, first + 1), got)
    got = call(c, 0xa0, 0xa6)
    c.expect(got == 0x02 and test_event(c, done) and not test_event(c, done), hex(got))


@case("cdfiles", "drive: CdReadSector of no sectors never returns", (0xa0, 0xa5))
def read_nothing(c):
    """"With n = 0 [...] it never returns." """
    c.expect(stuck(c, 0xa0, 0xa5, 0, disc(c.region)[1][b"DATA.BIN"][0], c.m.alloc(SECTOR)))


@case("cdfiles", "drive: with interrupts off CdReadSector never returns", (0xa0, 0xa5))
def read_off(c):
    """"or with interrupts off, it never returns" """
    at = disc(c.region)[1][b"DATA.BIN"][0]
    c.m.syscall(1)
    c.expect(stuck(c, 0xa0, 0xa5, 1, at, c.m.alloc(SECTOR)))


@case("cdfiles", "drive: with interrupts off CdGetStatus never returns", (0xa0, 0xa6))
def status_off(c):
    """"and CdGetStatus with interrupts off does not either." """
    c.m.syscall(1)
    c.expect(stuck(c, 0xa0, 0xa6))


@case("cdfiles", "files: with interrupts off an open never returns", (0xb0, 0x32))
def open_off(c):
    """"with interrupts off an open never returns." """
    name = c.m.cstr("cdrom:TINY.TXT;1")
    c.m.syscall(1)
    c.expect(stuck(c, 0xb0, 0x32, name, 1))


@case("cdfiles", "drive: open, read and firstfile report, close and an unknown device do not", (0xb0, 0x32), (0xb0, 0x34), (0xb0, 0x42))
def file_events(c):
    """"On cdrom:, open, read and firstfile deliver 20h at least once each, a failed open for a missing name too; close and an open of an
    unknown device deliver nothing." """
    done = cd_event(c)
    test_event(c, done)
    fd = open_file(c, "TINY.TXT")
    c.expect(test_event(c, done))
    call(c, 0xb0, 0x34, fd, c.m.alloc(SECTOR), SECTOR)
    c.expect(test_event(c, done))
    call(c, 0xb0, 0x36, fd)
    c.expect(not test_event(c, done))
    call(c, 0xb0, 0x32, c.m.cstr("nodev:X;1"), 1)
    c.expect(not test_event(c, done))
    got = open_file(c, "NOTHERE.BIN")
    c.expect(got == FAIL and test_event(c, done), got)
    call(c, 0xb0, 0x42, c.m.cstr("cdrom:*"), c.m.alloc(64))
    c.expect(test_event(c, done))


def lid_open(c, table, number, *args):
    failed = watched(c, 0x8000)
    c.m.set_tray(True)
    try:
        c.m.run(30)
        c.expect(stuck(c, table, number, *args))
        c.expect(status_of(c, failed) == 0x4000, hex(status_of(c, failed)))
    finally:
        c.m.set_tray(False)


@case("cdfiles", "drive: with the lid open CdReadSector retries for ever", (0xa0, 0xa5))
def read_lid(c):
    """"Lid open: [...] CdReadSector and a file open never return, delivering 8000h as they retry." """
    lid_open(c, 0xa0, 0xa5, 1, disc(c.region)[1][b"DATA.BIN"][0], c.m.alloc(SECTOR))


@case("cdfiles", "files: with the lid open an open retries for ever", (0xb0, 0x32))
def open_lid(c):
    """The same line."""
    lid_open(c, 0xb0, 0x32, c.m.cstr("cdrom:TINY.TXT;1"), 1)


@case("cdfiles", "drive: an interrupt nobody asked for is acknowledged")
def unasked(c):
    """A GetStat sent to the drive by the program itself: its answer comes with no request of the kernel's waiting for it."""
    send = c.m.stub(mips.li("t0", 0x1f801800), mips.sb("zero", 0, "t0"), mips.li("t1", 1), mips.sb("t1", 1, "t0"), mips.jr("ra"), mips.NOP)
    try:
        c.m.fn(send, limit=60)
        c.m.run(30)
        got = register(c, 0x1f801070)
    except fw.Stuck:
        c.expect(False, "the machine never left the interrupt")
        return
    c.expect(not got & 4, hex(got))
    c.expect(reads(c))
