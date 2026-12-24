# SPDX-License-Identifier: MPL-2.0
"""Boot settings, the hand-off state, SetConf and SetMem. Each check states its fact. The
`cnf:` checks start at power on, each with a disc that differs only in what starts it."""
from __future__ import annotations

from . import framework as fw
from .cases_kernel import chain_entry
from .cases_libc import A
from .cases_nodisc import pictured
from .cases_system import B, C, GP0
from .host import layout, mkdisc

CASES, case = fw.collector()

FAIL = 0xffffffff
CNF_FRAMES = 4500      # well past the slowest start after a disc swap
# Beetle reads no sector of a disc whose region it cannot tell from SYSTEM.CNF, so those discs run on the other core alone
OTHER = "rearmed"
CNF_ADDRESS = 0x80000180


# ---- the state at hand-off ----
def register(name, what, expected, mask=0xffffffff):
    @case("state", "hand-off: %s" % what)
    def fn(c):
        value = c.m.snapshot()[name] & mask
        c.expect(value == expected, value)


register("a0", "a0 is 1", 1)
register("a1", "a1 is 0", 0)
register("sr", "SR reads 40000000h", 0x40000000)
register("i_mask", "I_MASK has the CD-ROM and DMA", 0x0c, 0x7ff)
register("spucnt", "SPUCNT is C085h", 0xc085, 0xffff)
register("spu_main_l", "main volume left 3FFFh", 0x3fff, 0xffff)
register("spu_main_r", "main volume right 37EFh", 0x37ef, 0xffff)
register("spu_cd_l", "CD volume left 0", 0, 0xffff)
register("spu_cd_r", "CD volume right 0", 0, 0xffff)
register("spu_reverb_l", "reverb output left 5EBCh", 0x5ebc, 0xffff)
register("spu_reverb_r", "reverb output right 5EBCh", 0x5ebc, 0xffff)
register("dpcr", "DPCR is 00009099h", 0x9099)
register("dicr", "DICR is 8C8C0000h", 0x8c8c0000)
register("gte_ofx", "GTE OFX", 0x01400000)
register("gte_ofy", "GTE OFY", 0x00f00000)
register("gte_h", "GTE H", 0x400, 0xffff)
register("gte_zsf3", "GTE ZSF3", 0x155, 0xffff)
register("gte_zsf4", "GTE ZSF4", 0x100, 0xffff)


@case("state", "hand-off: the display is on, 640 x 480 interlaced, in the region's video mode")
def display(c):
    """ "Display enabled (`GPUSTAT` bit 23 = 0), 640 x 480 interlaced; PAL from a European image, NTSC otherwise"

    The PAL bit is not judged on a European machine: neither core answers the drive's region test with a European string."""
    got = c.m.snapshot()["gpustat"]
    c.expect(not got & 1 << 23, got)
    mode = (got >> 16) & (0x6f if c.region == "eu" else 0x7f)
    c.expect(mode == 0x4e, mode)


MEMORY_CONTROL = (0x1f000000, 0x1f802000, 0x0013243f, 0x00003022, 0x0013243f, 0x200931e1, 0x00020943, 0x00070777, 0x0000132c)


@case("state", "hand-off: the memory control registers", core="rearmed")     # Beetle does not keep them
def memory_control(c):
    """ "`1F801000h` = `1F000000h`, ... `1020h` = `0000132Ch` (one core; the other does not keep these registers)" """
    for i, expected in enumerate(MEMORY_CONTROL):
        got = c.m.read32(0x1f801000 + 4 * i)
        c.expect(got == expected or (i, got) == (4, 0x0014243f))     # a SCPH-7000's at 1010h


@case("state", "hand-off: RAM size, the cache register and the words at 64h and 68h")
def fixed(c):
    """ "`1F801060h` = `0B88h` ... `FFFE0130h` = `0001E988h`; `64h` = 0, `68h` = `FFh`" """
    ram_size = [(0x1f801060, 0x0b88)] if c.core == "rearmed" else []     # Beetle does not keep it
    for address, expected in ram_size + [(0xfffe0130, 0x0001e988), (0x80000064, 0), (0x80000068, 0xff)]:
        got = c.m.read32(address)
        c.expect(got == expected, (address, got))


@case("calls", "A0:9F SetMem moves the RAM size word with the register", (0xa0, 0x9f))
def set_mem(c):
    """ "`SetMem(2)` makes it `0888h` and `60h` = 2, `SetMem(8)` `0B88h` and `60h` = 8, another value changes nothing. What it returns is of no use" """
    state = (0x0b88, 2)
    for megabytes in (2, 8, 4, 0, 2, 1, 16, 8):
        state = {2: (0x0888, 2), 8: (0x0b88, 8)}.get(megabytes, state)
        A(c, 0x9f, megabytes)
        got = c.m.u32(0x80000060), c.m.read32(0x1f801060) if c.core == "rearmed" else state[0]
        c.expect(got == state[::-1], got)


# ---- SetConf ----
def free_events(c) -> int:
    count = 0
    while count < 40 and B(c, 0x08, 0xf4000001, 4, 0x2000, 0) != FAIL:
        count += 1
    return count


def read_tiny(c, fd) -> bool:
    out = c.m.alloc(2048)
    got = B(c, 0x34, fd, out, 2048)
    return got != FAIL and c.m.read(out, 4) == mkdisc.TINY


def open_tiny(c) -> int:
    return B(c, 0x32, c.m.cstr("cdrom:TINY.TXT;1"), 1)


@case("calls", "SetConf returns with interrupts on, and the disc opens with 11 of 16 events free", (0xa0, 0x9c))
def set_conf_returns(c):
    """ "it leaves the disc functions set up, with five of the new event blocks in use (11 of 16 free), and returns with interrupts enabled" """
    c.expect(not c.m.status_register() & 1)
    A(c, 0x9c, 16, 4, layout.STACK)
    status = c.m.status_register()
    c.expect(status & 0x401 == 0x401, status)
    fd = open_tiny(c)
    c.expect(fd < 16 and read_tiny(c, fd), fd < 16)
    got = free_events(c)
    c.expect(got == 11, got)


@case("calls", "SetConf drops the program's events and handlers and keeps its patches and open files", (0xa0, 0x9c))
def set_conf_keeps(c):
    """ "The events, threads and `SysEnqIntRP` handlers the program had are gone and kernel memory starts over; table patches, added
    devices and open files stay" """
    c.m.interrupts_on()
    C(c, 0x0a, 3, 1)
    c.m.write32(0x1f801074, c.m.read32(0x1f801074) | 1)
    C(c, 0x02, 1, chain_entry(c))
    fd = open_tiny(c)
    patched = c.m.stub(0x03e00008, 0)
    c.m.put32(0x80000200 + 4 * 0x0e, patched)
    free_events(c)
    c.m.run(4)
    c.expect(c.m.counter("irq_verifier") >= 2)
    A(c, 0x9c, 16, 4, layout.STACK)
    C(c, 0x0a, 3, 1)
    before = c.m.counter("irq_verifier")
    c.m.run(6)
    got = c.m.counter("irq_verifier") - before
    c.expect(got == 0, got)
    got = free_events(c)
    c.expect(got == 11, got)
    c.expect(c.m.u32(0x80000200 + 4 * 0x0e) == patched)
    c.expect(fd < 16 and read_tiny(c, fd), fd < 16)


# ---- the discs that differ in what starts them ----
def is_address(word: int) -> bool:
    """A word-aligned place in RAM or in the BIOS, in any segment."""
    at = word & 0x1fffffff
    return word >> 29 in (0, 4, 5) and not word & 3 and (0 < at < 0x200000 or 0x1fc00000 <= at < 0x1fc80000)


def starts(c) -> dict:
    c.m.boot(CNF_FRAMES)
    return c.m.snapshot()


def line(c) -> bytes:
    return c.m.read(CNF_ADDRESS, 16).split(b"\0")[0]


def disc_case(key, what, core=""):
    return case("handoff", "disc: %s" % what, boot="cnf:%s" % key, core=core)


@disc_case("forms", "lines in any order, spaces and tabs, no backslash or ;1; the first number counts")
def forms(c):
    """ "`BOOT=name`, spaces or tabs round `=`; the path with or without the backslash after `cdrom:`, with or without `;1`, in lower case |
    boot", "the lines in any order, `BOOT` last too; blank lines and a line starting `;` | boot", "`TCB`, `EVENT`, `STACK` given twice |
    the first counts", "a key in lower case ... | the line is not seen", "a space or a tab in front of a key, `BOOT` included | the line is not
    seen" """
    snap = starts(c)
    c.expect(snap["sp"] == 0x801ffe00, snap["sp"])
    got = snap["tot_tcb_size"], snap["tot_evcb_size"]
    c.expect(got == (3 * 0xc0, 12 * 0x1c), got)
    c.expect(line(c) == b"abc\r", line(c))


@disc_case("lower", "a file name in lower case", core=OTHER)
def lower(c):
    c.expect(starts(c)["sp"] == layout.STACK)


@disc_case("spaces", "one byte after the file name is dropped, the rest kept to the line feed")
def spaces(c):
    """ "`name abc` leaves `abc` + CR, three spaces before the text leave two" """
    starts(c)
    c.expect(line(c) == b"  two\r", line(c))


@disc_case("long", "a long command line is cut at 128 bytes with no NUL")
def long_line(c):
    """ "At most 128 bytes are written (`180h`-`1FFh`); a longer text is cut there with no NUL." """
    starts(c)
    c.expect(c.m.read(CNF_ADDRESS, 128) == mkdisc.LONG_ARGS[:128])
    c.expect(is_address(c.m.u32(0x80000200)))                  # the A0h table's first entry, not the text run over


@disc_case("lf", "lines ending LF alone are read")
def lf(c):
    snap = starts(c)
    c.expect(snap["sp"] == layout.STACK, snap["sp"])
    c.expect(snap["tot_evcb_size"] == 16 * 0x1c, snap["tot_evcb_size"])


def high_stack(c):
    """ "not `STACK`, or `STACK = 0` | boots, with `sp` a value in the upper end of RAM below `801FFF00h`" """
    got = starts(c)["sp"]
    c.expect(0x801f0000 <= got < 0x801fff00, got)


disc_case("stack0", "STACK = 0 boots on a stack near the end of RAM")(high_stack)
disc_case("stack0x", "0x before a number makes it 0")(high_stack)


@disc_case("psxexe", "no SYSTEM.CNF: PSX.EXE starts", core=OTHER)
def psx_exe(c):
    c.expect(starts(c)["sp"] == layout.STACK)


def nothing(c):
    """No program starts; the screen says so and stays."""
    c.m.run(CNF_FRAMES)
    c.expect(c.m.u32(layout.RESULT) != layout.MAGIC)
    _, _, px = c.m.picture()
    c.expect(len(px) >= 8 and px != px[:4] * (len(px) // 4))


disc_case("cr", "lines ending CR alone start nothing", core=OTHER)(nothing)
disc_case("slash", "a forward slash after cdrom: starts nothing", core=OTHER)(nothing)
disc_case("nothing", "a disc with neither SYSTEM.CNF nor PSX.EXE starts nothing", core=OTHER)(nothing)
disc_case("missing", "BOOT naming a missing file starts nothing", core=OTHER)(nothing)


@disc_case("fill", "the program's memfill region is zero-filled")
def memfill(c):
    """ "Load the PS-EXE at its header's address and size; zero-fill its memfill region" """
    starts(c)
    c.expect(c.m.read(mkdisc.MEMFILL_AT, 1024) == bytes(1024))
    c.expect(c.m.read(mkdisc.MEMFILL_AT + 1024, 1024) == bytes([mkdisc.MEMFILL_MARK]) * 1024)


@disc_case("returns", "a boot program that returns ends in SystemError(\"B\",38Ch) through the A0h table")
def returns(c):
    """ "a boot program that returns ends in `SystemError("B",38Ch)`" """
    for _ in range(CNF_FRAMES):
        c.m.run(1)
        if c.m.u32(layout.SUB_OUT + 8) == mkdisc.RETURN_MARK:
            break
    got = c.m.u32(layout.SUB_OUT), c.m.u32(layout.SUB_OUT + 4), c.m.u32(layout.SUB_OUT + 8)
    c.expect(got == (0x42, 0x38c, mkdisc.RETURN_MARK), got)


# ---- the warm boot (psx-spx, "A(A0h) - _boot()": no intro screens, and SYSTEM.CNF is not read again) ----
def warm_boot(c, frames=900):
    """Calls A0:A0 and runs until the disc's program is running again: (the frames it took, or `frames` if it did not; whether a picture was
    shown on the way)."""
    c.m.put32(layout.RESULT, 0)
    for word in (0x60000000, 0, 480 << 16 | 640):                       # the screen painted black in the mode it is in, and shown so for a few
        c.m.write32(GP0, word)                                          # frames, so that whatever is seen later was drawn after the call
    c.m.run(4)
    try:
        c.m.call(0xa0, 0xa0, limit=1)
    except fw.Stuck:
        pass
    shown = False
    for frame in range(frames):
        if c.m.u32(layout.RESULT) == layout.MAGIC:
            return frame, shown
        c.m.run(1)
        if frame > 2 and c.m.u32(layout.RESULT) != layout.MAGIC:
            shown = shown or pictured(c)
    return frames, shown


@case("calls", "A0:A0 _boot starts the disc's program again with no boot picture", (0xa0, 0xa0))
def boot_without_picture(c):
    took, shown = warm_boot(c)
    c.expect(took < 75 and not shown, (took, shown))      # 75 frames: the boot animation alone at 50 Hz, its shorter length


@case("calls", "A0:A0 _boot keeps the settings in force, not SYSTEM.CNF's", (0xa0, 0xa0))
def boot_keeps_settings(c):
    A(c, 0x9c, 12, 3, 0x801ff000)
    started = warm_boot(c)[0] < 900
    c.expect(started)
    if started:
        at = c.m.data(bytes(12))
        A(c, 0x9d, at, at + 4, at + 8)
        got = [c.m.u32(at), c.m.u32(at + 4), c.m.u32(at + 8), c.m.snapshot()["sp"]]
        c.expect(got == [12, 3, 0x801ff000, 0x801ff000], got)
