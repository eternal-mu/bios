# SPDX-License-Identifier: MPL-2.0
"""Files on the disc, the sector reads and the executable loader (psx-spx, "BIOS File Functions", "BIOS File Execute and Flush Cache", "BIOS CDROM
Functions"). The expected bytes and sector numbers come from the disc image the test disc builder makes."""
from __future__ import annotations

import functools
import struct

from . import framework as fw
from .cases_card import FAIL, READ, call, errno
from .cases_kernel import enable, open_event, test_event
from .host import layout, mkdisc, probe_exe

CASES, _case = fw.collector()

SECTOR = 2048


def interrupting(register):
    """A suite's `case`, for checks whose program has turned interrupts on first, as a program does before it uses the disc."""
    def case(*args, **kwargs):
        def add(fn):
            @functools.wraps(fn)
            def run(c):
                c.m.interrupts_on()
                fn(c)
            return register(*args, **kwargs)(run)
        return add
    return case


case = interrupting(_case)


@functools.lru_cache(maxsize=None)
def disc(region: str):
    """(image, {name: (sector, size)}) of the region's test disc."""
    image = mkdisc.image(probe_exe(), region)
    root = struct.unpack("<I", user(image, 16)[158:162])[0]
    data, at, found = user(image, root), 0, {}
    while at < SECTOR and data[at]:
        record = data[at:at + data[at]]
        name = record[33:33 + record[32]]
        if name not in (b"\0", b"\1"):
            found[name.split(b";")[0]] = (struct.unpack("<I", record[2:6])[0], struct.unpack("<I", record[10:14])[0])
        at += data[at]
    return image, found


def user(image: bytes, lba: int) -> bytes:
    return image[lba * 2352 + 24:lba * 2352 + 24 + SECTOR]


def open_file(c, name: str, table=0xb0, number=0x32):
    return call(c, table, number, c.m.cstr("cdrom:%s;1" % name), READ)


def table_of(i, a, b):
    return (0xa0, a) if i % 2 else (0xb0, b)


@case("cdfiles", "open and read a small file", (0xa0, 0x00), (0xb0, 0x32), (0xa0, 0x02), (0xb0, 0x34))
def small(c):
    for i in range(4):
        c.m.reset_scratch()
        fd = open_file(c, "TINY.TXT", *table_of(i, 0x00, 0x32))
        dst = c.m.alloc(SECTOR)
        got = call(c, *table_of(i, 0x02, 0x34), fd, dst, SECTOR)
        c.expect(2 <= fd < 16 and got != FAIL and c.m.read(dst, 4) == mkdisc.TINY, (fd < 16, got))
        call(c, 0xb0, 0x36, fd)


@case("cdfiles", "read whole sectors")
def sectors(c):
    data = mkdisc.data_file()
    for _ in range(4):
        c.m.reset_scratch()
        n = c.rng.randrange(1, 12)
        fd = open_file(c, "DATA.BIN")
        dst = c.m.alloc(n * SECTOR)
        got = call(c, 0xb0, 0x34, fd, dst, n * SECTOR)
        c.expect(got == n * SECTOR and c.m.read(dst, n * SECTOR) == data[:n * SECTOR], got)
        got = call(c, 0xb0, 0x34, fd, dst, SECTOR)                             # and on from there
        c.expect(got == SECTOR and c.m.read(dst, SECTOR) == data[n * SECTOR:(n + 1) * SECTOR], got)
        call(c, 0xb0, 0x36, fd)


@case("cdfiles", "lseek then read", (0xa0, 0x01), (0xb0, 0x33))
def seek(c):
    data = mkdisc.data_file()
    fd = open_file(c, "DATA.BIN")
    dst = c.m.alloc(SECTOR)
    where = 0
    for i in range(6):
        sector, whence = c.rng.randrange(33), i % 3 == 2
        move = (sector * SECTOR - (where if whence else 0)) & 0xffffffff
        at = call(c, *table_of(i, 0x01, 0x33), fd, move, int(whence))
        got = call(c, 0xb0, 0x34, fd, dst, SECTOR)
        c.expect(at == sector * SECTOR and got == SECTOR and c.m.read(dst, SECTOR) == data[sector * SECTOR:(sector + 1) * SECTOR], (at, got))
        where = (sector + 1) * SECTOR


@case("cdfiles", "close returns the handle and frees it", (0xa0, 0x04), (0xb0, 0x36))
def close(c):
    first = None
    for i in range(4):
        fd = open_file(c, "TINY.TXT")
        got = call(c, *table_of(i, 0x04, 0x36), fd)
        first = fd if first is None else first
        c.expect(got == fd and fd == first, (got == fd, fd == first))


@case("cdfiles", "a missing file: -1 and error 02h")
def missing(c):
    got = open_file(c, "NOTHERE.BIN")
    c.expect(got == FAIL, got)
    got = errno(c)
    c.expect(got == 0x02, got)


@case("cdfiles", "isatty is 0 for a disc file and the dummy TTY", (0xa0, 0x07), (0xb0, 0x39))
def isatty(c):
    fd = open_file(c, "TINY.TXT")
    for i, handle in enumerate((fd, fd, 1, 0)):
        got = call(c, *table_of(i, 0x07, 0x39), handle)
        c.expect(got == 0, got)


@case("cdfiles", "getc and putc: -1 for a bad handle", (0xa0, 0x08), (0xa0, 0x09), (0xb0, 0x3a), (0xb0, 0x3b))
def getc_putc(c):
    for table, number in ((0xa0, 0x08), (0xb0, 0x3a)):
        got = call(c, table, number, 13)
        c.expect(got == FAIL, got)
    for table, number in ((0xa0, 0x09), (0xb0, 0x3b)):
        got = call(c, table, number, 65, 13)
        c.expect(got == FAIL, got)


@case("cdfiles", "writing to the disc writes nothing", (0xa0, 0x03), (0xb0, 0x35))
def write(c):
    fd = open_file(c, "TINY.TXT")
    for table, number in ((0xa0, 0x03), (0xb0, 0x35)):
        got = call(c, table, number, fd, c.m.data(bytes(SECTOR)), SECTOR)
        c.expect(got == 0, got)


@case("cdfiles", "ioctl on a disc file comes back", (0xa0, 0x05), (0xb0, 0x37))
def ioctl(c):
    fd = open_file(c, "TINY.TXT")
    for table, number in ((0xa0, 0x05), (0xb0, 0x37)):
        call(c, table, number, fd, 0, 0)
        c.expect(True)


@case("cdfiles", "cd moves the current directory", (0xb0, 0x40))
def chdir(c):
    got = call(c, 0xb0, 0x40, c.m.cstr("cdrom:\\DIR1"))
    c.expect(True, got)                    # what it returns is not documented: recorded, not judged
    fd = open_file(c, "NESTED.TXT")
    dst = c.m.alloc(SECTOR)
    call(c, 0xb0, 0x34, fd, dst, SECTOR)
    c.expect(fd < 16 and c.m.read(dst, len(mkdisc.NESTED)) == mkdisc.NESTED, fd < 16)


@case("cdfiles", "firstfile and nextfile list the directory", (0xb0, 0x42), (0xb0, 0x43))
def listing(c):
    _, found = disc(c.region)
    entry = c.m.alloc(64)
    seen, got = {}, call(c, 0xb0, 0x42, c.m.cstr("cdrom:*"), entry)
    while got == entry and len(seen) < 20:
        seen[c.m.string(entry, 20).split(b";")[0]] = (c.m.u32(entry + 0x20), c.m.u32(entry + 0x18))
        got = call(c, 0xb0, 0x43, entry)
    for name, want in sorted(found.items()):
        if name == b"DIR1":
            continue                                    # a directory's entry is not promised
        c.expect(seen.get(name) == want, seen.get(name) == want)


@case("cdfiles", "CdGetLbn gives a file's first sector", (0xa0, 0xa4))
def lbn(c):
    _, found = disc(c.region)
    for name in (b"SYSTEM.CNF", b"TINY.TXT", b"SUB.EXE"):     # not the directory's first file, which is documented to answer -1
        got = call(c, 0xa0, 0xa4, c.m.cstr(b"\\" + name + b";1"))     # "a path without the device name, ;1 included"
        c.expect(got == found[name][0], got)


@case("cdfiles", "CdReadSector reads sectors by number", (0xa0, 0xa5))
def read_sector(c):
    image, found = disc(c.region)
    base = found[b"DATA.BIN"][0]
    for _ in range(4):
        c.m.reset_scratch()
        first, n = base + c.rng.randrange(20), c.rng.randrange(1, 8)
        dst = c.m.alloc(n * SECTOR)
        got = call(c, 0xa0, 0xa5, n, first, dst)
        c.expect(got == n and c.m.read(dst, n * SECTOR) == b"".join(user(image, first + i) for i in range(n)), got)


@case("cdfiles", "CdGetStatus: the motor is on", (0xa0, 0xa6))
def status(c):
    for _ in range(3):
        got = call(c, 0xa0, 0xa6)
        c.expect(got != FAIL and got & 0x02, got & 0x12)


def completed(c, event, frames: int = 400) -> bool:
    for _ in range(frames // 4):
        if test_event(c, event):
            return True
        c.m.run(4)
    return False


def cd_event(c):
    event = open_event(c, 0xf0000003, 0x20)
    enable(c, event)
    return event


def msf(c, lba: int) -> int:
    total = lba + 150
    return c.m.data(bytes(mkdisc.bcd(v) for v in (total // 4500, total // 75 % 60, total % 75)))


@case("cdfiles", "CdAsyncSeekL and CdAsyncReadSector read and report", (0xa0, 0x78), (0xa0, 0x7e))
def async_read(c):
    image, found = disc(c.region)
    event = cd_event(c)
    for _ in range(3):
        first, n = found[b"DATA.BIN"][0] + c.rng.randrange(20), c.rng.randrange(1, 5)
        dst = c.m.alloc(n * SECTOR)
        got = call(c, 0xa0, 0x78, msf(c, first))
        c.expect(got == 1 and completed(c, event), got)
        got = call(c, 0xa0, 0x7e, n, dst, 0x80)
        done = completed(c, event)
        c.m.run(8)
        c.expect(got == 1 and done and c.m.read(dst, n * SECTOR) == b"".join(user(image, first + i) for i in range(n)), (got, done))


@case("cdfiles", "CdAsyncGetStatus and CdAsyncSetMode report", (0xa0, 0x7c), (0xa0, 0x81))
def async_status(c):
    event = cd_event(c)
    out = c.m.data(b"\xff" * 4)
    got = call(c, 0xa0, 0x7c, out)
    c.expect(got == 1 and completed(c, event) and c.m.u8(out) & 0x02, got)
    for mode in (0x80, 0x00):
        got = call(c, 0xa0, 0x81, mode)
        c.expect(got == 1 and completed(c, event), got)


def header(c):
    at = c.m.alloc(64)
    c.m.write(at, bytes(64))
    return at


def load(c, number: int):
    hdr = header(c)
    call(c, 0xa0, number, c.m.cstr("cdrom:SUB.EXE;1"), hdr)
    return hdr


@case("cdfiles", "LoadTest reads the program header", (0xa0, 0x41))
def load_test(c):
    hdr = load(c, 0x41)
    c.expect(c.m.read(hdr, 0x2c) == mkdisc.sub_exe()[0x10:0x3c])
    c.expect(c.m.read(layout.SUB_AT, 16) != mkdisc.sub_exe()[2048:2064])      # the body is left on the disc


@case("cdfiles", "Load reads the program too", (0xa0, 0x42))
def load_body(c):
    hdr = load(c, 0x42)
    c.expect(c.m.read(hdr, 0x2c) == mkdisc.sub_exe()[0x10:0x3c])
    c.expect(c.m.read(layout.SUB_AT, 2048) == mkdisc.sub_exe()[2048:])


@case("cdfiles", "Exec runs a loaded program and returns 1", (0xa0, 0x43))
def execute(c):
    for _ in range(3):
        c.m.reset_scratch()
        hdr = load(c, 0x42)
        a, b = c.rng.getrandbits(32), c.rng.getrandbits(32)
        c.m.write(layout.SUB_FILL, b"\x55" * layout.SUB_FILL_SIZE)
        c.m.write(layout.SUB_OUT, bytes(16))
        got = call(c, 0xa0, 0x43, hdr, a, b)
        c.expect(got == 1, got)
        seen = tuple(c.m.u32(layout.SUB_OUT + 4 * i) for i in range(4))
        c.expect(seen == (a, b, layout.SUB_GP, layout.SUB_STACK + layout.SUB_STACK_SIZE), seen)
        c.expect(c.m.read(layout.SUB_FILL, layout.SUB_FILL_SIZE) == bytes(layout.SUB_FILL_SIZE))


def _init96(number):
    """The documents say the boot calls it once already and nothing about calling it again: recorded only."""
    def fn(c):
        call(c, 0xa0, number)
        c.m.interrupts_on()
        c.expect(True)
        fd = open_file(c, "TINY.TXT")
        c.expect(fd < 16, fd < 16)
    return fn


case("cdfiles", "a second _96_init (A0:54), then open a file", (0xa0, 0x54), record_only=True, unjudged="never returns")(_init96(0x54))
case("cdfiles", "a second _96_init (A0:71), then open a file", (0xa0, 0x71), record_only=True, unjudged="never returns")(_init96(0x71))
