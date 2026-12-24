# SPDX-License-Identifier: MPL-2.0
"""Events, threads and exceptions (psx-spx, "BIOS Event Functions", "BIOS Thread Functions", "BIOS Interrupt/Exception Handling")."""
from __future__ import annotations

from . import framework as fw
from .cases_system import B, C, I_MASK
from .host import layout, mips

CASES, case = fw.collector()

CALLBACK, READY = 0x1000, 0x2000
MAIN_THREAD = 0xff000000


def open_event(c, cls, spec, mode=READY, func=0):
    return B(c, 0x08, cls, spec, mode, func)


def enable(c, event):
    return B(c, 0x0c, event)


def test_event(c, event):
    return B(c, 0x0b, event)


def deliver(c, cls, spec):
    B(c, 0x07, cls, spec)


def user_event(c):
    return 0xf3000000 | c.rng.randrange(1, 0x100), 1 << c.rng.randrange(16)


def is_handle(value):
    return 0xf1000000 <= value < 0xf1000000 + layout.EVENTS


def ready_event(c):
    cls, spec = user_event(c)
    event = open_event(c, cls, spec)
    enable(c, event)
    return cls, spec, event


# ---- events ----
@case("events", "OpenEvent gives distinct handles from F1000000h", (0xb0, 0x08))
def open_handles(c):
    seen = []
    for _ in range(4):
        event = open_event(c, *user_event(c))
        c.expect(is_handle(event) and event not in seen, event)
        seen.append(event)


@case("events", "11 event blocks are free at hand-off", (0xb0, 0x08))
def free_events(c):
    opened = 0
    while opened <= layout.EVENTS and open_event(c, *user_event(c)) != 0xffffffff:
        opened += 1
    c.expect(opened == layout.EVENTS - 5, opened)                             # the CD-ROM functions hold five


@case("events", "a new event is disabled", (0xb0, 0x0b))
def disabled(c):
    for _ in range(3):
        cls, spec = user_event(c)
        event = open_event(c, cls, spec)
        deliver(c, cls, spec)
        got = test_event(c, event)
        c.expect(got == 0, got)
        enable(c, event)
        got = test_event(c, event)
        c.expect(got == 0, got)                                               # nothing delivered while it was off


@case("events", "DeliverEvent readies an enabled event once", (0xb0, 0x07), (0xb0, 0x0b), (0xb0, 0x0c))
def delivered(c):
    for _ in range(4):
        cls, spec, event = ready_event(c)
        deliver(c, cls, spec)
        got = test_event(c, event), test_event(c, event)
        c.expect(got == (1, 0), got)
        B(c, 0x09, event)


@case("events", "class and spec must both match", (0xb0, 0x07))
def match(c):
    for _ in range(3):
        cls, spec, event = ready_event(c)
        deliver(c, cls ^ 1, spec)
        deliver(c, cls, spec ^ 0x8000 if spec != 0x8000 else 1)
        got = test_event(c, event)
        c.expect(got == 0, got)
        B(c, 0x09, event)


@case("events", "a callback event runs its function and stays busy", (0xb0, 0x07))
def callback(c):
    cls, spec = user_event(c)
    event = open_event(c, cls, spec, CALLBACK, c.m.helper("counter_cb"))
    enable(c, event)
    for n in (1, 2, 3):
        deliver(c, cls, spec)
        got = c.m.counter("callback"), test_event(c, event)
        c.expect(got == (n, 0), got)


@case("events", "UnDeliverEvent takes a ready event back", (0xb0, 0x20))
def undeliver(c):
    for _ in range(3):
        cls, spec, event = ready_event(c)
        deliver(c, cls, spec)
        B(c, 0x20, cls, spec)
        got = test_event(c, event)
        c.expect(got == 0, got)
        deliver(c, cls, spec)
        got = test_event(c, event)
        c.expect(got == 1, got)                                               # still enabled
        B(c, 0x09, event)


@case("events", "DisableEvent stops delivery", (0xb0, 0x0d))
def disable(c):
    for _ in range(3):
        cls, spec, event = ready_event(c)
        B(c, 0x0d, event)
        deliver(c, cls, spec)
        enable(c, event)
        got = test_event(c, event)
        c.expect(got == 0, got)
        B(c, 0x09, event)


@case("events", "CloseEvent frees the block", (0xb0, 0x09))
def close(c):
    held = [open_event(c, *user_event(c)) for _ in range(layout.EVENTS - 5)]
    for event in c.rng.sample(held, 4):
        B(c, 0x09, event)
        again = open_event(c, *user_event(c))
        c.expect(again == event, again == event)


@case("events", "Enable, Disable and Close return 1 for any handle", (0xb0, 0x09), (0xb0, 0x0c), (0xb0, 0x0d))
def always_one(c):
    for handle in (0xf1000000 | layout.EVENTS - 1, 0xf1000000 | 7):
        for number in (0x0c, 0x0d, 0x09):
            got = B(c, number, handle)
            c.expect(got == 1, got)


@case("events", "WaitEvent: 0 when disabled, 1 when ready", (0xb0, 0x0a))
def wait(c):
    cls, spec = user_event(c)
    event = open_event(c, cls, spec)
    got = B(c, 0x0a, event)
    c.expect(got == 0, got)
    enable(c, event)
    deliver(c, cls, spec)
    got = B(c, 0x0a, event), test_event(c, event)
    c.expect(got == (1, 0), got)


def interrupting(c, mask_bit):
    c.m.write32(I_MASK, c.m.read32(I_MASK) | 1 << mask_bit)
    c.m.interrupts_on()


@case("events", "the vertical blank delivers F2000003h,2")
def vblank_event(c):
    C(c, 0x0a, 3, 1)
    enable(c, open_event(c, 0xf2000003, 2, CALLBACK, c.m.helper("counter_cb")))
    interrupting(c, 0)
    before = c.m.counter("callback")
    c.m.run(20)
    got = c.m.counter("callback") - before
    c.expect(18 <= got <= 21, 18 <= got <= 21)


@case("events", "timer interrupts deliver F2000000h to F2000002h")
def timer_events(c):
    # Timer 2 with flag bit 0 set: with it clear the mode gets bit 8, a clock setting one of the cores does not count with.
    for t, reload, flags in ((0, 0x8000, 0x1000), (1, 0x40, 0x1000), (2, 0x8000, 0x1001)):
        c.m.restore()
        C(c, 0x0a, t, 1)
        enable(c, open_event(c, 0xf2000000 | t, 2, CALLBACK, c.m.helper("counter_cb")))
        B(c, 0x02, t, reload, flags)
        B(c, 0x04, t)
        c.m.interrupts_on()
        c.m.run(4)
        c.expect(c.m.counter("callback") >= 2)


@case("events", "an unknown syscall delivers F0000010h,4000h")
def unknown_syscall(c):
    enable(c, open_event(c, 0xf0000010, 0x4000, CALLBACK, c.m.helper("counter_cb")))
    for n, number in enumerate((4, 5, c.rng.randrange(6, 1 << 16), 0xffffffff), 1):
        c.m.syscall(number)
        got = c.m.counter("callback")
        c.expect(got == n, got)


# ---- threads ----
def open_thread(c, pc, gp=0):
    return B(c, 0x0e, pc, c.m.alloc(512) + 480, gp)


@case("threads", "OpenTh: three free handles from FF000000h", (0xb0, 0x0e))
def open_threads(c):
    got = [open_thread(c, c.m.helper("thread_fn")) for _ in range(layout.THREADS)]
    for i in range(layout.THREADS - 1):
        c.expect(got[i] == MAIN_THREAD | i + 1, got[i])
    c.expect(got[-1] == 0xffffffff, got[-1])


@case("threads", "ChangeTh runs the other thread and comes back with 1", (0xb0, 0x10))
def change_thread(c):
    handle = open_thread(c, c.m.helper("thread_fn"))
    for n in (1, 2, 3):
        got = B(c, 0x10, handle), c.m.counter("thread_runs")
        c.expect(got == (1, n), got)                                          # each switch goes on where it left off


@case("threads", "OpenTh sets PC, SP, FP and GP", (0xb0, 0x0e), (0xb0, 0x10))
def thread_registers(c):
    for _ in range(3):
        c.m.restore()
        out = c.m.alloc(16)
        back = mips.words(mips.li("t0", out), mips.sw("sp", 0, "t0"), mips.sw("gp", 4, "t0"), mips.sw("fp", 8, "t0"), mips.li("a0", MAIN_THREAD),
                          mips.addiu("t2", "zero", 0xb0), mips.jalr("t2"), mips.addiu("t1", "zero", 0x10), mips.branch(-1), mips.NOP)
        code = c.m.data(back)
        stack, gp = 0x8009c000 + 8 * c.rng.randrange(256), c.rng.getrandbits(32)
        B(c, 0x10, B(c, 0x0e, code, stack, gp))
        got = c.m.u32(out), c.m.u32(out + 4), c.m.u32(out + 8)
        c.expect(got == (stack, gp, stack), got)


@case("threads", "CloseTh returns 1 and frees the block", (0xb0, 0x0f))
def close_thread(c):
    held = [open_thread(c, c.m.helper("thread_fn")) for _ in range(layout.THREADS - 1)]
    for handle in c.rng.sample(held, len(held)):
        got = B(c, 0x0f, handle), B(c, 0x0f, handle)
        c.expect(got == (1, 1), got)
        again = open_thread(c, c.m.helper("thread_fn"))
        c.expect(again == handle, again == handle)


# ---- exceptions ----
@case("exceptions", "EnterCriticalSection returns 1 only when interrupts were on")
def critical(c):
    c.m.syscall(2)
    got = c.m.syscall(1), c.m.syscall(1)
    c.expect(got == (1, 0), got)
    c.m.syscall(2)
    got = c.m.syscall(1)
    c.expect(got == 1, got)


@case("exceptions", "ExitCriticalSection sets SR bits 2 and 10")
def exit_critical(c):
    c.m.syscall(1)
    off = c.m.status_register()
    c.expect(off & 0x401 == 0, off & 0x401)
    c.m.syscall(2)
    on = c.m.status_register()
    c.expect(on & 0x401 == 0x401, on & 0x401)                                 # bit 2 moves to bit 0 on the way out


@case("exceptions", "syscall 0 changes nothing")
def nothing_syscall(c):
    before = c.m.status_register()
    c.m.syscall(0)
    after = c.m.status_register()
    c.expect(before == after, before == after)


@case("exceptions", "registers survive interrupts")
def registers(c):
    C(c, 0x0a, 3, 1)
    enable(c, open_event(c, 0xf2000003, 2, CALLBACK, c.m.helper("counter_cb")))
    interrupting(c, 0)
    for _ in range(3):
        before = c.m.counter("callback")
        got = c.m.fn(c.m.helper("registers_survive"), 2000000, limit=600)
        c.expect(got == 0 and c.m.counter("callback") > before, got)


def chain_entry(c):
    entry = c.m.alloc(16)
    c.m.put32(entry, 0, c.m.helper("irq_handler"), c.m.helper("irq_verifier"), 0)
    return entry


@case("exceptions", "SysEnqIntRP: the handler gets what the verifier returned", (0xc0, 0x02))
def enqueue(c):
    for priority in (0, 1, 3):
        c.m.restore()
        C(c, 0x0a, 3, 1)
        C(c, 0x02, priority, chain_entry(c))
        interrupting(c, 0)
        c.m.run(6)
        calls, sum_ = c.m.counter("irq_verifier"), c.m.counter("irq_handler")
        if priority == 0:
            c.expect(calls >= 4 and sum_ == 7 * calls, sum_ == 7 * calls)
        else:
            c.expect(sum_ == 7 * calls, sum_ == 7 * calls)                    # a handler further up may take the interrupt first


@case("exceptions", "SysDeqIntRP removes the newest entry", (0xc0, 0x03))
def dequeue(c):
    C(c, 0x0a, 3, 1)
    for _ in range(3):
        entry = chain_entry(c)
        C(c, 0x02, 0, entry)
        C(c, 0x03, 0, entry)
    interrupting(c, 0)
    c.m.run(6)
    got = c.m.counter("irq_verifier")
    c.expect(got == 0, got)


def hook(c):
    """A hook (HookEntryInt) that acknowledges the vertical blank, counts, and returns from the exception."""
    count = c.m.data(bytes(4))
    code = c.m.stub(mips.li("t0", 0x1f801070), mips.li("t1", 0xfffffffe), mips.sw("t1", 0, "t0"), mips.li("t0", count), mips.lw("t1", 0, "t0"),
                    mips.NOP, mips.addiu("t1", "t1", 1), mips.sw("t1", 0, "t0"), mips.addiu("t2", "zero", 0xb0), mips.jalr("t2"),
                    mips.addiu("t1", "zero", 0x17), mips.branch(-1), mips.NOP)
    buf = c.m.alloc(48)
    c.m.put32(buf, code, c.m.alloc(1024) + 1000, 0, *([0] * 9))
    C(c, 0x0a, 3, 0)
    B(c, 0x5b, 0)
    B(c, 0x19, buf)
    return count


@case("exceptions", "HookEntryInt runs the hook, which leaves by ReturnFromException", (0xb0, 0x17), (0xb0, 0x19))
def hook_entry(c):
    count = hook(c)
    interrupting(c, 0)
    for _ in range(3):
        before = c.m.u32(count)
        c.m.run(5)
        got = c.m.u32(count) - before
        c.expect(3 <= got <= 6, 3 <= got <= 6)


@case("exceptions", "ResetEntryInt takes the hook out", (0xb0, 0x18))
def reset_entry(c):
    count = hook(c)
    interrupting(c, 0)
    c.m.run(5)
    ran = c.m.u32(count)
    C(c, 0x0a, 3, 1)
    at = B(c, 0x18)
    c.expect(ran >= 3 and at != 0, at != 0)
    before = c.m.u32(count)
    c.m.run(5)
    c.expect(c.m.u32(count) == before)


def _crash(helper):
    def fn(c):
        enable(c, open_event(c, 0xf0000010, 0x1000, CALLBACK, c.m.helper("counter_cb")))
        stopped = False
        try:
            c.m.fn(c.m.helper(helper), limit=30)
        except fw.Stuck:
            stopped = True
        c.expect(c.m.counter("callback") >= 1)
        c.expect(stopped)                                                     # SystemError: the kernel does not go back
    return fn


case("exceptions", "a break delivers F0000010h,1000h and stops")(_crash("do_break"))
case("exceptions", "an overflow delivers F0000010h,1000h and stops")(_crash("do_overflow"))
