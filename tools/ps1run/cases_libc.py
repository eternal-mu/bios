# SPDX-License-Identifier: MPL-2.0
"""The A0h entries that work like a C library (psx-spx, "BIOS Number/String/Character Conversion", "BIOS String Functions", "BIOS Memory
Fill/Copy/Compare" and qsort/lsearch/bsearch), on seeded inputs, judged by models.py. The documented bugs are part of the contract."""
from __future__ import annotations

from . import framework as fw
from . import models

CASES, case = fw.collector()

LETTERS = b"abcdeABC019 ,.;:-_xyz\x80\xf0"
FILL = 0xAA


def A(c, number, *args):
    return c.m.call(0xa0, number, *args)


def signed(v):
    return v - 0x100000000 if v & 0x80000000 else v


def word(c, lo=0, hi=20, alphabet=LETTERS):
    return bytes(c.rng.choice(alphabet) for _ in range(c.rng.randint(lo, hi)))


def number32(c):
    return c.rng.choice((0, 1, 0x7fffffff, 0x80000000, 0xffffffff)) if c.rng.random() < 0.3 else c.rng.getrandbits(32)


def buffer(c, content=b"", size=96):
    """A scratch buffer holding `content`, the rest a known fill."""
    at = c.m.alloc(size)
    c.m.write(at, content + bytes([FILL]) * (size - len(content)))
    return at


def holds(content, size=96):
    return content + bytes([FILL]) * (size - len(content))


def offset(value, base, limit=4096):
    """A returned pointer as an offset into the buffer it should point into; the buffer's own address never leaves."""
    if value == 0:
        return -1
    return value - base if 0 <= value - base <= limit else -2


# ---- numbers ----
@case("calls", "A0:0A todigit", (0xa0, 0x0a))
def todigit(c):
    for ch in [0x30, 0x39, 0x41, 0x7a] + [c.rng.randrange(128) for _ in range(c.fuzz)]:
        got = A(c, 0x0a, ch)
        c.expect(got == models.todigit(ch), got)


def number_text(c):
    lead = bytes(c.rng.choice(b" \t\r\n") for _ in range(c.rng.randint(0, 2)))
    sign = c.rng.choice((b"", b"", b"-", b"+"))
    prefix = c.rng.choice((b"", b"", b"", b"0x", b"0b", b"o"))
    digits = bytes(c.rng.choice(b"0123456789ABCDEFabcdefxz") for _ in range(c.rng.randint(0, 7)))
    return lead + sign + prefix + digits + c.rng.choice((b"", b"!", b" 5", b"."))


def _strtox(c, number, model):
    fixed = [(b"  -123x", 10), (b"0x1fG", 10), (b"o17", 16), (b"0b11", 16), (b"+4", 10), (b"zz9", 36)]
    for text, base in fixed + [(number_text(c), c.rng.choice((2, 8, 10, 11, 16, 36, 1, 99))) for _ in range(c.fuzz)]:
        c.m.reset_scratch()
        at, end = c.m.cstr(text), c.m.data(b"\xff" * 4)
        got = A(c, number, at, end, base)
        value, used = model(text, base)
        stop = offset(c.m.u32(end), at)
        c.expect(got == value & 0xffffffff and stop == used, (got, stop))


@case("calls", "A0:0C strtoul", (0xa0, 0x0c))
def strtoul(c):
    _strtox(c, 0x0c, models.strtoul)


@case("calls", "A0:0D strtol", (0xa0, 0x0d))
def strtol(c):
    _strtox(c, 0x0d, models.strtol)


def _absolute(number):
    def fn(c):
        for v in [0, 1, 0xffffffff, 0x80000000] + [number32(c) for _ in range(c.fuzz)]:
            got = A(c, number, v)
            c.expect(got == models.c_abs(v), got)
    return fn


case("calls", "A0:0E abs", (0xa0, 0x0e))(_absolute(0x0e))
case("calls", "A0:0F labs", (0xa0, 0x0f))(_absolute(0x0f))


def _atoi(number):
    def fn(c):
        fixed = [b"017", b"-19", b"0x1F", b"0b101", b"0", b" \t42z", b""]
        for _ in range(c.fuzz):
            body = c.rng.choice((b"", b"0x", b"0b", b"0")) + b"%d" % c.rng.randrange(1, 100000)
            fixed.append(c.rng.choice((b"", b" ")) + c.rng.choice((b"", b"-")) + body + c.rng.choice((b"", b"q")))
        for text in fixed:
            c.m.reset_scratch()
            got = A(c, number, c.m.cstr(text))
            c.expect(got == models.atoi(text) & 0xffffffff, got)
    return fn


case("calls", "A0:10 atoi", (0xa0, 0x10))(_atoi(0x10))
case("calls", "A0:11 atol", (0xa0, 0x11))(_atoi(0x11))


@case("calls", "A0:12 atob", (0xa0, 0x12))
def atob(c):
    for text in [b"123", b"-7,", b"0x20 "] + [b"%d;" % c.rng.randrange(-10**8, 10**8) for _ in range(c.fuzz)]:
        c.m.reset_scratch()
        at, out = c.m.cstr(text), c.m.data(b"\xff" * 4)
        got = offset(A(c, 0x12, at, out), at)
        value, used = models.strtol(text, 10)
        stored = c.m.u32(out)
        c.expect(got == used and stored == value & 0xffffffff, (got, stored))


@case("calls", "A0:13 A0:14 setjmp and longjmp", (0xa0, 0x13), (0xa0, 0x14))
def setjmp(c):
    for v in [1, 0xffffffff, 0] + [c.rng.randrange(1, 1 << 31) for _ in range(c.fuzz)]:
        got = c.m.fn(c.m.helper("setjmp_round_trip"), v)
        c.expect(got == v, got)


# ---- strings ----
@case("calls", "A0:15 strcat", (0xa0, 0x15))
def strcat(c):
    for _ in range(c.fuzz):
        c.m.reset_scratch()
        a, b = word(c), word(c)
        dst = buffer(c, a + b"\0")
        got = offset(A(c, 0x15, dst, c.m.cstr(b)), dst)
        c.expect(got == 0 and c.m.read(dst, 96) == holds(a + b + b"\0"), got)
    dst = buffer(c, b"x\0")
    for args in ((dst, 0), (0, dst)):
        got = A(c, 0x15, *args)
        c.expect(got == 0 and c.m.read(dst, 96) == holds(b"x\0"), got)


@case("calls", "A0:16 strncat", (0xa0, 0x16))
def strncat(c):
    for _ in range(c.fuzz):
        c.m.reset_scratch()
        a, b, n = word(c), word(c), c.rng.randrange(0, 24)
        dst = buffer(c, a + b"\0")
        got = offset(A(c, 0x16, dst, c.m.cstr(b), n), dst)
        want = holds(models.strncat(a, b, n))
        c.expect(got == 0 and c.m.read(dst, len(a + b) + 2)[:len(models.strncat(a, b, n))] == want[:len(models.strncat(a, b, n))], got)


def pairs(c):
    """Two strings that often share a start."""
    for _ in range(c.fuzz):
        a = word(c, 0, 10)
        b = a[:c.rng.randint(0, len(a))] + word(c, 0, 4) if c.rng.random() < 0.7 else word(c, 0, 10)
        yield a, b
    yield b"same", b"same"
    yield b"\x80a", b"\x01a"


@case("calls", "A0:17 strcmp", (0xa0, 0x17))
def strcmp(c):
    for a, b in pairs(c):
        c.m.reset_scratch()
        got = signed(A(c, 0x17, c.m.cstr(a), c.m.cstr(b)))
        c.expect(got == models.strcmp(a, b), got)
    some = c.m.cstr(b"q")
    for x, y in ((0, 0), (0, some), (some, 0)):
        got = signed(A(c, 0x17, x, y))
        c.expect(got == models.strcmp_null(x, y), got)


@case("calls", "A0:18 strncmp", (0xa0, 0x18))
def strncmp(c):
    for a, b in pairs(c):
        c.m.reset_scratch()
        n = c.rng.randrange(0, 12)
        got = signed(A(c, 0x18, c.m.cstr(a), c.m.cstr(b), n))
        c.expect(got == models.strcmp(a, b, min(n, max(len(a), len(b)) + 1)), got)


@case("calls", "A0:19 strcpy", (0xa0, 0x19))
def strcpy(c):
    for _ in range(c.fuzz):
        c.m.reset_scratch()
        s = word(c, 0, 30)
        dst = buffer(c)
        got = offset(A(c, 0x19, dst, c.m.cstr(s)), dst)
        c.expect(got == 0 and c.m.read(dst, 96) == holds(s + b"\0"), got)
    dst = buffer(c)
    got = A(c, 0x19, dst, 0)
    c.expect(got == 0 and c.m.read(dst, 96) == holds(b""), got)


@case("calls", "A0:1A strncpy", (0xa0, 0x1a))
def strncpy(c):
    for _ in range(c.fuzz):
        c.m.reset_scratch()
        s, n = word(c), c.rng.randrange(0, 32)
        dst = buffer(c)
        got = offset(A(c, 0x1a, dst, c.m.cstr(s), n), dst)
        c.expect(got == 0 and c.m.read(dst, 96) == holds(models.strncpy(s, n)), got)


@case("calls", "A0:1B strlen", (0xa0, 0x1b))
def strlen(c):
    for s in [b""] + [word(c, 0, 80) for _ in range(c.fuzz)]:
        c.m.reset_scratch()
        got = A(c, 0x1b, c.m.cstr(s))
        c.expect(got == len(s), got)
    got = A(c, 0x1b, 0)
    c.expect(got == 0, got)


def _find(number, model, seps=False):
    def fn(c):
        for _ in range(c.fuzz + 4):
            c.m.reset_scratch()
            s = word(c, 0, 16, b"abcabd,.")
            at = c.m.cstr(s)
            if seps:
                arg = word(c, 0, 4, b"cd,.z")
                want = model(s, arg)
                got = offset(A(c, number, at, c.m.cstr(arg)), at)
            else:
                ch = c.rng.choice(b"abcz\0")
                want = model(s, ch)
                got = offset(A(c, number, at, ch), at)
            c.expect(got == (-1 if want is None else want), got)
        if not seps:
            got = A(c, number, 0, ord("a"))
            c.expect(got == 0, got)
    return fn


for _n, _name, _model in ((0x1c, "index", models.index), (0x1d, "rindex", models.rindex), (0x1e, "strchr", models.index), (0x1f, "strrchr", models.rindex)):
    case("calls", "A0:%02X %s" % (_n, _name), (0xa0, _n))(_find(_n, _model))
case("calls", "A0:20 strpbrk", (0xa0, 0x20))(_find(0x20, models.strpbrk, seps=True))


def _span(number):
    """psx-spx contradicts itself on which of the two counts what: only the range is judged, the answer recorded."""
    def fn(c):
        for _ in range(c.fuzz):
            c.m.reset_scratch()
            s, seps = word(c, 0, 12, b"abcd"), word(c, 0, 3, b"abz")
            got = A(c, number, c.m.cstr(s), c.m.cstr(seps))
            c.expect(got <= len(s), got)
    return fn


case("calls", "A0:21 strspn", (0xa0, 0x21))(_span(0x21))
case("calls", "A0:22 strcspn", (0xa0, 0x22))(_span(0x22))


@case("calls", "A0:23 strtok", (0xa0, 0x23))
def strtok(c):
    texts = [b",,TEXT,,,END", b"a,b"] + [word(c, 1, 24, b"ab,,") for _ in range(c.fuzz)]
    for s in texts:
        c.m.reset_scratch()
        want = models.strtok(s, b",")
        got, ptr = [], A(c, 0x23, c.m.cstr(s), c.m.cstr(b","))
        while ptr and len(got) <= len(want):
            got.append(c.m.string(ptr))
            ptr = A(c, 0x23, 0, c.m.cstr(b","))
        # Only the first fragment is judged here: the later ones are judged, with the kernel's buffer, by the strtok checks of cases_r4_strings.
        c.expect(got[:1] == want[:1], tuple(got))


@case("calls", "A0:24 strstr", (0xa0, 0x24))
def strstr(c):
    fixed = [(b"aaab", b"aab"), (b"hello", b"ll"), (b"abc", b"d")]
    for s, sub in fixed + [(word(c, 0, 16, b"aab"), word(c, 1, 3, b"aab")) for _ in range(c.fuzz)]:
        c.m.reset_scratch()
        at = c.m.cstr(s)
        got = offset(A(c, 0x24, at, c.m.cstr(sub)), at)
        want = models.strstr(s, sub)
        c.expect(got == (-1 if want is None else want), got)


def _case_change(number, model):
    def fn(c):
        for v in [ord("a"), ord("Z"), ord("@"), ord("{")] + [c.rng.randrange(128) | c.rng.choice((0, 0x4100)) for _ in range(c.fuzz)]:
            got = A(c, number, v)
            c.expect(got == model(v), got)
    return fn


case("calls", "A0:25 toupper", (0xa0, 0x25))(_case_change(0x25, models.toupper))
case("calls", "A0:26 tolower", (0xa0, 0x26))(_case_change(0x26, models.tolower))


# ---- memory ----
def source(c, n=40):
    return bytes(c.rng.getrandbits(8) for _ in range(n))


@case("calls", "A0:27 bcopy", (0xa0, 0x27))
def bcopy(c):
    for _ in range(c.fuzz):
        c.m.reset_scratch()
        data, n = source(c), c.rng.randrange(1, 40)
        src, dst = c.m.data(data), buffer(c)
        got = offset(A(c, 0x27, src, dst, n), src)
        c.expect(got == 0 and c.m.read(dst, 96) == holds(data[:n]), got)
    dst = buffer(c)
    got = A(c, 0x27, 0, dst, 8)
    c.expect(got == 0 and c.m.read(dst, 96) == holds(b""), got)


@case("calls", "A0:28 bzero", (0xa0, 0x28))
def bzero(c):
    for _ in range(c.fuzz):
        c.m.reset_scratch()
        n = c.rng.randrange(1, 64)
        dst = buffer(c)
        got = offset(A(c, 0x28, dst, n), dst)
        c.expect(got == 0 and c.m.read(dst, 96) == holds(bytes(n)), got)


def _compare(number):
    def fn(c):
        for _ in range(c.fuzz + 4):
            c.m.reset_scratch()
            a = source(c, 24)
            b = bytearray(a)
            for _ in range(c.rng.randint(0, 2)):
                b[c.rng.randrange(16)] ^= c.rng.randrange(1, 256)
            n = c.rng.randrange(1, 17)
            got = signed(A(c, number, c.m.data(a), c.m.data(bytes(b)), n))
            c.expect(got == models.memcmp(a, bytes(b), n), got)
    return fn


case("calls", "A0:29 bcmp", (0xa0, 0x29))(_compare(0x29))
case("calls", "A0:2D memcmp", (0xa0, 0x2d))(_compare(0x2d))


@case("calls", "A0:2A memcpy", (0xa0, 0x2a))
def memcpy(c):
    for _ in range(c.fuzz):
        c.m.reset_scratch()
        data, n = source(c), c.rng.randrange(1, 40)
        dst = buffer(c)
        got = offset(A(c, 0x2a, dst, c.m.data(data), n), dst)
        c.expect(got == 0 and c.m.read(dst, 96) == holds(data[:n]), got)
    dst = buffer(c)
    got = A(c, 0x2a, 0, dst, 8)
    c.expect(got == 0, got)


@case("calls", "A0:2B memset", (0xa0, 0x2b))
def memset(c):
    for _ in range(c.fuzz):
        c.m.reset_scratch()
        fill, n = c.rng.randrange(256), c.rng.randrange(1, 64)
        dst = buffer(c)
        got = offset(A(c, 0x2b, dst, fill, n), dst)
        c.expect(got == 0 and c.m.read(dst, 96) == holds(bytes([fill]) * n), got)
    dst = buffer(c)
    got = A(c, 0x2b, dst, 0, 0)
    c.expect(got == 0 and c.m.read(dst, 96) == holds(b""), got)


@case("calls", "A0:2C memmove", (0xa0, 0x2c))
def memmove(c):
    fixed = [(8, 0, 4), (0, 2, 4), (4, 0, 8)]
    for dst, src, n in fixed + [(c.rng.randrange(32), c.rng.randrange(32), c.rng.randrange(1, 24)) for _ in range(c.fuzz)]:
        c.m.reset_scratch()
        data = source(c, 64)
        at = c.m.data(data)
        got = offset(A(c, 0x2c, at + dst, at + src, n), at)
        after = c.m.read(at, 64)
        # Judged: the n bytes wherever every direction of transfer gives the same ones (and the destination is not past the source's start in a way
        # that depends on it). Which way an overlapping move goes, and the extra byte, are not documented: recorded, not judged.
        judged = dst <= src or dst >= src + n
        c.expect(got == dst and (not judged or after[dst:dst + n] == data[src:src + n]), (got, after))


@case("calls", "A0:2E memchr", (0xa0, 0x2e))
def memchr(c):
    for _ in range(c.fuzz + 4):
        c.m.reset_scratch()
        data = bytes(c.rng.choice(b"abcd\0") for _ in range(24))
        ch, n = c.rng.choice(b"abz\0"), c.rng.randrange(1, 24)
        at = c.m.data(data)
        got = offset(A(c, 0x2e, at, ch, n), at)
        c.expect(got == data[:n].find(bytes([ch])), got)
    got = A(c, 0x2e, 0, 0, 16)
    c.expect(got == 0, got)


def _random(number, name):
    def fn(c):
        for seed in [1, 0] + [c.rng.getrandbits(32) for _ in range(c.fuzz)]:
            A(c, 0x30, seed)
            got = tuple(A(c, 0x2f) for _ in range(5))
            c.expect(got == tuple(models.rand_sequence(seed, 5)), got)
    case("calls", "A0:%02X %s" % (number, name), (0xa0, number))(fn)


_random(0x2f, "rand")
_random(0x30, "srand")


# ---- sorting and searching ----
def heap(c, size=0x1000):
    at = c.m.alloc(size)
    c.m.call(0xa0, 0x39, at, size)
    return at


def words(c, at, n):
    return [c.m.u32(at + 4 * i) for i in range(n)]


@case("calls", "A0:31 qsort", (0xa0, 0x31))
def qsort(c):
    for _ in range(c.fuzz):
        c.m.reset_scratch()
        heap(c)
        width = c.rng.choice((4, 8))
        n = c.rng.randrange(2, 20)
        keys = [c.rng.randrange(0, 1000) for _ in range(n)]
        rows = [[k] + ([k * 7 + 1] if width == 8 else []) for k in keys]
        base = c.m.alloc(n * width)
        c.m.put32(base, *[v for row in rows for v in row])
        A(c, 0x31, base, n, width, c.m.helper("compare_words"))
        got = [words(c, base + i * width, width // 4) for i in range(n)]
        c.expect(got == sorted(rows), tuple(map(tuple, got)))


def _search(number, ordered):
    def fn(c):
        for _ in range(c.fuzz):
            c.m.reset_scratch()
            n = c.rng.randrange(1, 16)
            keys = c.rng.sample(range(0, 200, 2), n)
            if ordered:
                keys.sort()
            base = c.m.alloc(64)
            c.m.put32(base, *keys)
            wanted = c.rng.choice(keys) if c.rng.random() < 0.7 else c.rng.randrange(1, 199, 2)
            key = c.m.data(wanted.to_bytes(4, "little"))
            got = offset(c.m.call(0xa0, number, key, base, n, 4, c.m.helper("compare_words")), base)
            want = keys.index(wanted) * 4 if wanted in keys else -1
            # bsearch: whether every element of a sorted array is found is not documented; the first one and an absent key are judged.
            c.expect(got == want if not ordered or want <= 0 else got in (want, -1), got)
    return fn


case("calls", "A0:35 lsearch", (0xa0, 0x35))(_search(0x35, False))
case("calls", "A0:36 bsearch", (0xa0, 0x36))(_search(0x36, True))
