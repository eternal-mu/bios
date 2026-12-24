# SPDX-License-Identifier: MPL-2.0
"""printf and the terminal calls with no terminal fitted."""
from __future__ import annotations

from . import framework as fw
from .cases_libc import A
from .cases_system import B
from .host import mips

CASES, case = fw.collector()


def printed(c, fmt, *args):
    """What %n stores and what the call returns. `fmt` ends in %n; its pointer is added after `args`."""
    c.m.reset_scratch()
    out = c.m.data(b"\xff" * 4)
    given = [c.m.cstr(a) if isinstance(a, bytes) else a for a in args]
    got = c.m.call(0xa0, 0x3f, c.m.cstr(fmt), *given, out)
    return got, c.m.u32(out)


def capture(c):
    """Patches the B(3Dh) entry, which every printed character goes through, to keep them; returns where."""
    out = c.m.alloc(512)
    code = c.m.stub(mips.li("t0", out), mips.lw("t1", 0, "t0"), mips.NOP, mips.addu("t2", "t0", "t1"), mips.sb("a0", 4, "t2"),
                    mips.addiu("t1", "t1", 1), mips.jr("ra"), mips.sw("t1", 0, "t0"))
    c.m.put32(B(c, 0x57) + 4 * 0x3d, code)
    A(c, 0x44)
    return out


def text_at(c, out):
    return c.m.read(out + 4, c.m.u32(out))


@case("calls", "printf: what reaches the terminal", (0xa0, 0x3f), (0xb0, 0x3d))
def terminal_text(c):
    """ "`%s` of a null pointer prints `(null)`, cut by a precision like any string" """
    for fmt, args, want in ((b"a %s.", (0,), b"a (null)."), (b"%.3s", (0,), b"(nu"), (b"%q%%", (), b"q%"), (b"50%", (), b"50")):
        c.m.reset_scratch()
        out = capture(c)
        c.m.call(0xa0, 0x3f, c.m.cstr(fmt), *args)
        got = text_at(c, out)
        c.expect(got == want, got)


@case("calls", "printf: %s of a null pointer prints (null)", (0xa0, 0x3f))
def null_string(c):
    """ "`%s` of a null pointer prints `(null)`, cut by a precision like any string" """
    for fmt, length in (("%s%n", 6), ("%.3s%n", 3), ("%.0s%n", 0), ("%8s%n", 8)):
        got = printed(c, fmt, 0)
        c.expect(got == (length, length), got)


@case("calls", "printf: unknown conversions print themselves and take no argument", (0xa0, 0x3f))
def unknown_conversions(c):
    """ "A conversion it does not know, `%f`, `%e` and `%g` among them, prints that character and takes no argument; a lone `%` at the end
    prints nothing" """
    for letter in "fegq":
        value = c.rng.randrange(1000, 10000)
        got = printed(c, "%" + letter + "%d%n", value)
        c.expect(got == (5, 5), got)
    c.m.reset_scratch()
    got = c.m.call(0xa0, 0x3f, c.m.cstr("ab%"), 1, 2)
    c.expect(got == 0, got)


@case("calls", "printf leaves the count at sp - 24h", (0xa0, 0x3f))
def count_below_stack(c):
    """ "`printf` also leaves the count of `%n`, which it returns, in the word at the caller's `sp - 24h` after it is back" """
    for _ in range(c.fuzz):
        c.m.reset_scratch()
        value = c.rng.randrange(0, 1 << 30)
        fmt = c.m.cstr("x=%d;")
        code = c.m.stub(mips.addiu("sp", "sp", -32), mips.sw("ra", 28, "sp"), mips.li("a0", fmt), mips.li("a1", value), mips.addiu("t2", "zero", 0xa0),
                        mips.jalr("t2"), mips.addiu("t1", "zero", 0x3f), mips.lw("v0", -0x24, "sp"), mips.lw("ra", 28, "sp"), mips.NOP,
                        mips.jr("ra"), mips.addiu("sp", "sp", 32))
        A(c, 0x44)
        got = c.m.fn(code)
        c.expect(got == len(str(value)), got)


@case("calls", "getchar returns 0 with no terminal", (0xa0, 0x3b), (0xb0, 0x3c))
def no_getchar(c):
    """ "With no terminal fitted `getchar` (`A0:3B`) returns 0 at once" """
    got = A(c, 0x3b), B(c, 0x3c)
    c.expect(got == (0, 0), got)


@case("calls", "gets never returns with no terminal", (0xa0, 0x3d), (0xb0, 0x3e))
def no_gets(c):
    """ "and `gets` (`A0:3D`) never returns" """
    for table, number in ((0xa0, 0x3d), (0xb0, 0x3e)):
        c.m.restore()
        stopped = False
        try:
            c.m.call(table, number, c.m.data(bytes(64)), limit=30)
        except fw.Stuck:
            stopped = True
        c.expect(stopped)
