# SPDX-License-Identifier: MPL-2.0
"""Devices and file calls on the disc. Each check states its fact."""
from __future__ import annotations

from . import framework as fw
from .cases_card import FAIL, READ, call, errno
from .cases_cd import SECTOR, disc, interrupting, open_file, user
from .cases_cd_events import stuck
from .host import mips, mkdisc

CASES, _case = fw.collector()
case = interrupting(_case)


def open_path(c, path: str, mode: int = READ) -> int:
    return call(c, 0xb0, 0x32, c.m.cstr(path), mode)


@case("cdfiles", "files: the devices at hand-off, and the first disc file is handle 2")
def at_handoff(c):
    """"the device table (address at 80000150h, 320h bytes: 10 slots of 50h) holds three devices, in this order: tty (flags 1, sector
    size 1), cdrom (flags 14h, 800h), bu (flags 14h, 80h). The open-file table (address at 80000140h) is 16 blocks of 2Ch bytes [...]
    the first disc file a program opens is handle 2." """
    table = c.m.u32(0x80000150)
    c.expect(c.m.u32(0x80000154) == 0x320 and c.m.u32(0x80000144) == 16 * 0x2c, (hex(c.m.u32(0x80000154)), hex(c.m.u32(0x80000144))))
    for i, want in enumerate(((b"tty", 1, 1), (b"cdrom", 0x14, 0x800), (b"bu", 0x14, 0x80))):
        at = table + 0x50 * i
        named = call(c, 0xa0, 0x17, c.m.u32(at), c.m.cstr(want[0])) == 0            # strcmp: the name may be anywhere, ROM too
        got = (named, c.m.u32(at + 4), c.m.u32(at + 8))
        c.expect(got == (True,) + want[1:], (want[0], got))
    fd = open_file(c, "TINY.TXT")
    c.expect(fd == 2, fd)


@case("cdfiles", "files: testdevice answers for cdrom and tty", (0xb0, 0x59))
def testdevice(c):
    """"testdevice (B0:59) returns 1 for a name beginning cdrom or tty, with or without a colon, digits or a path, and 0 for bu00:, an
    unknown name, an empty string or CDROM:." """
    for name, want in (("cdrom", 1), ("cdrom:", 1), ("cdrom0:", 1), ("cdrom:\\TINY.TXT;1", 1), ("tty", 1), ("tty00:", 1),
                       ("bu00:", 0), ("nodev:", 0), ("", 0), ("CDROM:", 0)):
        got = call(c, 0xb0, 0x59, c.m.cstr(name))
        c.expect(got == want, (name, got))


@case("cdfiles", "files: the forms of a disc file's name")
def names(c):
    """"cdrom:\\A.BIN;1, cdrom:A.BIN;1, cdrom0:, two backslashes, a lower-case file name and a missing ;1 all open the file. A forward
    slash, another version number, * or trailing text fails with errno 2; a missing file or directory, and a bare cdrom:, the
    same. ? in the name works as in firstfile (any one character, or the end of the name). An unknown or upper-case device, or no device name,
    fails with errno 13h. [...] Any other mode [than 0] reads a cdrom: file alike." """
    for path in ("cdrom:\\TINY.TXT;1", "cdrom:TINY.TXT;1", "cdrom0:TINY.TXT;1", "cdrom:\\\\TINY.TXT;1", "cdrom:\\tiny.txt;1",
                 "cdrom:\\TINY.TXT", "cdrom:TIN?.TXT;1"):
        fd = open_path(c, path)
        c.expect(2 <= fd < 16, (path, fd))
        call(c, 0xb0, 0x36, fd)
    for path, want in (("cdrom:DIR1/NESTED.TXT;1", 2), ("cdrom:TINY.TXT;2", 2), ("cdrom:TINY.*", 2), ("cdrom:TINY?.TXT;1", 2),
                       ("cdrom:TINY.TXT;1X", 2), ("cdrom:NOTHERE.BIN;1", 2), ("cdrom:\\NODIR\\TINY.TXT;1", 2), ("cdrom:", 2),
                       ("nodev:TINY.TXT;1", 0x13), ("CDROM:TINY.TXT;1", 0x13), ("TINY.TXT;1", 0x13)):
        fd = open_path(c, path)
        got = errno(c)
        c.expect(fd == FAIL and got == want, (path, fd == FAIL, got))
    for mode in (2, 3, 0x200):
        fd = open_path(c, "cdrom:TINY.TXT;1", mode)
        c.expect(2 <= fd < 16, (mode, fd))
        call(c, 0xb0, 0x36, fd)


@case("cdfiles", "files: mode 0 gives a handle that is not open")
def mode_zero(c):
    """"The mode given to open is kept as the handle's in-use flags: with mode 0, open returns a handle that is not open (read and close give
    -1, errno 9, and the next open takes it again)." """
    fd = open_path(c, "cdrom:TINY.TXT;1", 0)
    c.expect(2 <= fd < 16, fd)
    out = c.m.alloc(2048)
    for number, args in ((0x34, (out, 2048)), (0x36, ())):
        got = call(c, 0xb0, number, fd, *args)
        why = errno(c)
        c.expect(got == FAIL and why == 9, (got == FAIL, why))
    again = open_path(c, "cdrom:TINY.TXT;1")
    c.expect(again == fd, again)


@case("cdfiles", "files: a device name ending in hex digits cannot be opened")
def hex_names(c):
    """"The device number is the run of hex digits, either case, that ends the text before the colon [...]. A device whose own name ends in 0-9 or
    a-f therefore cannot be opened (errno 13h)." """
    for name in ("cc", "z9"):
        d = Driver(c, name, 0x10)
        call(c, 0xb0, 0x47, d.block)
        fd = open_path(c, name + ":x")
        why = errno(c)
        c.expect(fd == FAIL and why == 0x13 and not d.calls("open"), (fd == FAIL, why))
    d = Driver(c, "zz", 0x10)
    call(c, 0xb0, 0x47, d.block)
    fd = open_path(c, "zz1F:x")
    c.expect(2 <= fd < 16 and d.seen("open", 6)[5] == 0x1f, (fd, d.seen("open", 6)[5]))


@case("cdfiles", "files: lseek from the start, from here and from the end")
def seek(c):
    """"types 0 and 1 set the position to any value, past the end and negative ones included, with no error. Type 2 changes nothing and
    returns the current position. Any other type returns -1, errno 16h." """
    fd = open_file(c, "TINY.TXT")
    for args, want in (((0x12345, 0), 0x12345), ((0xfffff000, 1), 0x11345), ((FAIL - 7, 0), FAIL - 7), ((100, 0), 100), ((8, 2), 100),
                       ((0, 1), 100)):
        got = call(c, 0xb0, 0x33, fd, *args)
        c.expect(got == want, (args, hex(got)))
    got = call(c, 0xb0, 0x33, fd, 0, 3)
    c.expect(got == FAIL and errno(c) == 0x16, got)


@case("cdfiles", "files: a read returns what is left of the file")
def short_read(c):
    """"read from a disc file needs a position and a length that are both multiples of 800h, else -1 with errno 16h and the position
    unmoved. It returns the smaller of the length and what is left of the file. At or past the end it returns -1, errno 16h." "A request
    of 1000h on the same file also returns 4 and fills 1000h bytes." """
    image, found = disc(c.region)
    lba = found[b"TINY.TXT"][0]
    fd = open_file(c, "TINY.TXT")
    dst = c.m.alloc(2 * SECTOR)
    got = call(c, 0xb0, 0x34, fd, dst, SECTOR)
    c.expect(got == 4 and c.m.read(dst, SECTOR) == user(image, lba) and call(c, 0xb0, 0x33, fd, 0, 1) == 4, got)
    got = call(c, 0xb0, 0x34, fd, dst, SECTOR)
    c.expect(got == FAIL and errno(c) == 0x16, got)
    call(c, 0xb0, 0x33, fd, 0, 0)
    c.m.write(dst, bytes(2 * SECTOR))
    got = call(c, 0xb0, 0x34, fd, dst, 2 * SECTOR)
    c.expect(got == 4 and c.m.read(dst, 2 * SECTOR) == user(image, lba) + user(image, lba + 1), got)
    call(c, 0xb0, 0x33, fd, 0, 0)
    got = call(c, 0xb0, 0x34, fd, dst, 0x400)
    c.expect(got == FAIL and errno(c) == 0x16 and call(c, 0xb0, 0x33, fd, 0, 1) == 0, got)
    call(c, 0xb0, 0x33, fd, 2 * SECTOR, 0)
    got = call(c, 0xb0, 0x34, fd, dst, SECTOR)
    c.expect(got == FAIL and errno(c) == 0x16, got)


@case("cdfiles", "files: a read of nothing never returns")
def empty_read(c):
    """"A length of 0 never returns." """
    fd = open_file(c, "TINY.TXT")
    c.expect(stuck(c, 0xb0, 0x34, fd, c.m.alloc(SECTOR), 0))


@case("cdfiles", "files: what else a disc file answers", (0xa0, 0x05), (0xb0, 0x37), (0xb0, 0x41), (0xb0, 0x44), (0xb0, 0x45),
      (0xb0, 0x46))
def others(c):
    """"write returns 0, ioctl returns 1, isatty 0; erase, undelete, rename and format on cdrom: return 1 and do nothing." """
    fd = open_file(c, "TINY.TXT")
    got = call(c, 0xb0, 0x35, fd, c.m.data(bytes(SECTOR)), SECTOR)
    c.expect(got == 0, got)
    got = call(c, 0xb0, 0x37, fd, 0, 0)
    c.expect(got == 1, got)
    got = call(c, 0xb0, 0x39, fd)
    c.expect(got == 0, got)
    call(c, 0xb0, 0x36, fd)
    name = c.m.cstr("cdrom:TINY.TXT;1")
    for number, args in ((0x45, (name,)), (0x46, (name,)), (0x44, (name, c.m.cstr("cdrom:OTHER.TXT;1"))),
                         (0x41, (c.m.cstr("cdrom:"),))):
        got = call(c, 0xb0, number, *args)
        c.expect(got == 1, (hex(number), got))
    c.expect(2 <= open_file(c, "TINY.TXT") < 16)


@case("cdfiles", "files: a handle that is not open")
def bad_handle(c):
    """"A handle that is closed or never opened, 15 and 16 included, gives -1 with errno 9, for read and for close. A successful close
    returns the handle." """
    fd = open_file(c, "TINY.TXT")
    got = call(c, 0xb0, 0x36, fd)
    c.expect(got == fd, got)
    dst = c.m.alloc(SECTOR)
    for handle in (fd, 15, 16):
        got = call(c, 0xb0, 0x34, handle, dst, SECTOR)
        c.expect(got == FAIL and errno(c) == 9, (handle, got))
        got = call(c, 0xb0, 0x36, handle)
        c.expect(got == FAIL and errno(c) == 9, (handle, got))


def listed(c, pattern: str, limit: int = 32):
    """[(name, attribute, size, sector)] of a firstfile and the nextfiles after it."""
    entry = c.m.alloc(64)
    c.m.write(entry, b"\xff" * 64)
    out, got = [], call(c, 0xb0, 0x42, c.m.cstr(pattern), entry)
    while got == entry and len(out) < limit:
        out.append((c.m.string(entry, 20), c.m.u32(entry + 0x14), c.m.u32(entry + 0x18), c.m.u32(entry + 0x20)))
        got = call(c, 0xb0, 0x43, entry)
    return out


@case("cdfiles", "files: firstfile lists a directory from the parent's record on", (0xb0, 0x42), (0xb0, 0x43))
def listing(c):
    """"go through a directory's records in disc order, leaving out the first (the directory itself). So the first name a * pattern
    returns is the parent's record, a name of the single byte 01h, in the root too. File names keep their ;1; directories are listed. The
    entry holds the name, 0 for the attribute, the size at +18h and the first sector at +20h." """
    _, found = disc(c.region)
    got = listed(c, "cdrom:*")
    names = [e[0] for e in got]
    c.expect(names[:1] == [b"\x01"] and b"DIR1" in names, names[:3])
    for name, (lba, size) in sorted(found.items()):
        if name == b"DIR1":
            continue
        c.expect((name + b";1", 0, size, lba) in got, name)


@case("cdfiles", "files: a pattern covers the whole name")
def patterns(c):
    """"A pattern must cover the whole name, ;1 included: DATA.BIN finds nothing where DATA.BIN;1 is, DATA* finds it, a lower-case
    pattern matches. ? also matches the end of a name (?? finds the 01h record). A failed firstfile on cdrom: returns 0 and leaves errno
    as it was." """
    for pattern, want in (("cdrom:DATA.BIN", []), ("cdrom:DATA*", [b"DATA.BIN;1"]), ("cdrom:data.bin;1", [b"DATA.BIN;1"]),
                          ("cdrom:??", [b"\x01"])):
        got = [e[0] for e in listed(c, pattern)]
        c.expect(got == want, (pattern, got))
    call(c, 0xb0, 0x34, 15, 0, 0)                                             # errno is now 9
    got = call(c, 0xb0, 0x42, c.m.cstr("cdrom:NOTHERE*"), c.m.alloc(64))
    c.expect(got == 0 and errno(c) == 9, got)


# ---- a program's own device ----
SLOTS = ("name", "flags", "sector", "description", "init", "open", "in_out", "close", "ioctl", "read", "write", "erase", "undelete",
         "firstfile", "nextfile", "format", "cd", "rename", "remove", "testdevice")


class Driver:
    """A device whose functions each note their arguments (and, where told, fields of the file block) and return a chosen word."""

    def __init__(self, c, name: str, flags: int):
        self.c, self.log = c, {}
        words = {"name": c.m.cstr(name), "flags": flags, "sector": 1, "description": c.m.cstr("x")}
        for slot in SLOTS[4:]:
            self.log[slot] = c.m.data(bytes(32))
            body = [mips.li("t0", self.log[slot]), mips.sw("a0", 0, "t0"), mips.sw("a1", 4, "t0"), mips.sw("a2", 8, "t0")]
            if slot in ("open", "in_out"):
                body += [mips.lw("t1", 8, "a0"), mips.NOP, mips.sw("t1", 12, "t0"), mips.lw("t1", 12, "a0"), mips.NOP,
                         mips.sw("t1", 16, "t0"), mips.lw("t1", 4, "a0"), mips.NOP, mips.sw("t1", 20, "t0")]
            if slot == "open":
                body += [mips.li("t1", 0x1c), mips.sw("t1", 0x18, "a0")]
            body += [mips.lw("v0", 24, "t0"), mips.lw("t1", 28, "t0"), mips.NOP, mips.addiu("t1", "t1", 1), mips.sw("t1", 28, "t0"),
                     mips.jr("ra"), mips.NOP]
            words[slot] = c.m.stub(*body)
        self.block = c.m.data(b"".join(words[s].to_bytes(4, "little") for s in SLOTS))

    def answer(self, slot: str, value: int) -> None:
        self.c.m.put32(self.log[slot] + 24, value)

    def seen(self, slot: str, n: int = 3):
        return tuple(self.c.m.u32(self.log[slot] + 4 * i) for i in range(n))

    def calls(self, slot: str) -> int:
        return self.c.m.u32(self.log[slot] + 28)


@case("cdfiles", "files: a program's device is added and removed", (0xb0, 0x47), (0xb0, 0x48))
def add_remove(c):
    """"the 50h-byte block is copied into the first free slot and its init function called; returns 1, or 0 when the 10 slots are full. A
    second device of the same name is accepted. DelDrv(name) (B0:48) calls the device's remove function, frees the slot and returns 1; 0
    when no device has the name." """
    d = Driver(c, "zz", 0x10)
    got = call(c, 0xb0, 0x47, d.block)
    c.expect(got == 1 and d.calls("init") == 1 and c.m.u32(c.m.u32(0x80000150) + 0x50 * 3 + 4) == 0x10, got)
    answers = [call(c, 0xb0, 0x47, d.block) for _ in range(7)]
    c.expect(answers == [1, 1, 1, 1, 1, 1, 0], answers)
    name = c.m.cstr("zz")
    got = call(c, 0xb0, 0x48, name)
    c.expect(got == 1 and d.calls("remove") == 1, got)
    for _ in range(6):
        call(c, 0xb0, 0x48, name)
    got = call(c, 0xb0, 0x48, name)
    c.expect(got == 0, got)


@case("cdfiles", "files: what a driver is given and what the calls make of its answers", (0xb0, 0x32), (0xb0, 0x40), (0xb0, 0x59))
def driver(c):
    """"open(fcb, rest, mode), where rest is the text after the device name, its number and the colon, and the number is in FCB +4 [...]
    other devices as read(fcb, buf, length) and write(fcb, buf, length). ioctl(fcb, cmd, arg); close(fcb); isatty calls nothing and
    returns flags bit 1; lseek calls nothing." "read, write, firstfile and nextfile pass it on; close returns the handle for 0, else -1;
    erase, undelete, rename, format, cd and testdevice return 1 for 0, else 0; ioctl returns 0 for -1 and 1 for 0 or 5." """
    d = Driver(c, "zz", 0x10)
    call(c, 0xb0, 0x47, d.block)
    fd = open_path(c, "zz3:abc", 5)
    fcb, rest, mode = d.seen("open")
    c.expect(2 <= fd < 16 and c.m.string(rest, 8) == b"abc" and mode == 5 and d.seen("open", 6)[5] == 3, (fd, mode))
    for slot, number, args in (("read", 0x34, (0x1234, 7)), ("write", 0x35, (0x1238, 9))):
        d.answer(slot, 41)
        got = call(c, 0xb0, number, fd, *args)
        c.expect(got == 41 and d.seen(slot) == (fcb,) + args, (slot, got))
    for answer, want in ((0, 1), (5, 1), (FAIL, 0)):
        d.answer("ioctl", answer)
        got = call(c, 0xb0, 0x37, fd, 7, 9)
        c.expect(got == want and d.seen("ioctl") == (fcb, 7, 9), (answer, got))
    got = call(c, 0xb0, 0x39, fd)
    c.expect(got == 0, got)
    got = call(c, 0xb0, 0x33, fd, 6, 0)
    c.expect(got == 6, got)
    for answer in (1, 0):                                  # one handle per answer: the call frees it either way
        if not answer:
            fd = open_path(c, "zz3:abc", 5)
            fcb = d.seen("open")[0]
        d.answer("close", answer)
        got = call(c, 0xb0, 0x36, fd)
        c.expect(got == (FAIL if answer else fd) and d.seen("close", 1) == (fcb,), (answer, got))
        if answer:                                         # refused, and free all the same
            d.answer("close", 0)
            closes = d.calls("close")
            got = call(c, 0xb0, 0x36, fd)
            why = errno(c)
            c.expect(got == FAIL and why == 9 and d.calls("close") == closes, (got == FAIL, why))
    name, other = c.m.cstr("zz:x"), c.m.cstr("zz:y")
    for slot, number, args in (("erase", 0x45, (name,)), ("undelete", 0x46, (name,)), ("rename", 0x44, (name, other)),
                               ("format", 0x41, (name,)), ("cd", 0x40, (name,)), ("testdevice", 0x59, (name,))):
        for answer, want in ((0, 1), (1, 0)):
            d.answer(slot, answer)
            got = call(c, 0xb0, number, *args)
            c.expect(got == want, (slot, answer, got))
    for slot, number, args in (("firstfile", 0x42, (name, 0x55)), ("nextfile", 0x43, (0x66,))):
        d.answer(slot, 0x1230)
        got = call(c, 0xb0, number, *args)
        c.expect(got == 0x1230, (slot, got))
    d.answer("open", 1)
    got = open_path(c, "zz:abc")
    c.expect(got == FAIL and errno(c) == 0x1c, got)


@case("cdfiles", "files: a character device reads and writes through in_out")
def character(c):
    """"A character device (flags bit 0) gets reads and writes as in_out(fcb, 1 or 2, length), the buffer in FCB +8 and the length in
    +0Ch" and "isatty [...] returns flags bit 1." """
    d = Driver(c, "tz", 3)                      # a name ending in a hex digit cannot be opened (10.4)
    call(c, 0xb0, 0x47, d.block)
    fd = open_path(c, "tz:", 3)
    for number, kind, buffer, length in ((0x34, 1, 0x1230, 6), (0x35, 2, 0x1240, 8)):
        d.answer("in_out", 40 + kind)
        got = call(c, 0xb0, number, fd, buffer, length)
        seen = d.seen("in_out", 5)
        c.expect(got == 40 + kind and seen[1:] == (kind, length, buffer, length), (number, got))
    got = call(c, 0xb0, 0x39, fd)
    c.expect(got == 1 and d.calls("read") == 0 and d.calls("write") == 0, got)
