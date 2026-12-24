# SPDX-License-Identifier: MPL-2.0
"""What real programs tripped over: rewritten code, root counters, long card names, a kernel word they write, the card slot."""
from __future__ import annotations

from . import framework as fw
from .cases_card import READ, call, create, path, start
from .cases_patches import call_of, card_slot_address, handler, interrupts, kernel_goes_on, read_words, slot_routine, usable, write_code
from .cases_system import A, B
from .host import mips

CASES, case = fw.collector()


# ---- a recompiling core ----
@case("handoff", "the program runs after boot, and FlushCache makes rewritten code take effect", (0xa0, 0x44), drc=True)
def flush_cache(c):
    at = c.m.stub(mips.jr("ra"), mips.addiu("v0", "zero", 1))
    for value in (1, 2, 3):
        c.m.put32(at, mips.jr("ra"), mips.addiu("v0", "zero", value))
        A(c, 0x44)
        c.expect(c.m.fn(at) == value)


# ---- the three root counters at hand-off ----
@case("handoff", "root counters 0, 1 and 2 count, with mode bits 0-9 and target zero", drc=True)
def counters_count(c):
    for base in (0x1f801100, 0x1f801110, 0x1f801120):
        c.expect(c.m.read16(base + 4) & 0x3ff == 0)
        c.expect(c.m.read16(base + 8) == 0)
        first = c.m.read16(base)
        c.m.run(1)
        c.expect(c.m.read16(base) != first)


# ---- a name of 20 characters fills the field, and its NUL is the attribute's first byte ----
@case("card", "names of 19 and 20 characters: the entry, and open with the name it gives", (0xb0, 0x42), (0xb0, 0x43), drc=True)
def long_names(c):
    start(c)
    first, second, third = (name + bytes(c.rng.choice(b"ABCDEFGHJK0123456789") for _ in range(length - len(name)))
                            for name, length in ((b"BESLUS-A", 20), (b"BESLUS-B", 19), (b"BESLUS-C", 20)))
    for name in (first, second, third):
        create(c, name)
    entry = c.m.alloc(64)

    def judge(got, name):
        """One entry: the call's answer, the word at +14h, and the name at +0 passed straight back to open."""
        c.expect(got == entry)
        c.expect(c.m.u32(entry + 0x14) == (0 if len(name) == 20 else 0x50))
        given = c.m.string(entry, 32)
        fd = call(c, 0xb0, 0x32, path(c, given), READ)
        c.expect(given == name and fd < 16)
        call(c, 0xb0, 0x36, fd)

    judge(call(c, 0xb0, 0x42, path(c, b"*"), entry), first)          # firstfile2, 20
    for name in (second, third):
        judge(call(c, 0xb0, 0x43, entry), name)                     # nextfile, 19 and 20
    judge(call(c, 0xb0, 0x42, path(c, second), entry), second)      # firstfile2, 19


# ---- a program writes 1 to 80000520h in play ----
@case("patches", "a write to 80000520h: interrupts and calls go on", boot="fresh", drc=True)
def word_520(c):
    events = interrupts(c)
    kernel_goes_on(c, events)
    c.m.put32(0x80000520, 1)
    for _ in range(3):
        c.m.run(2)
        kernel_goes_on(c, events)               # vertical blanks still arrive, and a syscall comes back
    c.expect(c.m.u32(0x80000520) == 1)          # the word is the program's now: nothing of the kernel's lies in it


# ---- InitCARD2 writes the card slot whole, whatever it held ----
@case("patches", "InitCARD2 writes all three words of the card slot over a program's own", (0xb0, 0x4a), boot="fresh", drc=True)
def card_slot_written_whole(c):
    h = handler(c)
    routine, _, _ = slot_routine(c)
    written = []
    for held in ([0, 0, 0], call_of(routine), [0x25080001] * 3):      # zeros, a hook of the program's, any other words
        write_code(c, h + 0x70, held)
        B(c, 0x4a, 0)
        words = read_words(c, h + 0x70, 3)
        c.expect(usable(card_slot_address(c)))
        c.expect(words[2] == 0)
        written.append(words)
    c.expect(written[0] == written[1] == written[2])
    B(c, 0x4b)                                                         # StartCARD2 and StopCARD2 leave the slot as it is
    B(c, 0x4c)
    c.expect(read_words(c, h + 0x70, 3) == written[0])
