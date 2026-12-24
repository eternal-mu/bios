# SPDX-License-Identifier: MPL-2.0
"""Memory card events, errors and entries: one check a behaviour. What it judges heads each check.
Every event is counted by a callback of its own (a few instructions in scratch memory), so nothing depends on catching one by polling."""
from __future__ import annotations

from . import framework as fw
from .cases_card import (BLOCK, CARD_SIZE, FAIL, FRAME, NEW, READ, WRITE, call, checksum, create, errno, file_name, files, frame, path, start)
from .cases_kernel import CALLBACK, enable, open_event
from .cases_system import B, C
from .host import mips

CASES, case = fw.collector()

HARDWARE, SOFTWARE = 0xf0000011, 0xf4000001
DONE, TIMEOUT, CHANGED, FAILED = 4, 0x100, 0x2000, 0x8000
SPECS = (DONE, TIMEOUT, CHANGED, FAILED)
ASYNC = 0x8000
EMPTY = 0x10                            # the port of slot 2, which has no card


def counter(c, cls, spec, note: int = 0, opened=None) -> int:
    """A word that counts this event's deliveries. note: a word whose value is copied beside it (at +4) on each delivery. opened: a list
    that gets the event, for a check that has to close it."""
    word = c.m.alloc(8)
    body = [mips.li("t0", word), mips.lw("t1", 0, "t0"), mips.NOP, mips.addiu("t1", "t1", 1), mips.sw("t1", 0, "t0")]
    if note:
        body += [mips.li("t2", note), mips.lw("t1", 0, "t2"), mips.NOP, mips.sw("t1", 4, "t0")]
    stub = c.m.stub(*body, mips.jr("ra"), mips.NOP)
    event = open_event(c, cls, spec, CALLBACK, stub)
    enable(c, event)
    if opened is not None:
        opened.append(event)
    return word


def counts(c, words):
    return tuple(c.m.u32(w) for w in words)


def classes(c):
    """{(class, spec): counter} for both card classes and all four answers."""
    return {(cls, spec): counter(c, cls, spec) for cls in (HARDWARE, SOFTWARE) for spec in SPECS}


def fired(c, table) -> dict:
    return {key: c.m.u32(word) for key, word in table.items() if c.m.u32(word)}


def cleared(c, table) -> None:
    for word in table.values():
        c.m.put32(word, 0)


def raw_start(c):
    """InitCARD2 and StartCARD2 only: nothing reads or writes the card, so its "new" flag stays up."""
    c.m.interrupts_on()
    call(c, 0xb0, 0x4a, 0)
    call(c, 0xb0, 0x4b)


def mark_written(c, port: int = 0):
    """A sector written by the program: the card's own flag comes down (sector 3Fh, the documented test sector)."""
    call(c, 0xb0, 0x50)
    call(c, 0xb0, 0x4e, port, 0x3f, c.m.data(bytes(FRAME)))
    call(c, 0xb0, 0x5d, port >> 4)


# ---- 10.2 ----
@case("card", "10.2: InitCARD2 0 then 1, StartCARD2 1, StopCARD2 1", (0xb0, 0x4a), (0xb0, 0x4b), (0xb0, 0x4c))
def setup_returns(c):
    """"InitCARD2(pad): 0 the first time after hand-off, 1 on every later call"; "StartCARD2(): 1, each time"; "StopCARD2(): 1, also when the card
    was never started"."""
    for want in (0, 1, 1):
        got = call(c, 0xb0, 0x4a, 0)
        c.expect(got == want, got)
    for number in (0x4c, 0x4b, 0x4b, 0x4c, 0x4c):
        got = call(c, 0xb0, number)
        c.expect(got == 1, got)


@case("card", "10.2: _bu_init 0, _card_auto the flag it replaces", (0xa0, 0xad), (0xa0, 0x55), (0xa0, 0x70))
def auto_returns(c):
    """"_bu_init(): 0"; "_card_auto(flag): the flag it replaces, any value as it was given; 0 at hand-off"."""
    previous = 0
    for flag in (5, 0xdeadbeef, 1, 0, 0):
        got = call(c, 0xa0, 0xad, flag)
        c.expect(got == previous, got)
        previous = flag
    start(c)
    for number in (0x55, 0x70):
        got = call(c, 0xa0, number)
        c.expect(got == 0, got)


@case("card", "10.2: the card start and stop do what the pads' do", (0xb0, 0x4b), (0xb0, 0x4c), (0xc0, 0x0a))
def card_setup_state(c):
    """"StartCARD2 and StopCARD2 do to interrupts, I_MASK, the chain of priority 2 and the vertical blank's ChangeClearRCnt flag what StartPAD2
    and StopPAD2 do"."""
    from .cases_pads import chain_length, irq_state
    before = chain_length(c, 2)
    call(c, 0xb0, 0x4a, 0)
    call(c, 0xb0, 0x4b)
    c.expect(irq_state(c) == (True, True))
    c.expect(chain_length(c, 2) == before + 1)
    old = C(c, 0x0a, 3, 0)
    c.expect(old == 0, old)
    call(c, 0xb0, 0x4b)
    c.expect(chain_length(c, 2) == before + 1)
    c.m.syscall(1)
    call(c, 0xb0, 0x4c)
    c.expect(irq_state(c) == (True, True))
    c.expect(chain_length(c, 2) == before)
    old = C(c, 0x0a, 3, 1)
    c.expect(old == 1, old)


# ---- 10.3: _card_info and _card_load ----
def _answers(c, number, port, want, table):
    """One call: it returns 1 and exactly the events in `want` follow."""
    cleared(c, table)
    got = call(c, 0xa0, number, port)
    c.expect(got == 1, got)
    c.m.run(150)
    seen = fired(c, table)
    c.expect(seen.keys() == want, tuple(sorted(seen)))


def both(spec):
    return {(HARDWARE, spec), (SOFTWARE, spec)}


@case("card", "10.3: _card_info, _card_load: no card and a new card", (0xa0, 0xab), (0xa0, 0xac))
def answers_new(c):
    """"the same spec on both classes": none 100h; "put in since the last write (formatted or not)" 2000h."""
    table = classes(c)
    raw_start(c)
    for number in (0xab, 0xac):
        _answers(c, number, EMPTY, both(TIMEOUT), table)
        _answers(c, number, 0, both(CHANGED), table)


@case("card", "10.3: _card_info, _card_load: a formatted card", (0xa0, 0xab), (0xa0, 0xac))
def answers_good(c):
    """"formatted, flag cleared: 4, 4"."""
    table = classes(c)
    start(c)
    for number in (0xab, 0xac, 0xab, 0xac):
        _answers(c, number, 0, both(DONE), table)


@case("card", "10.3: _card_info, _card_load: an unformatted card", (0xa0, 0xab), (0xa0, 0xac))
def answers_unformatted(c):
    """"not formatted, flag cleared: 4; F4000001h,2000h (its sector reads still give F0000011h,4)"."""
    c.m.put_card(bytes(CARD_SIZE))
    table = classes(c)
    raw_start(c)
    mark_written(c)
    call(c, 0xa0, 0x70)                                                       # "not of an unformatted one"
    _answers(c, 0xab, 0, both(DONE), table)
    _answers(c, 0xac, 0, {(HARDWARE, DONE), (SOFTWARE, CHANGED)}, table)
    c.expect(c.m.card()[:2] != b"MC")


@case("card", "10.3: _card_load reads 36 sectors, then answers", (0xa0, 0xac))
def load_events(c):
    """"A _card_load of a good card gives F0000011h,4 for each of the 36 sectors 0-35 and F4000001h,4 once, before the last of them"."""
    start(c)
    hardware = counter(c, HARDWARE, DONE)
    software = counter(c, SOFTWARE, DONE, note=hardware)
    for _ in range(2):
        c.m.put32(hardware, 0)
        c.m.put32(software, 0, 0)
        call(c, 0xa0, 0xac, 0)
        c.m.run(200)
        c.expect(counts(c, (hardware, software)) == (36, 1), counts(c, (hardware, software)))
        c.expect(c.m.u32(software + 4) == 35, c.m.u32(software + 4))


# ---- 10.3: synchronous calls ----
SOME = -1                               # at least one delivery


@case("card", "10.3: what synchronous calls deliver", (0xb0, 0x32), (0xb0, 0x34), (0xb0, 0x35))
def sync_events(c):
    """"A program can rely on at least one of each where the table has one; more exact counts than read and write are not asked of a BIOS.
    Nothing is delivered on the class of the handle's number (0-Fh), and close, lseek and nextfile deliver nothing". read of n sectors: n and
    none; write of n sectors: n + 1 and one."""
    start(c)
    hardware, software = counter(c, HARDWARE, DONE), counter(c, SOFTWARE, DONE)
    handle = [counter(c, fd, DONE) for fd in (2, 3)]
    name, other = file_name(c), file_name(c)

    def after(number, *args, hard=0, soft=0):
        c.m.put32(hardware, 0)
        c.m.put32(software, 0)
        got = call(c, 0xb0, number, *args)
        seen = counts(c, (hardware, software))
        c.expect(all(n >= 1 if want == SOME else n == want for n, want in zip(seen, (hard, soft))))
        return got

    fd = after(0x32, path(c, name), NEW | 1 << 16 | WRITE, hard=SOME, soft=SOME)
    after(0x36, fd)
    fd = after(0x32, path(c, name), READ | WRITE, hard=SOME)
    buf = c.m.alloc(3 * FRAME)
    after(0x35, fd, buf, 3 * FRAME, hard=4, soft=1)
    after(0x33, fd, 0, 0)
    after(0x34, fd, buf, 2 * FRAME, hard=2)
    after(0x36, fd)
    entry = c.m.alloc(64)
    after(0x42, path(c, b"*"), entry, hard=SOME)
    after(0x43, entry)
    after(0x32, path(c, other), READ, hard=SOME)                              # a missing file
    after(0x45, path(c, name), hard=SOME, soft=SOME)
    after(0x46, path(c, name), hard=SOME, soft=SOME)
    after(0x44, path(c, name), path(c, other), hard=SOME, soft=SOME)
    after(0x41, path(c, b""), hard=SOME)
    c.expect(counts(c, handle) == (0, 0))


@case("card", "10.3: no card, or an unformatted one", (0xb0, 0x32), (0xb0, 0x41), (0xb0, 0x42), (0xb0, 0x45))
def no_card(c):
    """"open (read, or create): -1, 10h; firstfile2: 0, unchanged; erase, rename, undelete: 0, 10h; format, no card: 1, although every sector fails
    (F0000011h,100h 36 times), unchanged; format, unformatted card: 1; the card is then formatted and usable"."""
    start(c)
    opened = []
    failed = counter(c, HARDWARE, TIMEOUT, opened=opened)

    def on(slot: bytes, name: bytes):
        return c.m.cstr(slot + name)

    def table(slot):
        name, to = file_name(c), file_name(c)
        for flags in (READ, NEW | 1 << 16 | WRITE):
            got = call(c, 0xb0, 0x32, on(slot, name), flags)
            number = errno(c)
            c.expect(got == FAIL and number == 0x10, (got == FAIL, number))
        call(c, 0xb0, 0x32, c.m.cstr(b"nosuch:x"), READ)                       # leaves errno 13h
        got = call(c, 0xb0, 0x42, on(slot, b"*"), c.m.alloc(64))
        number = errno(c)
        c.expect(got == 0 and number == 0x13, (got, number))
        for call_number, args in ((0x45, ()), (0x46, ()), (0x44, (on(slot, to),))):
            call(c, 0xb0, 0x32, c.m.cstr(b"nosuch:x"), READ)
            got = call(c, 0xb0, call_number, on(slot, name), *args)
            number = errno(c)
            c.expect(got == 0 and number == 0x10, (got, number))

    table(b"bu10:")
    c.m.put32(failed, 0)
    call(c, 0xb0, 0x32, c.m.cstr(b"nosuch:x"), READ)
    got = call(c, 0xb0, 0x41, c.m.cstr(b"bu10:"))
    number = errno(c)
    c.expect(got == 1 and number == 0x13, (got, number))
    c.expect(c.m.u32(failed) == 36, c.m.u32(failed))
    B(c, 0x09, opened[0])                                                     # its callback lives in the scratch memory wiped next
    c.m.reset_scratch()

    c.m.put_card(bytes(CARD_SIZE))
    call(c, 0xa0, 0x70)
    table(b"bu00:")
    c.expect(c.m.card() == bytes(CARD_SIZE))                                   # none of those wrote a thing
    got = call(c, 0xb0, 0x41, path(c, b""))
    c.expect(got == 1, got)
    name = file_name(c)
    c.expect(create(c, name) != FAIL and name in files(c.m.card()))


@case("card", "10.3: _card_auto(1) formats at the first open or firstfile2", (0xa0, 0xad))
def auto_format(c):
    """"With _card_auto(1) an unformatted card is formatted by the first open or firstfile2, which then succeeds as on an empty card"."""
    for first in ("open", "firstfile2"):
        c.m.restore()
        start(c)
        c.m.put_card(bytes(CARD_SIZE))
        call(c, 0xa0, 0x70)
        call(c, 0xa0, 0xad, 1)
        if first == "open":
            fd = call(c, 0xb0, 0x32, path(c, file_name(c)), NEW | 1 << 16 | WRITE)
            c.expect(fd < 16 and c.m.card()[:2] == b"MC")
        else:
            got = call(c, 0xb0, 0x42, path(c, b"*"), c.m.alloc(64))
            c.expect(got == 0 and c.m.card()[:2] == b"MC")


# ---- 10.3: a handle opened with bit 15 ----
def async_file(c, sectors: int = 4):
    start(c)
    name = file_name(c)
    create(c, name)
    fd = call(c, 0xb0, 0x32, path(c, name), READ | WRITE)
    data = bytes(c.rng.getrandbits(8) for _ in range(sectors * FRAME))
    call(c, 0xb0, 0x35, fd, c.m.data(data), len(data))
    call(c, 0xb0, 0x36, fd)
    fd = call(c, 0xb0, 0x32, path(c, name), ASYNC | READ | WRITE)
    return name, fd, data


def position(c, fd):
    return call(c, 0xb0, 0x33, fd, 0, 1)


@case("card", "10.3: asynchronous read and write: events and position", (0xb0, 0x34), (0xb0, 0x35))
def async_transfer(c):
    """"accepted: returns 0; on success (class = the handle, event 4), F4000001h,4, and F0000011h,4 a sector, plus one more for a write";
    "After an asynchronous read of n
    sectors the file position has moved by n - 1 sectors; after a write of n, by n"."""
    name, fd, data = async_file(c)
    hardware, software, handle = counter(c, HARDWARE, DONE), counter(c, SOFTWARE, DONE), counter(c, fd, DONE)
    dst = c.m.alloc(len(data))
    for number, buf, n, moved in ((0x34, dst, 3, 2), (0x35, c.m.data(data), 2, 2), (0x34, dst, 1, 0)):
        call(c, 0xb0, 0x33, fd, 0, 0)
        for word in (hardware, software, handle):
            c.m.put32(word, 0)
        got = call(c, 0xb0, number, fd, buf, n * FRAME)
        c.expect(got == 0, got)
        c.m.run(60)
        c.expect(counts(c, (handle, software, hardware)) == (1, 1, n + (number == 0x35)), counts(c, (handle, software, hardware)))
        at = position(c, fd)
        c.expect(at == moved * FRAME, at)
    c.expect(c.m.read(dst, 3 * FRAME) == data[:3 * FRAME])


@case("card", "10.3: asynchronous refusals", (0xb0, 0x34), (0xb0, 0x35))
def async_refused(c):
    """"a second request while one runs: -1, errno 10h; the first completes"; "position not a multiple of 80h, or at or past the file's end: -1,
    errno 16h, none"; "length under 80h: 0, F4000001h,4 only"."""
    name, fd, data = async_file(c, 8)
    hardware, software, handle = counter(c, HARDWARE, DONE), counter(c, SOFTWARE, DONE), counter(c, fd, DONE)
    dst, again = c.m.alloc(8 * FRAME), c.m.alloc(FRAME)

    def zero():
        for word in (hardware, software, handle):
            c.m.put32(word, 0)

    call(c, 0xb0, 0x33, fd, 0, 0)
    zero()
    first = call(c, 0xb0, 0x34, fd, dst, 8 * FRAME)
    second = call(c, 0xb0, 0x34, fd, again, FRAME)
    number = errno(c)
    c.expect(first == 0 and second == FAIL and number == 0x10, (first, second == FAIL, number))
    c.m.run(60)
    c.expect(counts(c, (handle, hardware)) == (1, 8) and c.m.read(dst, 8 * FRAME) == data, counts(c, (handle, hardware)))
    c.expect(c.m.read(again, FRAME) == bytes(FRAME))
    for where in (3, BLOCK):
        call(c, 0xb0, 0x33, fd, where, 0)
        zero()
        got = call(c, 0xb0, 0x34, fd, dst, FRAME)
        number = errno(c)
        c.m.run(8)
        c.expect(got == FAIL and number == 0x16 and counts(c, (handle, software, hardware)) == (0, 0, 0), (got == FAIL, number))
    call(c, 0xb0, 0x33, fd, 0, 0)
    for number in (0x34, 0x35):
        zero()
        got = call(c, 0xb0, number, fd, dst, 0x40)
        c.m.run(8)
        c.expect(got == 0 and counts(c, (handle, software, hardware)) == (0, 1, 0), (got, counts(c, (handle, software, hardware))))


@case("card", "10.3: an asynchronous transfer that fails", (0xb0, 0x34))
def async_fails(c):
    """"the transfer fails: returns 0; F4000001h and F0000011h with 100h or 2000h; nothing on the handle's class. The next request is
    accepted". The failure: the kernel's RAM with the handle open, and the card as it then was, put back into the machine as it came up, whose
    card is flagged new again."""
    name, fd, data = async_file(c)
    kernel, card = c.m.read(0x80000000, 0x10000), c.m.card()
    c.m.restore()
    raw_start(c)
    c.m.write(0x80000000, kernel)
    c.m.put_card(card)
    table = classes(c)
    handle = counter(c, fd, DONE)
    dst = c.m.alloc(2 * FRAME)
    for _ in range(2):
        cleared(c, table)
        got = call(c, 0xb0, 0x34, fd, dst, 2 * FRAME)
        c.expect(got == 0, got)
        c.m.run(30)
        seen = set(fired(c, table))
        c.expect(seen == both(CHANGED) and not c.m.u32(handle), tuple(sorted(seen)))


@case("card", "10.3: a synchronous read of no whole sector", (0xb0, 0x34))
def short_read(c):
    """"A synchronous read of fewer than 80h bytes returns 0; of 200 bytes it moves one sector and returns 0"."""
    start(c)
    name = file_name(c)
    create(c, name)
    fd = call(c, 0xb0, 0x32, path(c, name), READ)
    for length, moved in ((1, 0), (0x7f, 0), (200, 1)):
        call(c, 0xb0, 0x33, fd, 0, 0)
        got = call(c, 0xb0, 0x34, fd, c.m.alloc(0x100), length)
        at = position(c, fd)
        c.expect(got == 0 and at == moved * FRAME, (got, at))


@case("card", "10.3: a synchronous write of no whole sector", (0xb0, 0x35))
def short_write(c):
    """"A synchronous write of fewer than 80h bytes returns 0, writes nothing, leaves the position and delivers no event; of 101h, 17Fh or 200
    bytes it writes the whole sectors (2, 2, 1), moves the position by them, delivers the events of a write of that many and returns 0. Neither
    write changes errno." """
    start(c)
    name = file_name(c)
    create(c, name)
    fd = call(c, 0xb0, 0x32, path(c, name), READ | WRITE)
    at = files(c.m.card())[name][1][0] * BLOCK
    hardware, software = counter(c, HARDWARE, DONE), counter(c, SOFTWARE, DONE)
    for length, moved in ((1, 0), (0x40, 0), (0x7f, 0), (0x101, 2), (0x17f, 2), (200, 1)):
        call(c, 0xb0, 0x33, fd, 0, 0)
        data = bytes(c.rng.getrandbits(8) for _ in range(0x180))
        source = c.m.data(data)
        before = c.m.card()
        c.m.put32(hardware, 0)
        c.m.put32(software, 0)
        call(c, 0xb0, 0x32, c.m.cstr(b"nosuch:x"), READ)                       # leaves errno 13h
        got = call(c, 0xb0, 0x35, fd, source, length)
        why = errno(c)
        seen = counts(c, (hardware, software))
        where = position(c, fd)
        c.expect(got == 0 and why == 0x13 and where == moved * FRAME, (got, why, where))
        c.expect(seen == ((moved + 1, 1) if moved else (0, 0)), seen)
        wrote = moved * FRAME
        want = before[:at] + data[:wrote] + before[at + wrote:]
        c.expect(c.m.card() == want)


# ---- 10.3: entries, callbacks, sector calls ----
@case("card", "10.3: a directory entry's words", (0xb0, 0x42))
def entry_words(c):
    """"firstfile2 and nextfile write the name and its NUL, the attribute word at +14h (50h), the size at +18h and the first sector at +20h. The words
    at +1Ch and +24h are left as they were"."""
    start(c)
    name = file_name(c)
    create(c, name)
    entry = c.m.alloc(40)
    c.m.write(entry, b"\xa5" * 40)
    call(c, 0xb0, 0x42, path(c, b"*"), entry)
    got = c.m.read(entry, 40)
    c.expect(got[:len(name) + 1] == name + b"\0")
    c.expect([int.from_bytes(got[at:at + 4], "little") for at in (0x14, 0x18, 0x20)] == [0x50, BLOCK, 0x40])
    c.expect(got[0x1c:0x20] == b"\xa5" * 4 and got[0x24:0x28] == b"\xa5" * 4)


@case("card", "10.3: _card_chan inside a completion callback", (0xb0, 0x58))
def channel(c):
    """"Inside a completion callback _card_chan() returns the port of the command that completed: 0 for slot 1, 10h for slot 2"."""
    start(c)
    word = c.m.alloc(4)
    ask = c.m.alloc(4)
    stub = c.m.stub(mips.addiu("sp", "sp", -24), mips.sw("ra", 20, "sp"), mips.addiu("t1", "zero", 0x58), mips.addiu("t2", "zero", 0xb0),
                    mips.jalr("t2"), mips.NOP, mips.li("t0", word), mips.sw("v0", 0, "t0"), mips.lw("ra", 20, "sp"), mips.NOP,
                    mips.jr("ra"), mips.addiu("sp", "sp", 24))
    for spec in (DONE, TIMEOUT):
        enable(c, open_event(c, SOFTWARE, spec, CALLBACK, stub))
    for port in (EMPTY, 0, EMPTY):
        c.m.put32(word, 0xffffffff)
        call(c, 0xa0, 0xab, port)
        c.m.run(8)
        c.expect(c.m.u32(word) == port, c.m.u32(word))


@case("card", "10.3: _card_wait and _card_status after each end", (0xb0, 0x5c), (0xb0, 0x5d))
def wait_values(c):
    """"_card_wait gives 1 after success or a changed card, 11h after no card"."""
    raw_start(c)
    for port, want in ((0, 1), (EMPTY, 0x11)):                                # slot 1 holds a new card: the read is refused
        got = call(c, 0xb0, 0x4f, port, 0, c.m.alloc(FRAME))
        c.expect(got == 1, got)
        got = call(c, 0xb0, 0x5d, port >> 4), call(c, 0xb0, 0x5c, port >> 4)
        c.expect(got == (want, want), got)


@case("card", "10.3: _new_card lets exactly one request through", (0xb0, 0x50))
def new_card_once(c):
    """"On a card flagged new, a sector call fails with 2000h. _new_card lets exactly the next request through ...; the one after fails again until a
    write has cleared the flag"."""
    table = classes(c)
    raw_start(c)
    for allowed, want in ((False, CHANGED), (True, DONE), (False, CHANGED)):
        cleared(c, table)
        if allowed:
            call(c, 0xb0, 0x50)
        got = call(c, 0xb0, 0x4f, 0, 1, c.m.alloc(FRAME))
        c.expect(got == 1, got)
        c.m.run(8)
        c.expect(set(fired(c, table)) == {(HARDWARE, want)}, tuple(sorted(fired(c, table))))


@case("card", "10.3: _card_write_test writes a good frame", (0xa0, 0xaf))
def write_test(c):
    """"_card_write_test(port) (A0:AF) returns 1 once the request is taken and then, within a few frames, writes sector 3Fh (an F0000011h,4
    when done), leaving a frame with a good checksum"."""
    for unformatted in (False, True):
        c.m.restore()
        if unformatted:
            c.m.put_card(bytes(CARD_SIZE))
        raw_start(c)
        done = counter(c, HARDWARE, DONE)
        card = bytearray(c.m.card())
        card[0x3f * FRAME:0x40 * FRAME] = b"\x5a" * 127 + b"\x99"            # a bad checksum
        c.m.put_card(bytes(card))
        got = call(c, 0xa0, 0xaf, 0)
        c.m.run(8)                                                            # "then, within a few frames, writes sector 3Fh"
        after = c.m.card()
        written = frame(after, 0x3f)
        c.expect(got == 1 and checksum(written) == written[127] and written != frame(bytes(card), 0x3f), got)
        c.expect(after[:0x3f * FRAME] == bytes(card[:0x3f * FRAME]) and after[BLOCK:] == bytes(card[BLOCK:]))
        c.expect(c.m.u32(done) == 1, c.m.u32(done))


@case("card", "10.3: AddMemCardDevice and _card_info_subfunc return 1", (0xa0, 0x97), (0xb0, 0x4d))
def device_returns(c):
    """"AddMemCardDevice (A0:97) and _card_info_subfunc (B0:4D) return 1"."""
    start(c)
    for table, number in ((0xa0, 0x97), (0xb0, 0x4d), (0xa0, 0x97)):
        got = call(c, table, number, 0)
        c.expect(got == 1, got)
