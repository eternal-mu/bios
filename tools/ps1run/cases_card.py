# SPDX-License-Identifier: MPL-2.0
"""Memory card files and sectors (psx-spx, "BIOS File Functions", "BIOS Memory Card Functions", "Memory Card Data Format"). What a call wrote is
read from the card itself, not from the kernel's copy of the directory."""
from __future__ import annotations

from . import framework as fw
from .cases_kernel import CALLBACK, enable, open_event, test_event
from .cases_system import A, B, C

CASES, case = fw.collector()

FRAME, BLOCK = 0x80, 0x2000
CARD_SIZE = 16 * BLOCK
NEW = 0x200
READ, WRITE = 1, 2
FAIL = 0xffffffff
SLOW = 1500                             # frames: the kernel moves about a sector a frame


def call(c, table, number, *args):
    return c.m.call(table, number, *args, limit=SLOW)


def checksum(frame: bytes) -> int:
    x = 0
    for b in frame[:127]:
        x ^= b
    return x


def frame(card: bytes, n: int) -> bytes:
    return card[n * FRAME:(n + 1) * FRAME]


def entries(card: bytes):
    """[(block, state, size, next, name)] for the fifteen directory frames."""
    out = []
    for n in range(1, 16):
        f = frame(card, n)
        out.append((n, int.from_bytes(f[0:4], "little"), int.from_bytes(f[4:8], "little"), int.from_bytes(f[8:10], "little"), f[10:31].split(b"\0")[0]))
    return out


def files(card: bytes):
    """{name: (size, [blocks])} of the files in use."""
    table = {e[0]: e for e in entries(card)}
    out = {}
    for block, state, size, following, name in table.values():
        if state != 0x51:
            continue
        chain = [block]
        while following != 0xffff and len(chain) < 16 and following + 1 in table:
            chain.append(following + 1)
            following = table[following + 1][3]
        out[name] = (size, chain)
    return out


def sums_hold(card: bytes) -> bool:
    return all(checksum(frame(card, n)) == frame(card, n)[127] for n in range(16))


def start(c):
    """What a program does before using the card: InitCARD2, StartCARD2, _bu_init."""
    c.m.interrupts_on()
    call(c, 0xb0, 0x4a, 0)
    call(c, 0xb0, 0x4b)
    call(c, 0xa0, 0x70)


def path(c, name: bytes) -> int:
    return c.m.cstr(b"bu00:" + name)


def file_name(c) -> bytes:
    return b"BESLUS-" + bytes(c.rng.choice(b"ABCDEFGHJK0123456789") for _ in range(8))


def create(c, name: bytes, blocks: int = 1) -> int:
    """A new file, closed again. The handle (or -1) is returned."""
    fd = call(c, 0xb0, 0x32, path(c, name), NEW | blocks << 16 | WRITE)
    if fd != FAIL:
        call(c, 0xb0, 0x36, fd)
    return fd


def errno(c) -> int:
    return call(c, 0xb0, 0x54)


@case("card", "format writes an empty directory", (0xb0, 0x41), (0xa0, 0x70), (0xb0, 0x4a), (0xb0, 0x4b))
def format_card(c):
    c.m.put_card(bytes(CARD_SIZE))
    start(c)
    got = call(c, 0xb0, 0x41, path(c, b""))
    c.expect(got == 1, got)
    card = c.m.card()
    c.expect(card[:2] == b"MC" and sums_hold(card))
    c.expect([e[1] for e in entries(card)] == [0xa0] * 15)
    c.expect(all(frame(card, 16 + n)[:4] == b"\xff" * 4 for n in range(20)))


@case("card", "open creates a file of the asked size", (0xa0, 0x00), (0xb0, 0x32), (0xa0, 0x55))
def open_new(c):
    start(c)
    call(c, 0xa0, 0x55)
    for i, blocks in enumerate((1, 3, 2)):
        c.m.reset_scratch()
        name = file_name(c)
        fd = call(c, 0xa0 if i % 2 else 0xb0, 0x00 if i % 2 else 0x32, path(c, name), NEW | blocks << 16 | WRITE)
        card = c.m.card()
        size, chain = files(card).get(name, (0, []))
        c.expect(fd < 16 and size == blocks * BLOCK and len(chain) == blocks and sums_hold(card), (fd < 16, size, len(chain)))
        call(c, 0xb0, 0x36, fd)


@case("card", "close returns the handle", (0xa0, 0x04), (0xb0, 0x36))
def close(c):
    start(c)
    name = file_name(c)
    create(c, name)
    for table, number in ((0xa0, 0x04), (0xb0, 0x36)):
        fd = call(c, 0xb0, 0x32, path(c, name), READ)
        got = call(c, table, number, fd)
        c.expect(fd < 16 and got == fd, (fd < 16, got == fd))


@case("card", "write then read back", (0xa0, 0x02), (0xa0, 0x03), (0xb0, 0x34), (0xb0, 0x35))
def write_read(c):
    start(c)
    name = file_name(c)
    create(c, name, 2)
    for i, sectors in enumerate((1, 3, c.rng.randrange(2, 6))):
        c.m.reset_scratch()
        table, rd, wr = (0xa0, 0x02, 0x03) if i % 2 else (0xb0, 0x34, 0x35)
        data = bytes(c.rng.getrandbits(8) for _ in range(sectors * FRAME))
        src, dst = c.m.data(data), c.m.alloc(len(data))
        fd = call(c, 0xb0, 0x32, path(c, name), READ | WRITE)
        wrote = call(c, table, wr, fd, src, len(data))
        call(c, 0xb0, 0x36, fd)
        card = c.m.card()
        chain = files(card).get(name, (0, [0]))[1]
        on_card = card[chain[0] * BLOCK:chain[0] * BLOCK + len(data)] == data
        fd = call(c, 0xb0, 0x32, path(c, name), READ)
        got = call(c, table, rd, fd, dst, len(data))
        call(c, 0xb0, 0x36, fd)
        c.expect(wrote == len(data) and on_card, (wrote, on_card))
        c.expect(got == len(data) and c.m.read(dst, len(data)) == data, got)


@case("card", "lseek from the start and from here", (0xa0, 0x01), (0xb0, 0x33))
def seek(c):
    start(c)
    name = file_name(c)
    create(c, name)
    data = bytes(c.rng.getrandbits(8) for _ in range(8 * FRAME))
    fd = call(c, 0xb0, 0x32, path(c, name), READ | WRITE)
    call(c, 0xb0, 0x35, fd, c.m.data(data), len(data))
    call(c, 0xb0, 0x33, fd, 0, 0)
    dst = c.m.alloc(FRAME)
    where = 0
    for i in range(4):
        sector, whence = c.rng.randrange(7), i % 2
        move = (sector * FRAME - (where if whence else 0)) & 0xffffffff
        at = call(c, 0xa0 if i < 2 else 0xb0, 0x01 if i < 2 else 0x33, fd, move, whence)
        got = call(c, 0xb0, 0x34, fd, dst, FRAME)
        c.expect(at == sector * FRAME and got == FRAME and c.m.read(dst, FRAME) == data[sector * FRAME:(sector + 1) * FRAME], (at, got))
        where = sector * FRAME + FRAME


def listing(c, pattern: bytes):
    """[(name, size)] from firstfile2 and nextfile."""
    entry = c.m.alloc(64)
    out, got = [], call(c, 0xb0, 0x42, path(c, pattern), entry)
    while got == entry and len(out) < 20:
        out.append((c.m.string(entry, 20), c.m.u32(entry + 0x18)))
        got = call(c, 0xb0, 0x43, entry)
    return out


@case("card", "firstfile and nextfile list the files", (0xb0, 0x42), (0xb0, 0x43))
def list_files(c):
    start(c)
    want = {}
    for blocks in (1, 2, 1):
        name = file_name(c)
        create(c, name, blocks)
        want[name] = blocks * BLOCK
    got = listing(c, b"*")
    c.expect(dict(got) == want and len(got) == len(want), len(got))


@case("card", "the ? and * wildcards", (0xb0, 0x42))
def wildcards(c):
    start(c)
    for name in (b"BESLUS-AAA1", b"BESLUS-AAB2", b"BESLUS-CCC1"):
        create(c, name)
    for pattern, want in ((b"BESLUS-AA*", 2), (b"BESLUS-??A?", 1), (b"BESLUS-ZZ*", 0), (b"BESLUS-CCC1", 1)):
        c.m.reset_scratch()
        got = len(listing(c, pattern))
        c.expect(got == want, got)


@case("card", "erase removes a file and undelete brings it back", (0xb0, 0x45), (0xb0, 0x46))
def erase(c):
    start(c)
    keep, name = file_name(c), file_name(c)
    create(c, keep)
    create(c, name, 2)
    got = call(c, 0xb0, 0x45, path(c, name))
    on = files(c.m.card())
    c.expect(got == 1 and name not in on and keep in on, got)
    states = sorted(e[1] for e in entries(c.m.card()) if e[1] != 0xa0)
    c.expect(states == [0x51, 0xa1, 0xa3], tuple(states))
    got = call(c, 0xb0, 0x46, path(c, name))
    c.expect(got == 1 and name in files(c.m.card()), got)
    got = call(c, 0xb0, 0x45, path(c, b"BESLUS-NOTHING"))
    c.expect(got == 0, got)


@case("card", "rename keeps the data under the new name", (0xb0, 0x44))
def rename(c):
    start(c)
    old, new = file_name(c), file_name(c)
    create(c, old)
    before = files(c.m.card()).get(old)
    got = call(c, 0xb0, 0x44, path(c, old), path(c, new))
    after = files(c.m.card())
    c.expect(got == 1 and old not in after and after.get(new) == before and sums_hold(c.m.card()), got)


@case("card", "a missing file: -1 and error 02h", (0xb0, 0x54), (0xb0, 0x55))
def missing(c):
    start(c)
    got = call(c, 0xb0, 0x32, path(c, file_name(c)), READ)
    c.expect(got == FAIL, got)
    got = errno(c)
    c.expect(got == 0x02, got)
    for fd in (9, 15):
        got = call(c, 0xb0, 0x55, fd)
        c.expect(got == FAIL, got)


@case("card", "creating a file that is there: error 11h")
def exists(c):
    start(c)
    name = file_name(c)
    create(c, name)
    got = call(c, 0xb0, 0x32, path(c, name), NEW | 1 << 16 | WRITE)
    c.expect(got == FAIL, got)
    got = errno(c)
    c.expect(got == 0x11, got)


@case("card", "no room: error 1Ch")
def full(c):
    start(c)
    create(c, file_name(c), 10)
    got = call(c, 0xb0, 0x32, path(c, file_name(c)), NEW | 6 << 16 | WRITE)
    c.expect(got == FAIL, got)
    got = errno(c)
    c.expect(got == 0x1c, got)


@case("card", "a read off a sector boundary: error 16h")
def unaligned(c):
    start(c)
    name = file_name(c)
    create(c, name)
    fd = call(c, 0xb0, 0x32, path(c, name), READ)
    call(c, 0xb0, 0x33, fd, 3, 0)
    got = call(c, 0xb0, 0x34, fd, c.m.alloc(FRAME), FRAME)
    c.expect(got == FAIL, got)
    got = errno(c)
    c.expect(got == 0x16, got)


def done_events(c, cls):
    events = [open_event(c, cls, spec) for spec in (4, 0x100, 0x2000, 0x8000)]
    for event in events:
        enable(c, event)
    return events


def completion(c, events, frames: int = 240):
    """Which of done, busy, error, error fired first (None: none did)."""
    for _ in range(frames // 4):
        c.m.run(4)
        for i, event in enumerate(events):
            if test_event(c, event):
                return i
    return None


def _asks(number, cls):
    def fn(c):
        start(c)
        events = done_events(c, cls)
        for port in (0, 0):
            call(c, 0xa0, number, port)
            got = completion(c, events, 600)
            c.expect(got == 0, got)
    return fn


case("card", "_card_info delivers F4000001h,4", (0xa0, 0xab), (0xb0, 0x4d))(_asks(0xab, 0xf4000001))
case("card", "_card_load delivers F4000001h,4", (0xa0, 0xac))(_asks(0xac, 0xf4000001))


@case("card", "_card_read reads a sector", (0xb0, 0x4f), (0xb0, 0x5c), (0xb0, 0x5d))
def raw_read(c):
    start(c)
    create(c, file_name(c))
    # A callback: the low level events are cleared again at every vertical blank, so a program cannot count on finding one by polling.
    enable(c, open_event(c, 0xf0000011, 4, CALLBACK, c.m.helper("counter_cb")))
    card = c.m.card()
    for sector in (0, 1, c.rng.randrange(2, 16)):
        dst = c.m.alloc(FRAME)
        before = c.m.counter("callback")
        call(c, 0xb0, 0x50)
        got = call(c, 0xb0, 0x4f, 0, sector, dst)
        c.expect(got == 1, got)
        got = call(c, 0xb0, 0x5d, 0), call(c, 0xb0, 0x5c, 0)
        c.expect(got == (1, 1) and c.m.read(dst, FRAME) == frame(card, sector), got)
        c.m.run(4)
        fired = c.m.counter("callback") > before
        c.expect(fired)


@case("card", "_card_write writes a sector", (0xb0, 0x4e), (0xb0, 0x50))
def raw_write(c):
    start(c)
    for sector in (64, 65 + c.rng.randrange(32), 0x3ff):
        data = bytes(c.rng.getrandbits(8) for _ in range(FRAME))
        src = c.m.data(data)
        call(c, 0xb0, 0x50)
        got = call(c, 0xb0, 0x4e, 0, sector, src)
        call(c, 0xb0, 0x5d, 0)
        c.m.run(4)
        c.expect(got == 1 and frame(c.m.card(), sector) == data, got)


@case("card", "a sector past the card is refused", (0xb0, 0x4e), (0xb0, 0x4f))
def raw_range(c):
    start(c)
    dst = c.m.alloc(FRAME)
    for number in (0x4f, 0x4e):
        for sector in (0x401, 0xffffffff):
            got = call(c, 0xb0, number, 0, sector, dst)
            c.expect(got == 0, got)


@case("card", "find mode reads back, and 1 lists deleted files", (0xc0, 0x1a), (0xc0, 0x1d))
def find_mode(c):
    start(c)
    name = file_name(c)
    create(c, name)
    call(c, 0xb0, 0x45, path(c, name))
    for mode, want in ((0, 0), (1, 1), (0, 0)):
        C(c, 0x1a, mode)
        got = C(c, 0x1d)
        c.expect(got == mode, got)
        c.m.reset_scratch()
        got = len(listing(c, b"*"))
        c.expect(got == want, got)


@case("card", "_new_card, _card_chan and _card_auto come back", (0xb0, 0x50), (0xb0, 0x58), (0xa0, 0xad))
def small(c):
    start(c)
    for table, number, args in ((0xb0, 0x50, ()), (0xb0, 0x58, ()), (0xa0, 0xad, (1,)), (0xa0, 0xad, (0,))):
        call(c, table, number, *args)
        c.expect(True)


@case("card", "StopCARD2 then StartCARD2: files still open", (0xb0, 0x4c))
def stop(c):
    start(c)
    name = file_name(c)
    create(c, name)
    call(c, 0xb0, 0x4c)
    call(c, 0xb0, 0x4b)
    got = call(c, 0xb0, 0x32, path(c, name), READ)
    c.expect(got < 16, got < 16)


@case("card", "A0:6F clears the file block's error word and no other", (0xa0, 0x6f))
def clear_error(c):
    fcb = c.m.alloc(0x2c)
    words = [0x11111111 * (i + 1) for i in range(11)]
    c.m.put32(fcb, *words)
    call(c, 0xa0, 0x6f, fcb)
    words[6] = 0
    got = [c.m.u32(fcb + 4 * i) for i in range(11)]
    c.expect(got == words, got[6])
