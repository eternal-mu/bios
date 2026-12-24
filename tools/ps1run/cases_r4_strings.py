# SPDX-License-Identifier: MPL-2.0
"""Strings, memory and the heaps, where programs depend on more than psx-spx says."""
from __future__ import annotations

from . import framework as fw
from . import models
from .cases_libc import A, buffer, holds, offset, word
from .cases_system import B, C, NO_BLOCK, init_heap

CASES, case = fw.collector()


@case("calls", "strspn and strcspn count the leading run", (0xa0, 0x21), (0xa0, 0x22))
def spans(c):
    """ "`strspn` returns the length of the leading run of characters that are in the list, and `strcspn` ... that are not" """
    fixed = [(b"aabz", b"ab"), (b"zzab", b"ab"), (b"", b"a"), (b"abc", b"")]
    for s, seps in fixed + [(word(c, 0, 12, b"abcd"), word(c, 0, 3, b"abz")) for _ in range(c.fuzz)]:
        c.m.reset_scratch()
        at, listed = c.m.cstr(s), c.m.cstr(seps)
        got = A(c, 0x21, at, listed), A(c, 0x22, at, listed)
        c.expect(got == (models.strspn(s, seps), models.strcspn(s, seps)), got)


@case("calls", "toupper and tolower sign-extend the codes from 80h", (0xa0, 0x25), (0xa0, 0x26))
def signed_codes(c):
    """ "use the argument's low byte as a signed value ... For `80h`-`FFh` the result is mostly that byte sign-extended (`FFFFFF80h` and up).
    Some codes come back as if they were letters" """
    for v in [0x80, 0xd8, 0xf2, 0xff, 0x161] + [c.rng.randrange(0x80, 0x100) | c.rng.choice((0, 0x4100)) for _ in range(c.fuzz)]:
        got = A(c, 0x25, v), A(c, 0x26, v)
        upper, lower = models.case_changes(v)
        c.expect(got[0] in upper and got[1] in lower)


@case("calls", "memmove's direction and its extra byte", (0xa0, 0x2c))
def moves(c):
    """ "with `src` below `dst` and the areas overlapping ... writes `len + 1` bytes ... With `dst >= src + len` it writes `len` bytes only.
    With `dst` below `src` it copies forwards" """
    fixed = [(8, 0, 4), (2, 0, 8), (0, 2, 8), (4, 0, 4), (5, 5, 3)]
    for dst, src, n in fixed + [(c.rng.randrange(32), c.rng.randrange(32), c.rng.randrange(1, 24)) for _ in range(c.fuzz)]:
        c.m.reset_scratch()
        data = bytes(c.rng.getrandbits(8) for _ in range(64))
        at = c.m.data(data)
        got = offset(A(c, 0x2c, at + dst, at + src, n), at)
        after = c.m.read(at, 64)
        c.expect(got == dst and after == models.memmove(data, dst, src, n), (got, after))


def tokens(c, model, buffer_at, lists):
    """Later strtok calls with these lists: each token and the whole kernel buffer against the model, until the place has left the buffer."""
    for seps in lists:
        if model.lost:
            return
        c.m.reset_scratch()
        want = model.later(seps)
        ptr = A(c, 0x23, 0, c.m.cstr(seps))
        got = c.m.string(ptr) if ptr else None
        c.expect(got == want and c.m.read(buffer_at, 0x100) == model.buffer, got)


def first_token(c, model, text, seps, buffer_at=0):
    """A first call; returns the pointer it gave, which is the start of the kernel's buffer."""
    c.m.reset_scratch()
    want = model.first(text, seps)
    at = c.m.cstr(text)
    ptr = A(c, 0x23, at, c.m.cstr(seps))
    got = c.m.string(ptr) if ptr else None
    ok = got == want and c.m.string(at) == text               # "the caller's string is not changed"
    c.expect(ok and (not buffer_at or c.m.read(buffer_at, 0x100) == model.buffer), got)
    return ptr


def prefill(c, model):
    """Fills the whole buffer with text of our own, so that what lies past a later string's end is known. Returns the buffer's address."""
    return first_token(c, model, b"q" * 255, b",")


@case("calls", "strtok with one separator", (0xa0, 0x23))
def one_separator(c):
    """ "It ended at a separator and the list holds **one distinct character** ...: the run of that character which follows becomes NUL too,
    then **one more byte, whatever it is**, and the next token starts after that one" """
    model = models.Tokens()
    at = prefill(c, model)
    for text in [b",,TEXT,,,END", b"a,b", b"ab,cd", b"a,,"] + [word(c, 1, 20, b"ab,,") for _ in range(c.fuzz)]:
        first_token(c, model, text, b",", at)
        tokens(c, model, at, [b","] * 6)


@case("calls", "strtok with two or more separators", (0xa0, 0x23))
def two_separators(c):
    """ "It ended at the string's NUL, or the list holds **two or more different characters**: the next token starts at the very next byte,
    nothing skipped or dropped, so every field comes out, empty ones too" """
    model = models.Tokens()
    at = prefill(c, model)
    for text in [b",,x;;y", b"a;b,c"] + [word(c, 1, 20, b"ab,;") for _ in range(c.fuzz)]:
        first_token(c, model, text, b",;", at)
        tokens(c, model, at, [b",;"] * 8)


@case("calls", "strtok changing lists between calls", (0xa0, 0x23))
def changing_lists(c):
    """ "Every call that returns a token, the first one included, settles this before it returns, using **its own** list" """
    model = models.Tokens()
    at = prefill(c, model)
    for _ in range(c.fuzz):
        first_token(c, model, word(c, 1, 16, b"ab,;"), c.rng.choice((b",", b",;", b",,")), at)
        tokens(c, model, at, [c.rng.choice((b",", b",;", b";", b",,")) for _ in range(6)])


# ---- the program's heap (7.3) ----
def u32(c, at):
    return c.m.u32(at)


@case("calls", "heap: one header word a block, the lowest space that fits", (0xa0, 0x33), (0xa0, 0x34), (0xa0, 0x39))
def heap_layout(c):
    """ "the size rounded up to 4, with bit 0 set in the header of a freed block" ... "`InitHeap(base, size)` writes a zero header at `base`;
    the first `malloc` returns `base + 4`" """
    for _ in range(c.fuzz):
        c.m.reset_scratch()
        base = c.m.alloc(0x400)
        c.m.write(base, b"\x5a" * 0x400)
        A(c, 0x39, base, 0x400)
        c.expect(u32(c, base) == 0, u32(c, base) == 0)
        n = [c.rng.randrange(1, 60) for _ in range(3)]
        got = [A(c, 0x33, size) for size in n]
        up = [(size + 3) & ~3 for size in n]
        want = [base + 4, base + 8 + up[0], base + 12 + up[0] + up[1]]
        c.expect(got == want, [offset(g, base) for g in got])
        headers = [u32(c, at - 4) for at in got]
        c.expect(headers == up, headers)
        c.expect(u32(c, want[2] + up[2]) == 0xfffffffe, u32(c, want[2] + up[2]) == 0xfffffffe)      # "the word after the last block"
        A(c, 0x34, got[0])
        c.expect(u32(c, got[0] - 4) == up[0] | 1, u32(c, got[0] - 4) & 3)
        again = A(c, 0x33, up[0])
        c.expect(again == got[0], offset(again, base))
        zero = A(c, 0x33, 0), A(c, 0x33, 0)
        c.expect(zero[0] != zero[1] and zero[0] not in NO_BLOCK and zero[1] not in NO_BLOCK)        # "malloc(0) returns a distinct pointer"


@case("calls", "heap: a block may end where the heap ends, never past it", (0xa0, 0x33), (0xa0, 0x39))
def heap_end(c):
    """ "A request that would cross the end of the heap fails" (7.3, which allows memory past the end to be handed out to a second request) """
    for size in (64, 128, 4 * c.rng.randrange(8, 64)):
        c.m.reset_scratch()
        base = c.m.alloc(size + 32)
        A(c, 0x39, base, size)
        got = A(c, 0x33, size - 7)                                   # rounds up to size - 4: with its header the whole heap
        c.expect(got == base + 4, offset(got, base))
        A(c, 0x39, base, size)
        got = A(c, 0x33, size - 3)                                   # one word more than there is
        c.expect(got in NO_BLOCK, got in NO_BLOCK)


@case("calls", "heap: realloc keeps the address when shrinking, moves when growing", (0xa0, 0x38))
def heap_realloc(c):
    """ "`realloc` to a larger size moves the data to a new block and frees the old one; to a smaller size it keeps the address" """
    for _ in range(c.fuzz):
        c.m.reset_scratch()
        base, _size = init_heap(c, 0x800)
        old = 4 * c.rng.randrange(8, 32)
        at = A(c, 0x33, old)
        data = bytes(c.rng.getrandbits(8) for _ in range(old))
        c.m.write(at, data)
        small = 4 * c.rng.randrange(1, old // 8)
        got = A(c, 0x38, at, small)
        c.expect(got == at and c.m.read(got, small) == data[:small], got == at)
        rest = A(c, 0x33, 4)                                          # the rest of the block was split off
        c.expect(at < rest < at + old, at < rest < at + old)
        got = A(c, 0x38, at, old * 3)
        c.expect(got != at and got not in NO_BLOCK and c.m.read(got, small) == data[:small], got != at)
        c.expect(u32(c, at - 4) & 1 == 1)
        A(c, 0x38, got, 0)                                            # "realloc(p, 0) frees the block"
        c.expect(u32(c, got - 4) & 1 == 1)


@case("calls", "heap: freed neighbours are joined when a request needs them", (0xa0, 0x33), (0xa0, 0x34))
def heap_join(c):
    for _ in range(c.fuzz):
        c.m.reset_scratch()
        base, size = init_heap(c, 0x400)
        n = 4 * c.rng.randrange(4, 20)
        got = [A(c, 0x33, n) for _ in range(4)]
        for at in c.rng.sample(got[:3], 3):
            A(c, 0x34, at)
        big = A(c, 0x33, 3 * n + 8)
        c.expect(big == got[0], offset(big, base))


# ---- kernel memory (7.3) ----
@case("calls", "kernel memory: the A000xxxxh view, -1 when nothing fits", (0xb0, 0x00), (0xb0, 0x01))
def kernel_view(c):
    """ "returns an address in the `A000xxxxh` view, and returns `FFFFFFFFh` when nothing fits" ... "room for 100 blocks of 40h bytes" """
    held = [B(c, 0x00, 0x40) for _ in range(100)]
    good = [0xa000e000 <= at < 0xa0010000 for at in held]
    c.expect(all(good), sum(good))
    c.expect(len(set(held)) == 100)
    for size in (0x2000, 0x10000, 0xfffffff0):
        got = B(c, 0x00, size)
        c.expect(got == 0xffffffff, got)
    B(c, 0x01, held[7])
    got = B(c, 0x00, 0x40)
    c.expect(got == held[7], got == held[7])


@case("calls", "C0:08 SysInitMemory", (0xc0, 0x08))
def init_memory(c):
    """psx-spx: "SysInitMemory(addr,size) ... Initializes the address and size of the allocate-able Kernel Memory region" """
    at = c.m.alloc(0x400)
    C(c, 0x08, at, 0x400)
    for n in (0x10, 0x40, 0x100):
        got = B(c, 0x00, n)
        c.expect(at & 0x1fffffff <= got & 0x1fffffff < (at & 0x1fffffff) + 0x400, got != 0xffffffff)
