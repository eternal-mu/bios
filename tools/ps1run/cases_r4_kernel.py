# SPDX-License-Identifier: MPL-2.0
"""Threads, exceptions, chain elements and callbacks."""
from __future__ import annotations

from . import framework as fw
from .cases_kernel import CALLBACK, chain_entry, deliver, enable, open_event, user_event
from .cases_libc import A
from .cases_system import B, C
from .host import layout, mips

CASES, case = fw.collector()

SYSCALL = 0x0000000c
TCB_SIZE, TCB_FREE, TCB_USED = 0xc0, 0x1000, 0x4000
EPC, REGS = 0x88, 0x08


def move(rd, rs):
    return mips.addu(rd, rs, "zero")


def run(c, *items, limit=240):
    """A stub of our own words, the cache flushed for it."""
    code = c.m.stub(*items)
    A(c, 0x44)
    return c.m.fn(code, limit=limit)


def stops(c, fn, limit=30):
    try:
        fn(limit)
    except fw.Stuck:
        return True
    return False


@case("threads", "OpenTh writes the state, +4, PC, SP, FP and GP and nothing else", (0xb0, 0x0e))
def open_writes(c):
    """ "`OpenTh` writes only the block's state, the word at `+4` (`1000h`, as psx-spx says) and the saved PC, SP, FP and GP. Every other saved register, `SR` included, is what the block
    last held. A block never used since boot holds zeros" """
    table = c.m.u32(0x80000110)
    for n in range(1, layout.THREADS):
        block = c.m.read(table + n * TCB_SIZE, TCB_SIZE)
        c.expect(c.m.u32(table + n * TCB_SIZE) == TCB_FREE and block[4:] == bytes(TCB_SIZE - 4), block[4:] == bytes(TCB_SIZE - 4))
    for n in range(1, layout.THREADS):
        at = table + n * TCB_SIZE
        before = bytearray((TCB_FREE).to_bytes(4, "little") + bytes(c.rng.getrandbits(8) for _ in range(TCB_SIZE - 4)))
        c.m.write(at, bytes(before))
        pc, sp, gp = c.rng.getrandbits(32), c.rng.getrandbits(32), c.rng.getrandbits(32)
        B(c, 0x0e, pc, sp, gp)
        for offset, value in ((0, TCB_USED), (4, 0x1000), (EPC, pc), (REGS + 4 * 28, gp), (REGS + 4 * 29, sp), (REGS + 4 * 30, sp)):
            before[offset:offset + 4] = value.to_bytes(4, "little")
        after = c.m.read(at, TCB_SIZE)
        c.expect(after == bytes(before), after == bytes(before))


@case("exceptions", "SysEnqIntRP returns 0, SysDeqIntRP the element it removed or 0", (0xc0, 0x02), (0xc0, 0x03))
def queue_returns(c):
    """ "`SysEnqIntRP` returns 0. `SysDeqIntRP` returns the element's address when it removed it, else 0" """
    for priority in range(4):
        first, second = chain_entry(c), chain_entry(c)
        got = C(c, 0x02, priority, first), C(c, 0x02, priority, second)
        c.expect(got == (0, 0), got)
        got = C(c, 0x03, priority, first), C(c, 0x03, priority, first), C(c, 0x03, priority, second)
        c.expect(got == (first, 0, second), (got[0] == first, got[1], got[2] == second))


@case("exceptions", "an element with no handler has its verifier run and nothing else", (0xc0, 0x02))
def no_handler(c):
    entry = chain_entry(c)
    c.m.put32(entry + 4, 0)
    C(c, 0x0a, 3, 1)
    C(c, 0x02, 0, entry)
    c.m.write32(0x1f801074, c.m.read32(0x1f801074) | 1)
    c.m.interrupts_on()
    c.m.run(6)
    got = c.m.counter("irq_verifier"), c.m.counter("irq_handler")
    c.expect(got[0] >= 4 and got[1] == 0, got[1])


@case("exceptions", "an unresolved exception goes through the A0h table's entry 40h")
def unresolved(c):
    """ "reaches `SystemErrorUnresolvedException` through entry `40h` of the `A0h` table, so a program's patched entry is called" """
    record = c.m.data(bytes(4))
    patch = c.m.stub(mips.li("t0", record), mips.addiu("t1", "zero", 1), mips.sw("t1", 0, "t0"), mips.branch(-1), mips.NOP)
    for n, fault in enumerate((c.m.helper("do_break"), c.m.helper("do_overflow"))):
        c.m.restore()
        c.m.put32(record, 0)
        c.m.write(patch, mips.words(mips.li("t0", record), mips.addiu("t1", "zero", 1), mips.sw("t1", 0, "t0"), mips.branch(-1), mips.NOP))
        c.m.put32(0x80000200 + 4 * 0x40, patch)
        A(c, 0x44)
        stopped = stops(c, lambda limit: c.m.fn(fault, limit=limit))
        c.expect(stopped and c.m.u32(record) == 1, (stopped, c.m.u32(record)))


@case("exceptions", "break 1800h and 1C00h deliver F0000010h,1000h and stop")
def divide_breaks(c):
    """psx-spx: "BRK(1C00h) - Division by zero", "BRK(1800h) - Division overflow ... redirect them to SystemErrorUnresolvedException" """
    for code in (0x1800, 0x1c00):
        c.m.restore()
        enable(c, open_event(c, 0xf0000010, 0x1000, CALLBACK, c.m.helper("counter_cb")))
        at = c.m.stub(code << 6 | 0x0d, mips.jr("ra"), mips.NOP)
        A(c, 0x44)
        stopped = stops(c, lambda limit: c.m.fn(at, limit=limit))
        c.expect(stopped and c.m.counter("callback") == 1, (stopped, c.m.counter("callback")))


@case("exceptions", "k1 survives syscalls, kernel calls and interrupts")
def k1(c):
    """ "`k1` (R27) survives interrupts, `syscall` and kernel calls, and some software counts on it" """
    C(c, 0x0a, 3, 1)
    enable(c, open_event(c, 0xf2000003, 2, CALLBACK, c.m.helper("counter_cb")))
    c.m.write32(0x1f801074, c.m.read32(0x1f801074) | 1)
    for _ in range(3):
        value = c.rng.getrandbits(32)
        before = c.m.counter("callback")
        got = run(c, mips.addiu("sp", "sp", -32), mips.sw("ra", 28, "sp"), mips.li("k1", value),
                  mips.addiu("a0", "zero", 2), SYSCALL, mips.NOP,
                  mips.addiu("t2", "zero", 0xc0), mips.jalr("t2"), mips.addiu("t1", "zero", 0x04),
                  mips.li("t0", 0x100000), mips.addiu("t0", "t0", -1), 0x1500fffe, mips.NOP,     # bnez t0, the line above
                  mips.addiu("a0", "zero", 1), SYSCALL, mips.NOP,
                  move("v0", "k1"), mips.lw("ra", 28, "sp"), mips.NOP, mips.jr("ra"), mips.addiu("sp", "sp", 32), limit=600)
        c.expect(got == value and c.m.counter("callback") > before, (got == value, c.m.counter("callback") > before))


@case("exceptions", "the byte at 80h is zero")
def byte_80(c):
    """ "At least one program passes address `80h` as a pointer to the drive's mode byte ... so it holds `00h`" """
    c.expect(c.m.u8(0x80000080) == 0, c.m.u8(0x80000080))


def recorder(c):
    """A callback that stores gp, sp and SR."""
    out = c.m.data(bytes(16))
    code = c.m.stub(mips.li("t0", out), mips.sw("gp", 0, "t0"), mips.sw("sp", 4, "t0"), mips.mfc0("t1", 12), mips.NOP, mips.jr("ra"),
                    mips.sw("t1", 8, "t0"))
    A(c, 0x44)
    return code, out


@case("events", "a program's own DeliverEvent runs the callback on its stack, with its gp and SR", (0xb0, 0x07))
def own_callback(c):
    """ "Delivered for a program's own `DeliverEvent`, it runs on the caller's stack with the caller's `gp` and `SR`" """
    cls, spec = user_event(c)
    code, out = recorder(c)
    enable(c, open_event(c, cls, spec, CALLBACK, code))
    for on in (False, True):
        c.m.syscall(2 if on else 1)
        gp = c.rng.getrandbits(32)
        run(c, mips.addiu("sp", "sp", -32), mips.sw("ra", 28, "sp"), mips.sw("gp", 24, "sp"), mips.li("gp", gp), mips.li("a0", cls),
            mips.li("a1", spec), mips.addiu("t2", "zero", 0xb0), mips.jalr("t2"), mips.addiu("t1", "zero", 0x07), mips.lw("gp", 24, "sp"),
            mips.lw("ra", 28, "sp"), mips.NOP, mips.jr("ra"), mips.addiu("sp", "sp", 32))
        seen_gp, seen_sp, sr = c.m.u32(out), c.m.u32(out + 4), c.m.u32(out + 8)
        c.expect(seen_gp == gp and seen_sp & 0x1fffffff >= 0x10000 and bool(sr & 1) == on, (seen_gp == gp, bool(sr & 1)))


@case("events", "a callback from an interrupt runs in kernel memory, interrupts off, gp not the program's")
def interrupt_callback(c):
    """ "Delivered by the kernel from an interrupt, it runs on a stack in kernel memory, with interrupts off and `gp` not the program's" """
    C(c, 0x0a, 3, 1)
    code, out = recorder(c)
    enable(c, open_event(c, 0xf2000003, 2, CALLBACK, code))
    c.m.write32(0x1f801074, c.m.read32(0x1f801074) | 1)
    c.m.interrupts_on()
    gp = c.rng.getrandbits(32) | 1
    run(c, mips.sw("gp", -8, "sp"), mips.li("gp", gp), mips.li("t0", 0x100000), mips.addiu("t0", "t0", -1), 0x1500fffe, mips.NOP,
        mips.lw("gp", -8, "sp"), mips.NOP, mips.jr("ra"), mips.NOP, limit=600)
    seen_gp, seen_sp, sr = c.m.u32(out), c.m.u32(out + 4), c.m.u32(out + 8)
    c.expect(seen_sp & 0x1fffffff < 0x10000, seen_sp & 0x1fffffff < 0x10000)
    c.expect(sr & 1 == 0, sr & 1)
    c.expect(seen_gp != gp, seen_gp != gp)


@case("events", "DeliverEvent may be called from inside a callback", (0xb0, 0x07))
def nested(c):
    """ "A callback-mode event's function runs at once, from inside `DeliverEvent`, which may be called again from inside it" """
    cls, spec = user_event(c)
    enable(c, open_event(c, cls, spec, CALLBACK, c.m.helper("counter_cb")))
    record = c.m.data(bytes(4))
    outer = c.m.stub(mips.addiu("sp", "sp", -32), mips.sw("ra", 28, "sp"), mips.li("a0", cls), mips.li("a1", spec),
                     mips.addiu("t2", "zero", 0xb0), mips.jalr("t2"), mips.addiu("t1", "zero", 0x07), mips.li("t0", record),
                     mips.addiu("t1", "zero", 1), mips.sw("t1", 0, "t0"), mips.lw("ra", 28, "sp"), mips.NOP, mips.jr("ra"),
                     mips.addiu("sp", "sp", 32))
    A(c, 0x44)
    enable(c, open_event(c, cls ^ 2, spec, CALLBACK, outer))
    deliver(c, cls ^ 2, spec)
    got = c.m.counter("callback"), c.m.u32(record)
    c.expect(got == (1, 1), got)
