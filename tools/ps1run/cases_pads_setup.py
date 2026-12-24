# SPDX-License-Identifier: MPL-2.0
"""What the pad calls return and change: one check a call."""
from __future__ import annotations

from . import framework as fw
from .cases_pads import PRIORITY_2, chain_length, irq_state, pads, TYPES
from .cases_system import B, C, I_MASK
from .host import mips

CASES, case = fw.collector()

I_STAT = 0x1f801070


def spy(c, priority: int, acknowledge: bool):
    """A program's chain element: counts its verifier's calls and those that found the vertical blank still raised; acknowledge: its handler does."""
    calls, raised = c.m.alloc(4), c.m.alloc(4)
    verifier = c.m.stub(mips.li("t0", calls), mips.lw("t1", 0, "t0"), mips.NOP, mips.addiu("t1", "t1", 1), mips.sw("t1", 0, "t0"),
                        mips.li("t0", I_STAT), mips.lw("v0", 0, "t0"), mips.li("t0", raised), mips.andi("v0", "v0", 1), mips.lw("t1", 0, "t0"),
                        mips.NOP, mips.addu("t1", "t1", "v0"), mips.sw("t1", 0, "t0"), mips.jr("ra"), mips.NOP)
    handler = 0
    if acknowledge:
        handler = c.m.stub(mips.li("t0", I_STAT), mips.addiu("t1", "zero", -2), mips.sw("t1", 0, "t0"), mips.jr("ra"), mips.NOP)
    element = c.m.alloc(16)
    c.m.put32(element, 0, handler, verifier, 0)
    C(c, 0x02, priority, element)
    return calls, raised


@case("pads", "11: the pad calls' returns, SR and I_MASK", (0xb0, 0x12), (0xb0, 0x13), (0xb0, 0x14))
def returns(c):
    """"InitPAD2 returns 1 and StartPAD2 returns 1. InitPAD2 changes neither SR nor I_MASK"; "StartPAD2 returns with interrupts enabled ...: SR bit 0
    and bit 10 set. It unmasks the vertical blank"; "StopPAD2 also returns with interrupts enabled (from a state with them off, and when the pads
    were never started). It leaves I_MASK bit 0 set after StartPAD2; when the pads were never started it leaves the bit as it found it, clear or
    set"."""
    one, two = c.m.alloc(0x22), c.m.alloc(0x22)
    c.m.write32(I_MASK, 0)
    sr = c.m.status_register()
    got = B(c, 0x12, one, 0x22, two, 0x22)
    c.expect(got == 1 and c.m.status_register() == sr and c.m.read32(I_MASK) & 0x7ff == 0, got)
    for bit in (0, 1, 0):                                                     # never started
        c.m.write32(I_MASK, bit)
        B(c, 0x14)
        got = c.m.read32(I_MASK) & 1
        c.expect(irq_state(c) == (True, True) and got == bit, got)
    c.m.syscall(1)
    got = B(c, 0x13)
    c.expect(got == 1 and irq_state(c) == (True, True) and c.m.read32(I_MASK) & 1, got)
    c.m.syscall(1)
    B(c, 0x14)
    c.expect(irq_state(c) == (True, True) and c.m.read32(I_MASK) & 1)


@case("pads", "11: StartPAD2 puts one element on priority 2", (0xb0, 0x13), (0xb0, 0x14))
def element(c):
    """"StartPAD2 puts one element on the exception chain of priority 2 (chain head at 100h); StopPAD2 takes it off. A second StartPAD2 adds no
    second element"."""
    pads(c)
    before = chain_length(c, PRIORITY_2), chain_length(c, 1)
    for _ in range(2):
        B(c, 0x13)
        now = chain_length(c, PRIORITY_2), chain_length(c, 1)
        c.expect(now == (before[0] + 1, before[1]))
    B(c, 0x14)
    c.expect((chain_length(c, PRIORITY_2), chain_length(c, 1)) == before)


@case("pads", "11: StartPAD2 and StopPAD2 set the vertical blank's flag", (0xb0, 0x13), (0xb0, 0x14), (0xc0, 0x0a))
def counter_flag(c):
    """"StartPAD2 sets the vertical blank's flag of ChangeClearRCnt (t = 3) to 0, and StopPAD2 sets it back to 1"."""
    pads(c)
    for _ in range(2):
        B(c, 0x13)
        old = C(c, 0x0a, 3, 0)
        c.expect(old == 0, old)
        B(c, 0x14)
        old = C(c, 0x0a, 3, 1)
        c.expect(old == 1, old)


@case("pads", "11: ChangeClearPAD returns the flag it replaces", (0xb0, 0x5b), (0xb0, 0x15), (0xb0, 0x4a), (0xb0, 0x4b))
def flag(c):
    """"The flag is 0 at hand-off; StartPAD2 (so PAD_init2 too) and StartCARD2 set it to 1; InitPAD2, InitCARD2 and a StopPAD2 of pads never started
    leave it. StopPAD2 after StartPAD2 leaves it 1"."""
    def quiet():
        """Pads off and interrupts off: with the flag 0 and pads running nothing would acknowledge the blank."""
        B(c, 0x14)
        c.m.syscall(1)

    def check(want, put=0):
        got = B(c, 0x5b, put)
        c.expect(got == want, got)
    check(0)
    pads(c)
    B(c, 0x14)
    B(c, 0x4a, 0)
    check(0, 1)
    check(1, 0)
    B(c, 0x13)
    B(c, 0x14)
    check(1)
    for start in ((0x13,), (0x15, TYPES[0], 0, 0, 0), (0x4b,)):
        quiet()
        B(c, 0x5b, 0)
        B(c, *start)
        check(1, 1)
    quiet()
    B(c, 0x5b, 7)
    pads(c)
    B(c, 0x4a, 0)
    check(7, 7)


@case("pads", "11: ChangeClearPAD decides who acknowledges the blank", (0xb0, 0x5b))
def acknowledges(c):
    """"While it is 1 the pad handler acknowledges the vertical blank in I_STAT, so a handler of priority 3 is still called but finds bit 0 clear.
    With 0 the bit is still set when that handler runs, and something must acknowledge it"."""
    for value in (1, 0):
        c.m.restore()
        pads(c)
        B(c, 0x13)
        calls, raised = spy(c, 3, acknowledge=True)
        B(c, 0x5b, value)
        c.m.run(8)
        seen, found = c.m.u32(calls), c.m.u32(raised)
        c.expect(seen > 3)
        c.expect((found == 0) if value else (found > 3), bool(found))


@case("pads", "11: the timer handler's acknowledge ends the exception", (0xc0, 0x0a), (0xc0, 0x02))
def timer_ends(c):
    """"A vertical blank the timer handler acknowledges itself (ChangeClearRCnt(3, 1), the state at hand-off) ends the exception there: handlers of
    priority 2 and 3 are not called for it. With the flag at 0 they are"."""
    c.m.write32(I_MASK, 1)
    second, third = spy(c, 2, acknowledge=False), spy(c, 3, acknowledge=True)
    c.m.interrupts_on()
    c.m.run(8)
    c.expect(c.m.u32(second[1]) == 0 and c.m.u32(third[1]) == 0)
    C(c, 0x0a, 3, 0)
    c.m.run(8)
    c.expect(c.m.u32(second[1]) > 3 and c.m.u32(third[1]) > 3)
