# SPDX-License-Identifier: MPL-2.0
"""The rest of the A0h, B0h and C0h entries that are called and judged on their own: heap, configuration, kernel memory, timers, GPU, TTY and the
small ones (psx-spx, Kernel chapter)."""
from __future__ import annotations

from . import framework as fw
from . import models
from .cases_libc import A, buffer, holds, offset, signed, word
from .host import layout, mips

CASES, case = fw.collector()

I_MASK = 0x1f801074
GP0 = 0x1f801810
GP1 = 0x1f801814
TIMER = 0x1f801100
KERNEL_HEAP = (0xE000, 0x10000)


def B(c, number, *args, **kw):
    return c.m.call(0xb0, number, *args, **kw)


def C(c, number, *args, **kw):
    return c.m.call(0xc0, number, *args, **kw)


# ---- heap ----
def init_heap(c, size=0x2000):
    at = c.m.alloc(size)
    A(c, 0x39, at, size)
    return at, size


def blocks_ok(blocks, start, size):
    """Aligned, inside the heap and apart from each other (rounded up to words)."""
    spans = sorted((at & 0x1fffffff, n) for at, n in blocks)
    end = start & 0x1fffffff
    for at, n in spans:
        if at % 4 or at < end:
            return False
        end = at + ((n + 3) & ~3)
    return end <= (start & 0x1fffffff) + size


NO_BLOCK = (0, 0xffffffff)     # how a full heap answers is not documented: either is "no block"


def allocate(c, sizes):
    out = []
    for n in sizes:
        at = A(c, 0x33, n)
        if at not in NO_BLOCK:
            out.append((at, n))
    return out


@case("calls", "A0:39 InitHeap", (0xa0, 0x39))
def init_heap_case(c):
    for _ in range(3):
        c.m.reset_scratch()
        start, size = init_heap(c, 0x400)
        got = allocate(c, [0x300])
        c.expect(len(got) == 1 and blocks_ok(got, start, size))
        init_heap(c, 0x400)                                                   # documented to drop every block
        again = allocate(c, [0x300])
        c.expect(len(again) == 1)


@case("calls", "A0:33 malloc", (0xa0, 0x33))
def malloc(c):
    for _ in range(c.fuzz):
        c.m.reset_scratch()
        start, size = init_heap(c)
        sizes = [c.rng.randrange(1, 200) for _ in range(c.rng.randrange(2, 8))]
        got = allocate(c, sizes)
        c.expect(len(got) == len(sizes) and blocks_ok(got, start, size), len(got))
    c.m.reset_scratch()
    init_heap(c, 0x200)
    got = A(c, 0x33, 0x1000)
    c.expect(got in NO_BLOCK, got in NO_BLOCK)


@case("calls", "A0:34 free", (0xa0, 0x34))
def free(c):
    for _ in range(c.fuzz):
        c.m.reset_scratch()
        init_heap(c, 0x800)
        n = c.rng.randrange(8, 100)
        for _ in range(3):                                                    # freed room can be had again, many times over
            got = []
            while len(got) < 64:
                at = A(c, 0x33, n)
                if at in NO_BLOCK:
                    break
                got.append(at)
            count = len(got)
            for at in got:
                A(c, 0x34, at)
            again = A(c, 0x33, n)
            had = again not in NO_BLOCK
            c.expect(count and had, had)
            if had:
                A(c, 0x34, again)


@case("calls", "A0:37 calloc", (0xa0, 0x37))
def calloc(c):
    for _ in range(c.fuzz):
        c.m.reset_scratch()
        start, size = init_heap(c)
        c.m.write(start, bytes([0x5a]) * size)                                 # dirty memory, then a fresh heap over it
        A(c, 0x39, start, size)
        x, y = c.rng.randrange(1, 16), c.rng.randrange(1, 16)
        at = A(c, 0x37, x, y)
        c.expect(at and blocks_ok([(at, x * y)], start, size) and c.m.read(at, x * y) == bytes(x * y), bool(at))


@case("calls", "A0:38 realloc", (0xa0, 0x38))
def realloc(c):
    for _ in range(c.fuzz):
        c.m.reset_scratch()
        start, size = init_heap(c)
        old, new = c.rng.randrange(4, 100), c.rng.randrange(4, 200)
        at = A(c, 0x38, 0, old)                                               # from nothing: a plain allocation
        data = bytes(c.rng.getrandbits(8) for _ in range(old))
        if at:
            c.m.write(at, data)
        moved = A(c, 0x38, at, new) if at else 0
        keep = min(old, new)
        c.expect(at and moved and blocks_ok([(moved, new)], start, size) and c.m.read(moved, keep) == data[:keep], (bool(at), bool(moved)))


# ---- configuration ----
def configuration(c):
    c.m.reset_scratch()
    out = c.m.data(b"\xff" * 12)
    A(c, 0x9d, out, out + 4, out + 8)
    return c.m.u32(out), c.m.u32(out + 4), c.m.u32(out + 8)


@case("calls", "A0:9D GetConf", (0xa0, 0x9d))
def get_conf(c):
    got = configuration(c)
    c.expect(got == (layout.EVENTS, layout.THREADS, layout.STACK), got)


@case("calls", "A0:9C SetConf", (0xa0, 0x9c))
def set_conf(c):
    for _ in range(3):
        events, threads, top = c.rng.randrange(4, 24), c.rng.randrange(1, 6), 0x801ff000 - 16 * c.rng.randrange(64)
        A(c, 0x9c, events, threads, top)
        got = configuration(c)
        c.expect(got == (events, threads, top), got)
        sizes = c.m.u32(0x80000124), c.m.u32(0x80000114)
        c.expect(sizes == (events * 0x1c, threads * 0xc0), sizes)


# ---- kernel memory ----
def kernel_blocks_ok(blocks):
    spans = sorted((at & 0x1fffffff, n) for at, n in blocks)
    end = KERNEL_HEAP[0]
    for at, n in spans:
        if at % 4 or at < end:
            return False
        end = at + n
    return end <= KERNEL_HEAP[1]


@case("calls", "B0:00 alloc_kernel_memory", (0xb0, 0x00))
def kernel_alloc(c):
    got = []
    for _ in range(c.fuzz):
        n = c.rng.randrange(4, 128)
        at = B(c, 0x00, n)
        if at:
            got.append((at, n))
        c.expect(at and kernel_blocks_ok(got), bool(at))


@case("calls", "B0:01 free_kernel_memory", (0xb0, 0x01))
def kernel_free(c):
    for _ in range(c.fuzz):
        n = c.rng.randrange(256, 1024)
        held = 0
        for _ in range(12):                                                   # more than would fit if nothing came back
            at = B(c, 0x00, n)
            if not at:
                break
            held += 1
            B(c, 0x01, at)
        c.expect(held == 12, held)


# ---- timers ----
def mode_for(flags):
    """init_timer's mode, as documented."""
    mode = 0x49 if flags & 0x10 else 0x48
    if not flags & 1:
        mode |= 0x100
    if flags & 0x1000:
        mode |= 0x10
    return mode


@case("calls", "B0:02 init_timer", (0xb0, 0x02))
def init_timer(c):
    for _ in range(c.fuzz):
        t, reload = c.rng.randrange(3), c.rng.randrange(0x100, 0x10000)
        flags = c.rng.choice((0, 1, 0x10, 0x11, 0x1000, 0x1011))
        got = B(c, 0x02, t, reload, flags)
        mode = c.m.read16(TIMER + 4 + 16 * t) & 0x3ff
        target = c.m.read16(TIMER + 8 + 16 * t)
        c.expect(got == 1 and mode == mode_for(flags) & 0x3ff and target == reload, (got, mode, target))
    for t in (3, 7):
        got = B(c, 0x02, t, 0x100, 0)
        c.expect(got == 0, got)


@case("calls", "B0:03 get_timer", (0xb0, 0x03))
def get_timer(c):
    for _ in range(c.fuzz):
        t = c.rng.randrange(3)
        B(c, 0x02, t, 0xffff, 1)
        at = TIMER + 16 * t
        first, got, last = c.m.ops([(layout.OP_READ16, at, 0), (layout.OP_CALL, 0xb0, 0x03, t), (layout.OP_READ16, at, 0)])   # one frame: no wrap between
        c.expect(got <= 0xffff and (got - first) & 0xffff <= (last - first) & 0xffff)
    for t in (3, 9):
        got = B(c, 0x03, t)
        c.expect(got == 0, got)


@case("calls", "B0:04 enable_timer_irq", (0xb0, 0x04))
def enable_timer_irq(c):
    for t, bit, want in ((0, 4, 1), (1, 5, 1), (2, 6, 1), (3, 0, 0)):
        c.m.write32(I_MASK, 0)
        got = B(c, 0x04, t)
        mask = c.m.read32(I_MASK) & 0x7ff
        c.expect(got == want and mask == 1 << bit, (got, mask))


@case("calls", "B0:05 disable_timer_irq", (0xb0, 0x05))
def disable_timer_irq(c):
    for t, bit in ((0, 4), (1, 5), (2, 6), (3, 0)):
        c.m.write32(I_MASK, 0x71)
        got = B(c, 0x05, t)
        mask = c.m.read32(I_MASK) & 0x7ff
        c.expect(got == 1 and mask == 0x71 & ~(1 << bit), (got, mask))


@case("calls", "B0:06 restart_timer", (0xb0, 0x06))
def restart_timer(c):
    for _ in range(c.fuzz):
        t = c.rng.randrange(3)
        B(c, 0x02, t, 0xffff, 1)
        c.m.run(2)
        got, value = c.m.ops([(layout.OP_CALL, 0xb0, 0x06, t), (layout.OP_READ16, TIMER + 16 * t, 0)])
        c.expect(got == 1 and value < 0x1000, got)
    for t in (3, 8):
        got = B(c, 0x06, t)
        c.expect(got == 0, got)


@case("calls", "C0:0A ChangeClearRCnt", (0xc0, 0x0a))
def change_clear_rcnt(c):
    last = {}
    for _ in range(c.fuzz * 2):
        t, flag = c.rng.randrange(4), c.rng.randrange(2)
        got = C(c, 0x0a, t, flag)
        c.expect(t not in last or got == last[t], got if t in last else True)
        last[t] = flag


# ---- free control blocks ----
@case("calls", "C0:04 get_free_EvCB_slot", (0xc0, 0x04))
def free_evcb(c):
    seen = []
    for _ in range(4):
        slot = C(c, 0x04)
        handle = B(c, 0x08, 0xf4000001, 4, 0x2000, 0)
        c.expect(slot < layout.EVENTS and slot not in seen and handle == 0xf1000000 | slot, (slot, handle))
        seen.append(slot)


@case("calls", "C0:05 get_free_TCB_slot", (0xc0, 0x05))
def free_tcb(c):
    for want in range(1, layout.THREADS):
        slot = C(c, 0x05)
        handle = B(c, 0x0e, c.m.helper("thread_fn"), c.m.alloc(512) + 480, 0)
        c.expect(slot == want and handle == 0xff000000 | slot, (slot, handle))
    got = C(c, 0x05)
    c.expect(got == 0xffffffff, got)


# ---- GPU ----
def vram(c, x, y, w, h):
    """w*h halfwords of video memory, read back over the GPU's own ports (GP0 C0h)."""
    ops = [(layout.OP_WRITE32, GP0, 0, v) for v in (0xc0000000, y << 16 | x, h << 16 | w)]
    ops += [(layout.OP_READ32, GP0, 0) for _ in range((w * h + 1) // 2)]
    got = c.m.ops(ops)[3:]
    return tuple(v & 0x7fff7fff for v in got)


def pixels(c, n):
    return [c.rng.getrandbits(32) & 0x7fff7fff for _ in range(n // 2)]


def reset_gpu(c):
    """GP1(00h). What an image leaves set up at hand-off is its own; in 480 line interlaced mode a fill skips the displayed field's lines."""
    c.m.write32(GP1, 0)


def fill_command(c, x, y, w, h):
    """GP0(02h): the command words and the halfword it paints."""
    r, g, b = c.rng.randrange(256), c.rng.randrange(256), c.rng.randrange(256)
    pixel = r >> 3 | (g >> 3) << 5 | (b >> 3) << 10
    return [0x02000000 | b << 16 | g << 8 | r, y << 16 | x, h << 16 | w], (pixel | pixel << 16,) * (w * h // 2)


def _upload(number, w, h):
    def fn(c):
        for i in range(3):
            c.m.reset_scratch()
            data = pixels(c, w * h)
            src = c.m.alloc(4 * len(data))
            c.m.put32(src, *data)
            x = 640 + 32 * i
            A(c, number, x, 0, w, h, src)
            A(c, 0x4e)
            got = vram(c, x, 0, w, h)
            c.expect(got == tuple(data), got)
    return fn


case("calls", "A0:46 GPU_dw", (0xa0, 0x46))(_upload(0x46, 8, 4))
case("calls", "A0:47 gpu_send_dma", (0xa0, 0x47))(_upload(0x47, 16, 4))


@case("calls", "A0:48 SendGP1Command", (0xa0, 0x48))
def send_gp1(c):
    for on in (1, 0, 1, 0):
        A(c, 0x48, 0x03000000 | on)
        got = (c.m.read32(GP1) >> 23) & 1
        c.expect(got == on, got)


def _words(number, whole):
    def fn(c):
        for i in range(3):
            c.m.reset_scratch()
            reset_gpu(c)
            command, want = fill_command(c, 640, 16 * i, 16, 8)
            if whole:
                src = c.m.alloc(16)
                c.m.put32(src, *command)
                got = A(c, number, src, len(command))
                c.expect(got == 0, got)
            else:
                for v in command:
                    A(c, number, v)
                c.expect(True)
            A(c, 0x4e)
            back = vram(c, 640, 16 * i, 16, 8)
            c.expect(back == want, back)
    return fn


case("calls", "A0:49 GPU_cw", (0xa0, 0x49))(_words(0x49, False))
case("calls", "A0:4A GPU_cwp", (0xa0, 0x4a))(_words(0x4a, True))


def linked_list(c, commands):
    """A GPU list in scratch memory: one node a command."""
    nodes = [c.m.alloc(4 + 4 * len(w)) for w in commands]
    for i, (at, w) in enumerate(zip(nodes, commands)):
        following = nodes[i + 1] & 0xffffff if i + 1 < len(nodes) else 0xffffff
        c.m.put32(at, len(w) << 24 | following, *w)
    return nodes[0]


@case("calls", "A0:4B send_gpu_linked_list", (0xa0, 0x4b))
def send_list(c):
    for i in range(3):
        c.m.reset_scratch()
        reset_gpu(c)
        one, two = fill_command(c, 640, 32 * i, 16, 8), fill_command(c, 672, 32 * i, 16, 8)
        A(c, 0x4b, linked_list(c, [one[0], two[0]]))
        c.m.run(2)
        back = vram(c, 640, 32 * i, 16, 8), vram(c, 672, 32 * i, 16, 8)
        c.expect(back == (one[1], two[1]), back)


@case("calls", "A0:4C gpu_abort_dma", (0xa0, 0x4c))
def abort_dma(c):
    got = A(c, 0x4c)
    c.expect(got == GP1, got)
    state = c.m.read32(0x1f8010a8) & 0x01000000, (c.m.read32(GP1) >> 29) & 3
    c.expect(state == (0, 0), state)


@case("calls", "A0:4D GetGPUStatus", (0xa0, 0x4d))
def gpu_status(c):
    stable = 0x007fffff & ~0x00002000
    for mode in (0x00, 0x01, 0x02, 0x03):
        c.m.write32(GP1, 0x08000000 | mode)
        got, direct = c.m.call(0xa0, 0x4d) & stable, c.m.read32(GP1) & stable
        c.expect(got == direct, got == direct)


@case("calls", "A0:4E gpu_sync", (0xa0, 0x4e))
def gpu_sync(c):
    for _ in range(3):
        got = A(c, 0x4e)
        c.expect(got == 0, got)
    A(c, 0x4b, linked_list(c, [fill_command(c, 640, 0, 16, 8)[0]]))
    got = A(c, 0x4e)
    left = (c.m.read32(GP1) >> 29) & 3
    c.expect(got == 0 and left == 0, (got, left))


# ---- TTY: output goes nowhere unless a serial port is fitted, so what is left to judge is that each call comes back ----
def _putchar(table, number):
    def fn(c):
        for ch in (65, 9, 10, 7):
            c.m.call(table, number, ch)
            c.expect(True)
    return fn


case("calls", "A0:3C putchar", (0xa0, 0x3c))(_putchar(0xa0, 0x3c))
case("calls", "B0:3D putchar", (0xb0, 0x3d))(_putchar(0xb0, 0x3d))


def _puts(table, number):
    def fn(c):
        for text in (b"", b"abc", b"a\tb\n"):
            c.m.reset_scratch()
            c.m.call(table, number, c.m.cstr(text))
            c.expect(True)
        c.m.call(table, number, 0)
        c.expect(True)
    return fn


case("calls", "A0:3E puts", (0xa0, 0x3e))(_puts(0xa0, 0x3e))
case("calls", "B0:3F puts", (0xb0, 0x3f))(_puts(0xb0, 0x3f))


@case("calls", "A0:3F printf", (0xa0, 0x3f))
def printf(c):
    """%n stores the length of what the conversions produced, which shows them without a terminal."""
    for _ in range(c.fuzz):
        c.m.reset_scratch()
        number, width = c.rng.randrange(0, 100000), c.rng.randrange(1, 12)
        text = word(c, 1, 8, b"abcXYZ").decode()
        kind = c.rng.choice(("d", "x", "X", "u", "o"))
        fmt, value = c.rng.choice((("<%" + kind + ">%n", number), ("%" + str(width) + "d%n", number), ("%s,%n", None), ("%c%c%n", 65)))
        out = c.m.data(bytes(4))
        first = c.m.cstr(text) if value is None else value
        args = (first, 66, out) if fmt == "%c%c%n" else (first, out)
        want = models.printf_count(fmt, [text.encode()] if value is None else [value, 66])
        c.m.call(0xa0, 0x3f, c.m.cstr(fmt), *args)
        got = c.m.u32(out)
        c.expect(got == want, got)


# ---- the small ones ----
@case("calls", "A0:44 FlushCache", (0xa0, 0x44))
def flush_cache(c):
    code = c.m.stub(mips.jr("ra"), mips.addiu("v0", "zero", 0))
    for _ in range(3):
        value = c.rng.randrange(1, 0x7fff)
        c.m.write(code, mips.words(mips.jr("ra"), mips.addiu("v0", "zero", value)))
        A(c, 0x44)
        got = c.m.fn(code)
        c.expect(got == value, got)


@case("calls", "A0:45 init_a0_b0_c0_vectors", (0xa0, 0x45))
def init_vectors(c):
    c.m.write(0x800000b0, bytes(16))
    c.m.write(0x800000c0, bytes(16))
    A(c, 0x45)
    A(c, 0x44)
    got = B(c, 0x09, 0xf1000000)
    c.expect(got == 1, got)
    got = C(c, 0x04)
    c.expect(got < layout.EVENTS, got)


@case("calls", "A0:52 GetSysSp", (0xa0, 0x52), unjudged="never returns")
def get_sys_sp(c):
    A(c, 0x52)
    c.expect(True)


def _zeros(table, numbers):
    def fn(c):
        for n in numbers:
            got = c.m.call(table, n, 1, 2, 3, 4)
            c.expect(got == 0, got)
    return fn


_A0_ZERO = (0x57, 0x58, 0x59, 0x5a, 0x73, 0x74, 0x75, 0x76, 0x77, 0x79, 0x7a, 0x7b, 0x7d, 0x7f, 0x80) + tuple(range(0x82, 0x90)) + (0xb0, 0xb1, 0xb3)
_C0_ZERO = (0x0e, 0x0f, 0x10, 0x11, 0x14)
case("calls", "A0: the entries documented to return 0", *[(0xa0, n) for n in _A0_ZERO])(_zeros(0xa0, _A0_ZERO))
case("calls", "C0: the entries documented to return 0", *[(0xc0, n) for n in _C0_ZERO])(_zeros(0xc0, _C0_ZERO))


@case("calls", "A0:94 CdromGetInt5errCode", (0xa0, 0x94))
def int5(c):
    at = c.m.data(bytes(8))
    A(c, 0x94, at, at + 4)
    c.expect(True)


def _devices(table, number, *args, then_open=True):
    """A call with no documented result: it comes back, and files on the disc still open."""
    def fn(c):
        c.m.call(table, number, *args)
        c.expect(True)
        if not then_open:
            return
        c.m.interrupts_on()                                                  # the disc cannot be read without them
        fd = c.m.call(0xa0, 0x00, c.m.cstr("cdrom:TINY.TXT;1"), 1)
        c.expect(fd < 16, fd < 16)
    return fn


case("calls", "A0:96 AddCDROMDevice", (0xa0, 0x96))(_devices(0xa0, 0x96))
case("calls", "A0:97 AddMemCardDevice", (0xa0, 0x97))(_devices(0xa0, 0x97))
case("calls", "A0:99 add_nullcon_driver", (0xa0, 0x99))(_devices(0xa0, 0x99))
# psx-spx names it and says nothing about what its flag does to the drive, so only its return is judged.
case("calls", "A0:9E SetCdromIrqAutoAbort", (0xa0, 0x9e))(_devices(0xa0, 0x9e, 1, 0, then_open=False))
case("calls", "B0:49 PrintInstalledDevices", (0xb0, 0x49))(_devices(0xb0, 0x49))
case("calls", "C0:12 InstallDevices", (0xc0, 0x12))(_devices(0xc0, 0x12, 0))
case("calls", "C0:13 FlushStdInOutPut", (0xc0, 0x13))(_devices(0xc0, 0x13))
case("calls", "C0:1B KernelRedirect", (0xc0, 0x1b))(_devices(0xc0, 0x1b, 0))
case("calls", "C0:1C AdjustA0Table", (0xc0, 0x1c))(_devices(0xc0, 0x1c))


@case("calls", "B0:59 testdevice", (0xb0, 0x59))
def test_device(c):
    for name in ("cdrom:", "bu00:", "tty00:"):
        B(c, 0x59, c.m.cstr(name))
        c.expect(True)


def _handlers(number, *args):
    """A call that puts the kernel's own handlers in: afterwards the syscalls still answer and kernel calls still work."""
    def fn(c):
        C(c, number, *args)
        c.expect(True)
        c.m.syscall(2)
        first = c.m.syscall(1)
        c.expect(first == 1, first)
        got = C(c, 0x04)
        c.expect(got < layout.EVENTS, got)
    return fn


case("calls", "C0:00 EnqueueTimerAndVblankIrqs", (0xc0, 0x00))(_handlers(0x00, 1))
case("calls", "C0:01 EnqueueSyscallHandler", (0xc0, 0x01))(_handlers(0x01, 0))
case("calls", "C0:0C InitDefInt", (0xc0, 0x0c))(_handlers(0x0c, 3))
case("calls", "C0:0D SetIrqAutoAck", (0xc0, 0x0d))(_handlers(0x0d, 3, 1))


@case("calls", "C0:07 InstallExceptionHandlers", (0xc0, 0x07))
def install_exception_handlers(c):
    c.m.write(0x80000080, bytes(16))
    C(c, 0x07)
    A(c, 0x44)
    c.expect(any(c.m.read(0x80000080, 16)))
    c.m.syscall(2)
    got = c.m.syscall(1)
    c.expect(got == 1, got)


@case("calls", "A0:9F SetMem", (0xa0, 0x9f))
def set_mem(c):
    for size in (8, 2, 8, 2):
        A(c, 0x9f, size)
        got = c.m.u32(0x80000060)
        c.expect(got == size, got)


def bcd_date(v):
    digits = "%08x" % v
    return digits.isdigit() and 1990 <= int(digits[:4]) <= 2099 and 1 <= int(digits[4:6]) <= 12 and 1 <= int(digits[6:]) <= 31


@case("calls", "A0:B4 GetSystemInfo", (0xa0, 0xb4))
def system_info(c):
    got = A(c, 0xb4, 0)
    c.expect(bcd_date(got))                                                   # the date is the image's own
    at = A(c, 0xb4, 2)
    c.expect((at & 0x1fffffff) != 0 and any(c.m.ops([(layout.OP_READ32, at & ~3, 0)])))
    got = A(c, 0xb4, 5)
    c.expect(got == 2048, got)
    for index in (0x0f, 0x10, 0x100, 0xffffffff):
        got = A(c, 0xb4, index)
        c.expect(got == 0, got)


def _rom_glyph(c, code):
    got = B(c, 0x51, code)
    c.expect(0xbfc00000 <= got <= 0xbfc7ffff, 0xbfc00000 <= got <= 0xbfc7ffff)   # where a glyph sits is the image's own


@case("calls", "B0:51 Krom2RawAdd", (0xb0, 0x51))
def krom_address(c):
    for code in (0x8140, 0x8260, 0x889f, 0x9872):
        _rom_glyph(c, code)
    for code in (0x0000, 0x813f, 0xffff):
        got = B(c, 0x51, code)
        c.expect(got == 0xffffffff, got)


def named(first: int, last: int):
    """The Shift-JIS codes of a range that JIS X 0208 gives a character, in order."""
    out = []
    for code in range(first, last + 1):
        try:
            code.to_bytes(2, "big").decode("shift_jis")
        except UnicodeDecodeError:
            continue
        out.append(code)
    return out


KANJI_SETS = ((0x8140, 0x84be, 0xbfc66000, 524), (0x889f, 0x9872, 0xbfc69d68, 2965))


@case("calls", "B0:53 Krom2Offset", (0xb0, 0x53), (0xb0, 0x51))
def krom_offset(c):
    """ "the address of each named code is the set's start + 30 x the number of named codes before it in the set", "`Krom2Offset(code)`
    (`B0:53`) returns that number", "A code inside set 2's range that names no character (`81ADh`): `Krom2Offset` returns the code itself
    and `Krom2RawAdd` the set's start + 30 x the code" """
    for first, last, start, count in KANJI_SETS:
        codes = named(first, last)
        c.expect(len(codes) == count, len(codes))
        for n in [0, 1, len(codes) - 1] + [c.rng.randrange(len(codes)) for _ in range(5)]:
            got = B(c, 0x53, codes[n]), B(c, 0x51, codes[n] | 0x10000)
            c.expect(got == (n, start + 30 * n), got)
    got = B(c, 0x53, 0x81ad), B(c, 0x51, 0x81ad)
    c.expect(got == (0x81ad, 0xbfc66000 + 30 * 0x81ad), got)


@case("calls", "B0:56 GetC0Table", (0xb0, 0x56))
def c0_table(c):
    table = B(c, 0x56)
    via_table = c.m.fn(c.m.u32(table + 4 * 0x04))                             # calling the entry does what calling C0h does
    direct = C(c, 0x04)
    c.expect(via_table == direct and direct < layout.EVENTS, via_table == direct)


@case("calls", "B0:57 GetB0Table", (0xb0, 0x57))
def b0_table(c):
    table = B(c, 0x57)
    got = c.m.fn(c.m.u32(table + 4 * 0x09), 0xf1000000)
    c.expect(got == 1, got)
    c.m.put32(table + 4 * 0x09, c.m.helper("counter_cb"))                     # an entry a program patches is the one a call reaches
    A(c, 0x44)
    B(c, 0x09, 0xf1000000)
    c.expect(c.m.counter("callback") == 1, c.m.counter("callback"))


# ---- what psx-spx says of the upload calls' caller and of the device entries ----
def _left_for_caller(c, number, w, h, src):
    """The caller's four words from sp+4 after A0:`number`(640, 7, w, h, src), which were zero but for the last, `src`, before it."""
    out = c.m.alloc(16)
    copy = [[mips.lw("t1", 4 + 4 * i, "sp"), mips.NOP, mips.sw("t1", 4 * i, "t0")] for i in range(4)]
    c.m.fn(c.m.stub(mips.addiu("sp", "sp", -40), mips.sw("ra", 36, "sp"), mips.li("t0", src), mips.sw("t0", 16, "sp"),
                    *[mips.sw("zero", at, "sp") for at in (4, 8, 12)], mips.li("a0", 640), mips.li("a1", 7), mips.li("a2", w), mips.li("a3", h),
                    mips.li("t2", 0xa0), mips.jalr("t2"), mips.addiu("t1", "zero", number), mips.li("t0", out), *[i for step in copy for i in step],
                    mips.lw("ra", 36, "sp"), mips.NOP, mips.jr("ra"), mips.addiu("sp", "sp", 40)))
    return [c.m.u32(out + 4 * i) for i in range(4)]


@case("calls", "A0:46 GPU_dw leaves its arguments and the data's end with the caller", (0xa0, 0x46))
def upload_leftovers(c):
    src = c.m.data(bytes(64))
    got = _left_for_caller(c, 0x46, 8, 4, src)
    c.expect(got == [7, 8, 4, src + 64], got)


@case("calls", "A0:47 gpu_send_dma leaves its arguments with the caller", (0xa0, 0x47))
def dma_leftovers(c):
    got = _left_for_caller(c, 0x47, 16, 4, c.m.data(bytes(128)))
    c.expect(got[:3] == [7, 16, 4], got)


# The A0h entries psx-spx names as a device's functions: number -> where that function is in the device control block. Keyed by the block's sector
# size (psx-spx, "BIOS Control Blocks": cdrom 800h, bu 80h, tty 1), since a name may be in ROM. The CD drive has no close of its own to name.
DEVICE_ENTRIES = {
    1: {0x5c: 0x14, 0x5d: 0x18},
    0x800: {0x5f: 0x14, 0x60: 0x24, 0x62: 0x34, 0x63: 0x38, 0x64: 0x40},
    0x80: {0x65: 0x14, 0x66: 0x24, 0x67: 0x28, 0x68: 0x1c, 0x69: 0x34, 0x6a: 0x38, 0x6b: 0x2c, 0x6c: 0x30, 0x6d: 0x3c, 0x6e: 0x44},
}


@case("calls", "A0:5C to 6E are the device table's own functions", *[(0xa0, n) for entries in DEVICE_ENTRIES.values() for n in entries])
@fw.ours_only
def device_entries(c):
    table, size = c.m.u32(0x150), c.m.u32(0x154)
    devices = {c.m.u32(at + 8): at for at in range(table, table + size, 0x50) if c.m.u32(at)}
    for sector, entries in DEVICE_ENTRIES.items():
        block = devices[sector]
        c.expect(all(c.m.u32(0x200 + 4 * n) == c.m.u32(block + at) != 0 for n, at in entries.items()), sector)
