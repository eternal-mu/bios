# SPDX-License-Identifier: MPL-2.0
"""Programs that patch the kernel's code: one check a patch. Each check does the reads and writes a
program's patch does, with the words psx-spx "BIOS Patches" lists where the patch writes code, calls FlushCache, and judges what a program would
notice. A patch stays until reset, so each starts from a boot of its own; a machine that hangs or dies fails that check and no other."""
from __future__ import annotations

from . import framework as fw
from .cases_card import FRAME, call
from .cases_card_events import classes, cleared, counter, fired, mark_written
from .cases_kernel import CALLBACK, enable, open_event, open_thread
from .cases_pads import held, pads, state
from .cases_system import A, B, C
from .host import layout, mips

CASES, case = fw.collector()


def patch(name):
    return case("patches", name, boot="fresh")


# ---- the two addresses a program takes from the tables ----
def handler(c) -> int:
    """H: the word of entry C0:06."""
    return c.m.u32(B(c, 0x56) + 0x18)
I_MASK = 0x1f801074


def write_code(c, at: int, words) -> None:
    """Words into memory as a program stores them, then FlushCache. A program is never half way through the handler it is writing; the runner
    writes from outside the processor, which may have stopped inside one, so no interrupt is let in until the store is done."""
    mask = c.m.read16(I_MASK)
    c.m.write16(I_MASK, 0)
    c.m.put32(at, *words)
    A(c, 0x44)
    c.m.write16(I_MASK, mask)


def read_words(c, at: int, n: int):
    return [c.m.u32(at + 4 * i) for i in range(n)]


def parts(address: int):
    """(upper, lower) for a lui and a signed offset."""
    return (address + 0x8000) >> 16, address & 0xffff


def call_of(address: int):
    """The three words a program writes to call its routine: lui v0 / addiu v0 / jalr v0."""
    upper, lower = parts(address)
    return [mips.lui("v0", upper), mips.addiu("v0", "v0", lower), mips.jalr("v0")]


# ---- what the program is doing while a patch is in place ----
SPIN = 400000                           # loops of three instructions: a few frames
CHANGED = [n for n in range(1, 32) if n not in (4, 5, 26)]     # a0 counts, a1 holds the buffer, k0 is the kernel's
HI, LO = 0x5a00a0a0, 0x5a00b0b0


def value_of(n: int) -> int:
    return 0x5a000000 | n * 0x0101


def registers_stub(c):
    """A routine (a0 = loops, a1 = 256 bytes) that gives every register but k0 a value, sp, gp and k1 too, spins with interrupts as they are,
    and stores what each then holds."""
    keep = [31, 29, 28, 30] + list(range(16, 24))
    words = [mips.sw(mips.REGS[n], 0x100 + 4 * i, "a1") for i, n in enumerate(keep)]
    words += mips.li("v0", HI) + [mips.mthi("v0")] + mips.li("v0", LO) + [mips.mtlo("v0")]
    for n in CHANGED:
        words += mips.li(mips.REGS[n], value_of(n))
    words += [mips.addiu("a0", "a0", -1), mips.bgtz("a0", -2), mips.NOP]
    words += [mips.sw(mips.REGS[n], 4 * n, "a1") for n in range(1, 32) if n != 26]
    words += [mips.mfhi("v0"), mips.sw("v0", 0x80, "a1"), mips.mflo("v0"), mips.sw("v0", 0x84, "a1")]
    words += [mips.lw(mips.REGS[n], 0x100 + 4 * i, "a1") for i, n in enumerate(keep)]
    return c.m.stub(*words, mips.jr("ra"), mips.NOP)


def registers_survive(c, loops: int = SPIN) -> None:
    """One input: every value was still there after the spin."""
    at = c.m.alloc(0x140)
    c.m.fn(registers_stub(c), loops, at)
    got = read_words(c, at, 0x22)
    lost = [n for n in CHANGED if got[n] != value_of(n)]
    lost += [name for name, ok in (("a0", got[4] == 0), ("a1", got[5] == at), ("hi", got[32] == HI), ("lo", got[33] == LO)) if not ok]
    c.expect(not lost)


def interrupts(c, period: int = 0x2000):
    """Timer 2 every `period` cycles and the vertical blank, each counted by a callback event of its own: (timer count, blank count) words."""
    C(c, 0x0a, 2, 1)
    timer, blank = counter(c, 0xf2000002, 2), counter(c, 0xf2000003, 2)
    B(c, 0x02, 2, period, 0x1001)
    B(c, 0x04, 2)
    B(c, 0x04, 3)
    c.m.interrupts_on()
    return timer, blank


def kernel_goes_on(c, events) -> None:
    """Interrupts, events, the two syscalls and ordinary calls, with the registers watched."""
    timer, blank = events
    before = c.m.u32(timer), c.m.u32(blank)
    registers_survive(c)
    c.expect(c.m.u32(timer) - before[0] >= 20)
    c.expect(c.m.u32(blank) - before[1] >= 1)
    c.expect(c.m.syscall(1) == 1)
    c.expect(c.m.syscall(2) is not None and c.m.syscall(1) == 1)
    c.m.syscall(2)
    c.expect(A(c, 0x1b, c.m.cstr("reliable")) == 8)


# ---- row 1: patch_missing_cop0r13_in_exception_handler ----
ENTRY_COPY = [0x00000000, 0x00000000, 0x241a0100, 0x8f5a0008, 0x00000000, 0x8f5a0000, 0x00000000,
              0x235a0008, 0xaf410004, 0xaf420008, 0xaf43000c, 0xaf5f007c, 0x40026800, 0x00000000]


@patch("row 1: the entry block copied over")
def entry_block(c):
    write_code(c, handler(c), ENTRY_COPY)
    kernel_goes_on(c, interrupts(c))


@patch("row 1: the same without the copy")
def entry_block_unpatched(c):
    kernel_goes_on(c, interrupts(c))


@patch("row 1: interrupts among GTE commands leave the FIFO whole")
def gte_step(c):
    words = [mips.addiu("t4", "zero", 4096), mips.mtc2("t4", 8), mips.addu("t3", "zero", "zero"), mips.addu("t5", "zero", "zero")]
    body = []
    for k in range(3):                  # the counted series: (n + k) & FFh, times 16, pushed through the colour FIFO by GPF
        body += [mips.addiu("t6", "t5", k), mips.andi("t6", "t6", 0xff), mips.sll("t6", "t6", 4), mips.mtc2("t6", 9),
                 mips.NOP, mips.NOP, mips.GPF, mips.NOP, mips.NOP]
    for k in range(3):
        body += [mips.mfc2("t7", 20 + k), mips.addiu("t6", "t5", k), mips.andi("t6", "t6", 0xff), mips.andi("t7", "t7", 0xff),
                 mips.beq("t7", "t6", 2), mips.NOP, mips.addiu("t3", "t3", 1)]
    body += [mips.addiu("t5", "t5", 3), mips.addiu("a0", "a0", -1)]
    body += [mips.bgtz("a0", -(len(body) + 1)), mips.NOP]
    stub = c.m.stub(*words, *body, mips.jr("ra"), mips.addu("v0", "t3", "zero"))
    timer, _ = interrupts(c, 0x1000)
    for _ in range(4):
        before = c.m.u32(timer)
        c.expect(c.m.fn(stub, 8000) == 0)
        c.expect(c.m.u32(timer) - before >= 20)


# ---- row 2: the same entry, check-then-write; row 3: the one-byte form ----
ENTRY_WAS = [0xaf410004, 0xaf420008, 0xaf43000c, 0xaf5f007c, 0x40037000, 0x00000000]
ENTRY_NEW = [0xaf410004, 0xaf420008, 0x40026800, 0xaf43000c, 0x40037000, 0xaf5f007c]


@patch("row 2: the six words at H+28h differ, so nothing is written")
def check_then_write(c):
    h = handler(c)
    matches = read_words(c, h + 0x28, 6) == ENTRY_WAS
    c.expect(not matches)
    if matches:
        write_code(c, h + 0x28, ENTRY_NEW)
    kernel_goes_on(c, interrupts(c))


@patch("row 3: the byte at C0+18h is 00h to 7Fh")
def one_byte_form(c):
    c.expect(c.m.u8(B(c, 0x56) + 0x18) < 0x80)


# ---- the two slots: rows 15 and 11 ----
def slot_routine(c):
    """(address, count word, ra word): counts itself, records ra, and changes at, v0, v1 and ra."""
    words = c.m.alloc(8)
    body = mips.li("v1", words) + [mips.lw("v0", 0, "v1"), mips.sw("ra", 4, "v1"), mips.addiu("v0", "v0", 1), mips.sw("v0", 0, "v1")]
    body += [mips.addu("at", "ra", "zero")] + mips.li("ra", 0x55550001) + mips.li("v0", 0x55550002) + mips.li("v1", 0x55550003)
    body += [mips.jr("at"), mips.addiu("at", "zero", -1)]
    return c.m.stub(*body), words, words + 4


@patch("row 15: a card slot hook of the program's own, installed from the vertical blank")
def own_hook(c):
    h = handler(c)
    routine, count, _ = slot_routine(c)
    was = read_words(c, h + 0x70, 3)
    install = []
    for i, word in enumerate(call_of(routine)):
        install += mips.li("t0", h + 0x70 + 4 * i) + mips.li("t1", word) + [mips.sw("t1", 0, "t0")]
    install += [mips.addiu("sp", "sp", -24), mips.sw("ra", 16, "sp"), mips.addiu("t2", "zero", 0xa0), mips.jalr("t2"), mips.addiu("t1", "zero", 0x44),
                mips.lw("ra", 16, "sp"), mips.NOP, mips.jr("ra"), mips.addiu("sp", "sp", 24)]
    timer, blank = interrupts(c)
    C(c, 0x0a, 3, 1)
    hook = open_event(c, 0xf2000003, 2, CALLBACK, c.m.stub(*install))
    enable(c, hook)
    c.m.run(3)
    B(c, 0x09, hook)                    # CloseEvent: installed once is enough
    c.expect(read_words(c, h + 0x70, 3) == call_of(routine))
    start = c.m.u32(count), c.m.u32(timer)
    kernel_goes_on(c, (timer, blank))
    c.expect(c.m.u32(count) - start[0] >= c.m.u32(timer) - start[1] > 0)    # at every exception, so at least at every timer interrupt
    write_code(c, h + 0x70, was)
    stopped = c.m.u32(count)
    kernel_goes_on(c, (timer, blank))
    c.expect(c.m.u32(count) == stopped)


@patch("row 11: a second slot at H+80h, four words or three")
def second_slot(c):
    h = handler(c)
    routine, count, ra = slot_routine(c)
    c.expect(c.m.u32(h + 0x8c) == 0)
    events = interrupts(c)
    for words in (call_of(routine) + [mips.NOP], call_of(routine)):
        write_code(c, h + 0x80, words)
        start = c.m.u32(count)
        kernel_goes_on(c, events)
        c.expect(c.m.u32(count) - start >= 20)
        c.expect(h + 0x80 < c.m.u32(ra) <= h + 0x90)
        write_code(c, h + 0x80, [0] * len(words))
        stopped = c.m.u32(count)
        kernel_goes_on(c, events)
        c.expect(c.m.u32(count) == stopped)


# ---- row 12: a hook on the exception vector ----
def vector_routine(save: int, count: int):
    """A count on every exception. k0 is the only register the vector's hook may change: at and v0 are put away through it and brought back."""
    return [mips.lui("k0", parts(save)[0]), mips.sw("at", parts(save)[1], "k0"), mips.sw("v0", parts(save)[1] + 4, "k0"),
            mips.lui("at", parts(count)[0]), mips.lw("v0", parts(count)[1], "at"), mips.NOP, mips.addiu("v0", "v0", 1),
            mips.sw("v0", parts(count)[1], "at"),
            mips.lui("k0", parts(save)[0]), mips.lw("at", parts(save)[1], "k0"), mips.lw("v0", parts(save)[1] + 4, "k0"), mips.NOP]


@patch("row 12: the vector's four words run from another place")
def vector_hook(c):
    was = read_words(c, 0x80000080, 4)
    c.expect(c.m.u8(0x80000080) == 0)
    save, count = c.m.alloc(8), c.m.alloc(4)
    at = c.m.stub(*vector_routine(save, count), *was)
    events = interrupts(c)
    write_code(c, 0x80000080, mips.li("k0", at) + [mips.jr("k0"), mips.NOP])
    start = c.m.u32(count)
    kernel_goes_on(c, events)
    c.expect(c.m.u32(count) - start >= 20)


# ---- the card and the pads, as a program drives them ----
def start_card_and_pads(c):
    """InitCARD2, StartCARD2, InitPAD2, StartPAD2: the two pad buffers."""
    c.m.interrupts_on()
    call(c, 0xb0, 0x4a, 1)
    call(c, 0xb0, 0x4b)
    buffers = pads(c)
    call(c, 0xb0, 0x13)
    return buffers


def card_round_trip(c, sector: int = 0x40) -> None:
    """Two inputs: a sector written and read back, both ending ready."""
    data = c.m.data(bytes((c.rng.randrange(256) for _ in range(FRAME))))
    back = c.m.alloc(FRAME)
    mark_written(c)
    ok = call(c, 0xb0, 0x4e, 0, sector, data) == 1 and call(c, 0xb0, 0x5d, 0) == 1
    c.expect(ok)
    ok = call(c, 0xb0, 0x4f, 0, sector, back) == 1 and call(c, 0xb0, 0x5d, 0) == 1
    c.expect(ok and c.m.read(back, FRAME) == c.m.read(data, FRAME))


def pads_arrive(c, buffers) -> None:
    """One input: what is held is in both buffers a few blanks later."""
    masks = 0x4008, 0x1010
    c.m.buttons = [held(c, mask) for mask in masks]
    c.m.run(6)
    got = [c.m.read32(at).to_bytes(4, "little") for at in buffers]
    c.expect(got == [b"\0\x41" + state(mask) for mask in masks])
    c.m.buttons = [0, 0]


def card_pads_interrupts_go_on(c, buffers, events) -> None:
    card_round_trip(c)
    pads_arrive(c, buffers)
    kernel_goes_on(c, events)


# ---- row 4: early_card_irq_patch ----
LOW_AREA, LOW_SIZE = 0x8000df80, 0x80
ROUTINE_AT, POINTER_AT = 0x8000dfac, 0x8000dffc
EARLY_WORDS = [0x3c02a001, 0x2442dfac, 0x00400008, 0x00000000, 0x00000000]             # at X+28h
EARLY_ROUTINE = [0x8c621074, 0x00000000, 0x30420080, 0x1040000b, 0x00000000, 0x8c621044, 0x00000000, 0x30420080, 0x1440fffc, 0x00000000,
                 0x3c020001, 0x8c42dffc, 0x00000000, 0x00400008, 0x00000000, 0x03e00008, 0x00000000]
BREAKS = [0x0000000d] * 5


def card_slot_address(c) -> int:
    """X, as a program computes it: (low half at H+70h) * 10000h + (low half at H+74h), added unsigned."""
    h = handler(c)
    return (((c.m.u32(h + 0x70) & 0xffff) << 16) + (c.m.u32(h + 0x74) & 0xffff)) & 0xffffffff


def usable(x: int) -> bool:
    """4-aligned, in kernel RAM from 500h to FFFFh in any segment, and what a patch writes there is clear of DF80h-DFFFh."""
    at = x & 0x1fffffff
    return not x & 3 and x >> 28 in (0, 8, 0xa) and 0x500 <= at <= 0xffc0 and (at + 0x3c <= 0xdf80 or at + 0x28 >= 0xe000)


@patch("row 4: the card slot names a block in kernel RAM")
def card_slot_read(c):
    c.expect(usable(card_slot_address(c)))


def early_patch(c, words) -> None:
    x = card_slot_address(c)
    c.expect(usable(x))
    if not usable(x):
        return                          # a program would write over whatever lies there
    c.m.write(LOW_AREA, b"\x5a" * LOW_SIZE)
    c.m.put32(ROUTINE_AT, *EARLY_ROUTINE)
    c.m.put32(POINTER_AT, x + 0x3c)
    write_code(c, x + 0x28, words)
    left = c.m.read(LOW_AREA, LOW_SIZE)
    events = interrupts(c)
    buffers = start_card_and_pads(c)
    card_pads_interrupts_go_on(c, buffers, events)
    c.expect(c.m.read(LOW_AREA, LOW_SIZE) == left)


@patch("row 4: the early card patch, then card, pads and interrupts")
def early_card_patch(c):
    early_patch(c, EARLY_WORDS)


@patch("row 4: break words at X+28h are never run")
def early_card_breaks(c):
    early_patch(c, BREAKS)


# ---- row 5: patch_uninstall_early_card_irq_handler ----
@patch("row 5: the card slot zeroed, then the card started anew")
def uninstall(c):
    h = handler(c)
    before = card_slot_address(c)
    c.expect(usable(before))
    events = interrupts(c)
    buffers = start_card_and_pads(c)
    write_code(c, h + 0x70, [0, 0, 0])
    card_pads_interrupts_go_on(c, buffers, events)
    for number, args in ((0x4c, ()), (0x4a, (1,)), (0x4b, ())):
        call(c, 0xb0, number, *args)
    c.expect(card_slot_address(c) == before)
    card_pads_interrupts_go_on(c, buffers, events)


# ---- rows 4 and 6: the 80h bytes they write code into are not the kernel's ----
@patch("rows 4 and 6: DF80h-DFFFh is left alone")
def low_area_left_alone(c):
    fill = bytes((0x80 + i) & 0xff for i in range(LOW_SIZE))
    c.m.write(LOW_AREA, fill)

    def intact():
        c.expect(c.m.read(LOW_AREA, LOW_SIZE) == fill)
    events = interrupts(c)
    buffers = start_card_and_pads(c)
    card_pads_interrupts_go_on(c, buffers, events)
    intact()
    fd = call(c, 0xb0, 0x32, c.m.cstr("cdrom:\\TINY.TXT;1"), 1)
    c.expect(2 <= fd < 16 and call(c, 0xb0, 0x34, fd, c.m.alloc(2048), 2048) > 0)
    call(c, 0xb0, 0x36, fd)
    header = c.m.alloc(64)
    c.expect(call(c, 0xa0, 0x42, c.m.cstr("cdrom:SUB.EXE;1"), header) == 1)
    intact()
    call(c, 0xb0, 0x14)                 # StopPAD2 first: SetConf empties the chains, and then nobody would take the vertical blank
    A(c, 0x9c, layout.EVENTS, layout.THREADS, layout.STACK)
    intact()
    c.m.write(layout.SUB_OUT, bytes(16))
    call(c, 0xa0, 0x43, header, 1, 0)
    c.expect(c.m.u32(layout.SUB_OUT) == 1)
    intact()


# ---- the pad handler's pieces: rows 6 to 10 ----
def pad_handler(c) -> int:
    """P: the word of entry B0:5B, ChangeClearPAD itself."""
    return c.m.u32(B(c, 0x57) + 0x16c)


def in_ram(address: int) -> bool:
    return address >> 28 in (0, 8, 0xa) and 0x500 <= address & 0x1fffffff < 0x200000


def card_session(c) -> list:
    """What a program sees of the card and the pads, port 2 holding no pad: every result and event, in order."""
    c.m.lib.retro_set_controller_port_device(1, 0)
    table = classes(c)
    buffers = start_card_and_pads(c)
    seen = []

    def ask(table_, number, port, *args):
        cleared(c, table)
        seen.append(call(c, table_, number, port, *args))
        seen.append(call(c, 0xb0, 0x5d, port >> 4))
        c.m.run(4)
        seen.append(sorted(fired(c, table).items()))

    ask(0xa0, 0xab, 0)                  # _card_info: a card just put in
    mark_written(c)
    ask(0xa0, 0xab, 0)
    ask(0xa0, 0xab, 0x10)               # the slot with no card
    data, back = c.m.data(bytes(range(FRAME))), c.m.alloc(FRAME)
    ask(0xb0, 0x4e, 0, 0x40, data)
    ask(0xb0, 0x4f, 0, 0x40, back)
    seen.append(c.m.read(back, FRAME))
    ask(0xa0, 0xac, 0)                  # _card_load
    c.m.buttons = [held(c, 0x4008), 0]
    c.m.run(6)
    seen += [c.m.read32(at) for at in buffers]
    c.m.buttons = [0, 0]
    return seen


def same_session(c, apply) -> None:
    """The session as the image comes, then again from the same start with a patch applied: one input for each thing seen."""
    before = card_session(c)
    c.m.restore()
    apply()
    after = card_session(c)
    for was, now in zip(before, after):
        c.expect(was == now)


DELAY_CALL_1 = [0x3c08a001, 0x2508df80, 0x0100f809, 0x00000000, 0x00000000]          # patch_card_specific_delay, first form


@patch("rows 6 to 8: the words written there are never run")
def reserved_words(c):
    p = pad_handler(c)
    c.expect(in_ram(p))
    if not in_ram(p):
        return                          # a program's writes would be lost
    c.m.u32(p + 0x9c8)                  # the word both forms read

    def apply():
        # the second form first, as it alone keeps the old words and later runs them, ahead of its own delay
        old = read_words(c, p + 0x9c8, 5)
        ran = counter_stub(c)
        write_code(c, p + 0x9c8, mips.li("t0", ran[0]) + [mips.jalr("t0"), mips.NOP, mips.NOP])
        c.m.fn(c.m.stub(*old, mips.jr("ra"), mips.NOP))
        c.expect(c.m.u32(ran[1]) == 0)
        c.m.put32(LOW_AREA, *([0x0000000d] * 32))                        # the first form calls DF80h: a break there
        write_code(c, p + 0x9c8, DELAY_CALL_1)
        write_code(c, p + 0x1988, [0])  # patch_card_info_step4
        write_code(c, p + 0x594, [0] * 11)

    same_session(c, apply)


def counter_stub(c):
    """(routine, count): a routine that counts its calls."""
    word = c.m.alloc(4)
    return c.m.stub(mips.li("t0", word), mips.lw("t1", 0, "t0"), mips.NOP, mips.addiu("t1", "t1", 1), mips.jr("ra"), mips.sw("t1", 0, "t0")), word


# ---- row 10: patch_no_pad_card_auto_ack ----
def blank_watch(c, priority: int, acknowledge: bool = False):
    """A chain element of the program's own that counts the exceptions at which I_STAT bit 0 is up when the chain reaches it, and takes the bit
    down if asked: the count word."""
    word = c.m.alloc(4)
    body = [mips.lui("t0", 0x1f80), mips.lw("t1", 0x1070, "t0"), mips.NOP, mips.andi("t1", "t1", 1)]
    rest = mips.li("t2", word) + [mips.lw("t3", 0, "t2"), mips.NOP, mips.addiu("t3", "t3", 1), mips.sw("t3", 0, "t2")]
    if acknowledge:
        rest += [mips.addiu("t3", "zero", -2), mips.sw("t3", 0x1070, "t0")]
    body += [mips.beq("t1", "zero", len(rest) + 1), mips.NOP] + rest + [mips.jr("ra"), mips.addu("v0", "zero", "zero")]
    element = c.m.data(mips.words(0, 0, c.m.stub(*body), 0))           # next, handler, verifier
    C(c, 0x02, priority, element)
    return word


@patch("row 10: nine zeros at P+62Ch and the vertical blank stays unacknowledged")
def no_acknowledge(c):
    p = pad_handler(c)
    c.expect(in_ram(p))
    if not in_ram(p):
        return
    buffers = start_card_and_pads(c)
    B(c, 0x5b, 1)
    before, after = blank_watch(c, 1), blank_watch(c, 3, acknowledge=True)     # the pad handler's element is on priority 2
    start = c.m.u32(before), c.m.u32(after)
    c.m.run(20)
    c.expect(c.m.u32(before) - start[0] >= 18)
    c.expect(c.m.u32(after) == start[1])
    write_code(c, p + 0x62c, [0] * 9)
    start = c.m.u32(before), c.m.u32(after)
    c.m.run(20)
    c.expect(18 <= c.m.u32(after) - start[1] <= 21)
    pads_arrive(c, buffers)
    card_round_trip(c)


# ---- row 8: SetPadEnableFlag and ClearPadEnableFlag ----
def call_with_junk_gp(c, function: int) -> None:
    c.m.fn(c.m.stub(mips.addiu("sp", "sp", -24), mips.sw("ra", 16, "sp"), mips.sw("gp", 20, "sp"), mips.lui("gp", 0x5a5a), mips.jalr("a0"), mips.NOP,
                    mips.lw("gp", 20, "sp"), mips.lw("ra", 16, "sp"), mips.NOP, mips.jr("ra"), mips.addiu("sp", "sp", 24)), function)


@patch("row 8: the functions at P+894h and P+884h turn pad reading off and on")
def pad_switch(c):
    p = pad_handler(c)
    c.expect(in_ram(p))
    if not in_ram(p):
        return
    buffers = start_card_and_pads(c)
    pads_arrive(c, buffers)
    call_with_junk_gp(c, p + 0x894)
    mark = b"\x5a" * 0x22
    for at in buffers:
        c.m.write(at, mark)
    c.m.run(10)
    card_round_trip(c)
    c.expect([c.m.read(at, 0x22) for at in buffers] == [mark, mark])
    call_with_junk_gp(c, p + 0x884)
    pads_arrive(c, buffers)


# ---- row 13: set_conf_without_realloc ----
def get_conf(c):
    """GetConf's answer in the record's order: [threads, events, stack top]."""
    out = c.m.alloc(12)
    A(c, 0x9d, out, out + 4, out + 8)
    events, threads, stack = read_words(c, out, 3)
    return [threads, events, stack]


@patch("row 13: the three words found through the word at 474h are the configuration")
def configuration_record(c):
    g = c.m.u32(0x80000474)
    upper, lower = c.m.u16(g), c.m.u16(g + 4)                             # the low halves of GetConf's first two instructions
    v = ((upper << 16) - 8 + (lower - 0x10000 if lower & 0x8000 else lower)) & 0xffffffff
    c.expect(in_ram(v) and not v & 3)
    if not (in_ram(v) and not v & 3):
        return
    at_boot = [layout.THREADS, layout.EVENTS, layout.STACK]
    c.expect(read_words(c, v, 3) == at_boot)
    c.expect(get_conf(c) == at_boot)
    new = [c.rng.randrange(1, 32), c.rng.randrange(1, 64), 0x801f0000 + 16 * c.rng.randrange(1, 0x100)]
    c.m.put32(v, *new)
    c.expect(get_conf(c) == new)
    A(c, 0x9c, layout.EVENTS, layout.THREADS, layout.STACK)              # SetConf writes the same three words
    c.expect(read_words(c, v, 3) == at_boot)


# ---- row 9: patch_optional_pad_output ----
RAW_BYTES = [0x00551024, 0x00000000, 0x00000000, 0x00000000]           # and v0,v0,s5: at P+3D8h and P+4E0h


def output_buffers(c, on: int = 1):
    """Two buffers for SetPadOutput: the switch byte and the older form of the rumble bytes."""
    return [c.m.data(bytes([on, 0x40, 0x01]) + bytes(31)) for _ in range(2)]


@patch("row 9: SetPadOutput and the two filters changed, the pads read as before")
def output_filter(c):
    p = pad_handler(c)
    c.expect(in_ram(p))
    if not in_ram(p):
        return
    buffers = start_card_and_pads(c)
    out = output_buffers(c)
    c.m.fn(p + 0x7a0, out[0], 3, out[1], 3)
    pads_arrive(c, buffers)
    write_code(c, p + 0x3d8, RAW_BYTES)
    write_code(c, p + 0x4e0, RAW_BYTES)
    pads_arrive(c, buffers)
    card_round_trip(c)


@patch("row 9: the bytes of the buffer go through the four words at P+3D8h and P+4E0h")
def output_path(c):
    """What the pad is sent cannot be recorded here, so the two places keep what they are handed: v0 the buffer's byte, s5 all ones while output
    is on."""
    p = pad_handler(c)
    c.expect(in_ram(p))
    if not in_ram(p):
        return
    start_card_and_pads(c)
    seen = c.m.alloc(16)
    for i, offset in enumerate((0x3d8, 0x4e0)):
        upper, lower = parts(seen + 8 * i)
        write_code(c, p + offset, [mips.lui("at", upper), mips.sw("v0", lower, "at"), mips.sw("s5", lower + 4, "at"), mips.NOP])

    def handed():
        c.m.put32(seen, 0xdead, 0xdead, 0xdead, 0xdead)
        c.m.run(4)
        return read_words(c, seen, 4)
    out = output_buffers(c)                                              # alike, so it does not matter which port's poll was last
    c.m.fn(p + 0x7a0, out[0], 0, out[1], 0)                              # the lengths count for nothing
    c.expect(handed() == [0x40, 0xffffffff, 0x01, 0xffffffff])
    for at in out:
        c.m.write(at, b"\0")
    got = handed()
    c.expect(got[1] == 0 and got[3] == 0)
    for at in out:
        c.m.write(at, b"\x01")
    c.m.write(seen, bytes(16))
    B(c, 0x12, c.m.alloc(0x22), 0x22, c.m.alloc(0x22), 0x22)             # InitPAD2 forgets the output buffers
    got = handed()
    c.expect(got[1] != 0xffffffff and got[3] != 0xffffffff)


# ---- every patch in one boot ----
ZEROS = [0x00000000] * 3


@patch("all of them in one boot, then card, pads, disc and threads")
def all_together(c):
    """Every patch checked here, in an order one program could apply them: row 4 needs X, so it comes before rows 5 and 15
    change the slot, and the card is started before any of them."""
    h, p = handler(c), pad_handler(c)
    events = interrupts(c)
    buffers = start_card_and_pads(c)
    g = c.m.u32(0x80000474)
    x = card_slot_address(c)
    c.expect(usable(x) and in_ram(p))
    if not (usable(x) and in_ram(p)):
        return

    write_code(c, h, ENTRY_COPY)                                                        # row 1
    c.m.put32(ROUTINE_AT, *EARLY_ROUTINE)                                               # row 4
    c.m.put32(POINTER_AT, x + 0x3c)
    write_code(c, x + 0x28, EARLY_WORDS)
    write_code(c, h + 0x70, ZEROS)                                                      # row 5
    card_hook, card_count, _ = slot_routine(c)
    write_code(c, h + 0x70, call_of(card_hook))                                         # row 15
    second, second_count, _ = slot_routine(c)
    write_code(c, h + 0x80, call_of(second) + [mips.NOP])                               # row 11
    was = read_words(c, 0x80000080, 4)                                                  # row 12
    save, vector_count = c.m.alloc(8), c.m.alloc(4)
    hook = c.m.stub(*vector_routine(save, vector_count), *was)
    write_code(c, 0x80000080, mips.li("k0", hook) + [mips.jr("k0"), mips.NOP])
    write_code(c, p + 0x9c8, DELAY_CALL_1)                                              # row 6
    write_code(c, p + 0x1988, [0])                                                      # row 7
    write_code(c, p + 0x594, [0] * 11)                                                  # row 8
    out = output_buffers(c)                                                             # row 9
    c.m.fn(p + 0x7a0, out[0], 3, out[1], 3)
    write_code(c, p + 0x3d8, RAW_BYTES)
    write_code(c, p + 0x4e0, RAW_BYTES)
    blank_watch(c, 3, acknowledge=True)                                                 # row 10: the program takes the blank itself
    write_code(c, p + 0x62c, [0] * 9)
    upper, lower = c.m.u16(g), c.m.u16(g + 4)                                           # row 13
    v = ((upper << 16) - 8 + (lower - 0x10000 if lower & 0x8000 else lower)) & 0xffffffff
    conf = [layout.THREADS, layout.EVENTS + 8, layout.STACK - 0x100]
    c.m.put32(v, *conf)

    counts = [c.m.u32(word) for word in (card_count, second_count, vector_count)]
    for _ in range(3):
        card_round_trip(c)
        pads_arrive(c, buffers)
    kernel_goes_on(c, events)
    c.expect(all(c.m.u32(word) > old for word, old in zip((card_count, second_count, vector_count), counts)))
    call_with_junk_gp(c, p + 0x894)
    c.m.run(4)
    for at in buffers:
        c.m.write(at, b"\x5a" * 0x22)
    card_round_trip(c)
    c.expect([c.m.read(at, 0x22) for at in buffers] == [b"\x5a" * 0x22] * 2)
    call_with_junk_gp(c, p + 0x884)
    pads_arrive(c, buffers)
    fd = call(c, 0xb0, 0x32, c.m.cstr("cdrom:\\TINY.TXT;1"), 1)
    c.expect(2 <= fd < 16 and call(c, 0xb0, 0x34, fd, c.m.alloc(2048), 2048) > 0)
    call(c, 0xb0, 0x36, fd)
    thread = open_thread(c, c.m.helper("thread_fn"))
    runs = c.m.counter("thread_runs")
    for n in (1, 2, 3):
        c.expect((B(c, 0x10, thread), c.m.counter("thread_runs") - runs) == (1, n))
    c.expect(get_conf(c) == conf)
