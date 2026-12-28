# SPDX-License-Identifier: MPL-2.0
"""Every address each call writes, against the list of what it may. A program owns all memory the list does not name, so a new one is a fault: a disk can be
damaged by it. Run on the built image (drivesim.py); a new entry in pins.toml needs a row here."""
import os
import tomllib
import unittest

import drivesim
import test_drive as t               # first: it puts the test carts' builder on the path
import cases

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "pins.toml"), "rb") as f:
    PINS = {s["name"]: s["address"] for s in tomllib.load(f)["symbol"]}
IMAGE = b""

# Not called by programs: the interrupt dispatch and the reset path. What they write during a disk call or VINTWait is covered by that call's row.
NOT_CALLS = {"NMIEntry", "NmiVintWait", "IrqTransfer", "IrqSkipBytes", "IrqHi", "IrqAckDelay", "IrqEntry", "ResetEntry"}

STUB = 0x6800                           # a routine of the program's own, for the calls that read the address after their caller's JSR


def span(first, last=None):
    return set(range(first, (first if last is None else last) + 1))


# ---- what a call may write (pushes and the stack below its caller's aside) ----
DISK = span(0x00, 0x0E) | span(0xF9, 0xFA) | span(0x101)        # temporaries, the $4026 and $4025 shadows, the IRQ selector (put back)
LOADED = span(0x7400, 0x740F) | span(0x7440, 0x744F)            # the two files the list names
INFORMATION = span(0x7C00, 0x7C1E)                              # GetDiskInfo's buffer for two files
PADS = span(0x00, 0x01) | span(0xF5, 0xF8)
OBJECT = span(0x02, 0x0C) | span(0x210, 0x21F)

ALLOWED = {
    "Delay131": set(), "Delayms": set(), "SetScroll": set(), "SpriteDMA": set(),
    "DisPFObj": span(0xFE), "EnPFObj": span(0xFE), "DisObj": span(0xFE), "EnObj": span(0xFE), "DisPF": span(0xFE), "EnPF": span(0xFE),
    "DriveTail": span(0xFA),
    "VINTWait": span(0x100) | span(0xFF),                       # the NMI selector (put back), the PPUCTRL shadow
    "LoadFiles": DISK | LOADED, "GetDiskInfo": DISK | INFORMATION,
    **{n: DISK for n in ("AppendFile", "WriteFile", "CheckFileCount", "AdjustFileCount", "SetFileCount1", "SetFileCount", "CheckDiskHeader",
                         "GetNumFiles", "SetNumFiles", "SkipFiles", "FileMatchTest", "WaitBlock")},
    "LoadFileData": DISK | LOADED,
    "FetchArgs": span(0x00, 0x06), "FetchArgsProtect": span(0x00, 0x06),     # and the return address of the routine's caller
    "VRAMStructWrite": span(0x00, 0x01) | span(0x05, 0x06) | span(0xFF),
    "FetchDirectPtr": span(0x00, 0x01) | span(0x05, 0x06),
    "WriteVRAMBuffer": span(0xFF) | span(0x301, 0x302),
    "ReadVRAMBuffer": {0x342, 0x345},                           # the data byte of each of the two entries
    "PrepareVRAMString": span(0x00, 0x06) | span(0x301, 0x30A),
    "PrepareVRAMStringZp": span(0x05, 0x06) | span(0x02, 0x03) | span(0x301, 0x30A),
    "PrepareVRAMStrings": span(0x00, 0x06) | span(0x301, 0x30E),
    "GetVRAMBufferByte": span(0x343, 0x344),                    # a miss stores the key in the entry
    "Pixel2NamConv": span(0x00, 0x01), "Nam2PixelConv": span(0x02, 0x03),
    "Random": span(0x00) | span(0x20, 0x23),                    # the bytes the caller named
    "CounterLogic": span(0x00) | span(0x30, 0x35),
    "ReadPads": span(0x00, 0x01) | span(0xF5, 0xF6), "OrPads": span(0xF5, 0xF6),
    "ReadDownPads": PADS, "ReadOrDownPads": PADS, "ReadDownVerifyPads": PADS,
    "ReadOrDownVerifyPads": PADS | span(0x02, 0x05),
    "ReadDownExpPads": PADS | span(0xF1, 0xF4),
    "VRAMFill": span(0x00, 0x02) | span(0xFF),
    "MemFill": span(0x00, 0x01) | span(0x500, 0x6FF),           # the pages asked for
    "JumpEngine": span(0x00, 0x01),
    "ReadKeyboard": span(0x00, 0x09) | span(0xFB),              # $09 holds a row's half while the other is read
    "LoadTileset": span(0x00, 0x04) | span(0xFF) | span(0x7000, 0x702F),     # the last: three tiles read into the caller's buffer
    "UploadObject": OBJECT,
}


def put(m, at, data):
    for i, b in enumerate(data):
        m.write(at + i, b)


def written(m, target, inline=b"", a=0, x=0, y=0):
    """The RAM and PRG-RAM addresses one call stores to, its own live stack aside. VINTWait gets the NMI it waits for."""
    seen, running, low, caller = set(), [False], [m.s], m.s
    write, step = m.write, m.step

    def record(at, value):
        if running[0] and (at < 0x2000 or 0x6000 <= at < 0xE000):
            seen.add(at & 0x7FF if at < 0x2000 else at)
        write(at, value)

    def watched():
        running[0] = True                       # the first step is the caller's JSR: what was stored before it is the test's own setup
        if target == PINS["VINTWait"] and m.read(m.pc) in (0xD0, 0xF0) and m.read(m.pc + 1) == 0xFE:
            for v in (m.pc >> 8, m.pc & 0xFF, m.p):
                m.push(v)
            m.pc = m.word(0xFFFA)
        step()
        low[0] = min(low[0], m.s)

    m.write, m.step = record, watched
    try:
        m.call(target, inline, a, x=x, y=y)
    finally:
        m.write, m.step = write, step
    return {at for at in seen if not 0x100 + low[0] < at <= 0x100 + caller}


def machine():
    m = drivesim.Machine(IMAGE, t.blocks())
    m.s = t.S_CALLER
    return m


def disk_runs(name):
    """The eight calls with inline pointers: on success and on each way of failing."""
    target, a = t.CALLS[name]
    inline = {t.LOAD: t.le(t.AT_ID) + t.le(t.AT_LIST), t.APPEND: t.le(t.AT_ID) + t.le(t.AT_HEADER), t.WRITE: t.le(t.AT_ID) + t.le(t.AT_HEADER),
              t.INFO: t.le(t.AT_INFO)}.get(target, t.le(t.AT_ID))
    for error in ("ok", "wrong-id", "no-disk", "protected", "failed-verify"):
        m = t.machine()
        if error == "wrong-id":
            m.write(t.AT_ID, 0x55)
        m.inserted, m.protected, m.bad_writes = error != "no-disk", error == "protected", error == "failed-verify"
        yield error, written(m, target, inline, a)


def session(steps=()):
    """A program's own disk loop up to the calls in `steps`: CheckDiskHeader has started the drive; pointers in $00-$03, $04 the level of these calls."""
    m = t.machine()
    put(m, 0x00, t.le(t.AT_ID) + t.le(t.AT_LIST))
    for name, a in steps:
        m.write(0x04, m.s - 2)
        m.call(PINS[name], a=a)
    m.write(0x04, m.s - 2)
    return m


def session_runs(name):
    """The low-level calls that check the disk or the drive: on success and on each way of failing."""
    for error in ("ok", "wrong-id", "no-disk", "protected"):
        m = session([] if name == "CheckDiskHeader" else [("CheckDiskHeader", 0)])
        if error == "wrong-id":
            m.write(t.AT_ID, 0x55)
        m.inserted, m.protected = error != "no-disk", error == "protected"
        m.write(0x06, 2)
        yield error, written(m, PINS[name], a=3)


HEADER = (("CheckDiskHeader", 0), ("GetNumFiles", 0))              # the head is before the first file's header block
MATCHED = HEADER + (("WaitBlock", 3), ("FileMatchTest", 0))


def loop_runs(name, steps, label="ok", a=0):
    m = session(steps)
    yield label, written(m, PINS[name], a=a)


def stub_runs(name, code, inline, a=0):
    """A call that takes what follows its caller's caller's JSR, made through a routine of the program's own."""
    m = machine()
    put(m, STUB, bytes([0x20, PINS[name] & 0xFF, PINS[name] >> 8]) + code)
    yield "stub", written(m, STUB, inline, a)


def one(name, label="", setup=None, inline=b"", a=0, x=0, y=0):
    m = machine()
    if setup:
        setup(m)
    yield label, written(m, PINS[name], inline, a, x, y)


def keyboard(m):
    read = m.read
    m.read = lambda at: 0x1E if at == 0x4017 else read(at)      # every row answers


def thing(flag):
    """UploadObject's structure: one column of four sprites at OAM offset $10."""
    return lambda m: (put(m, 0x00, t.le(0x7000)), put(m, 0x7000, bytes([flag, 0x20, 0, 0x30, 0, 0, 0, 0x40, 0, 0, 0x14, 0x10])))


def text(limit, first=()):
    return lambda m: (put(m, 0x300, bytes([limit, 0])), put(m, 0x7000, bytes(first) + bytes(range(8))))


def runs():
    """(call, label, addresses written) for every row of ALLOWED."""
    out = {}
    for name in t.CALLS:
        out[name] = disk_runs(name)
    for name in ("CheckDiskHeader", "GetNumFiles", "SetNumFiles", "SkipFiles"):
        out[name] = session_runs(name)
    for name in ("Delay131", "DisPFObj", "EnPFObj", "DisObj", "EnObj", "DisPF", "EnPF", "SetScroll", "SpriteDMA", "DriveTail", "ReadPads", "OrPads",
                 "ReadDownPads", "ReadOrDownPads", "ReadDownVerifyPads", "ReadOrDownVerifyPads", "ReadDownExpPads"):
        out[name] = one(name)
    records = bytes([0x20, 0, 0x02, 1, 2, 0x4C, 0x10, 0x70, 0x3F, 0, 0x41, 5, 0xFF, 0, 0, 0, 0x21, 0, 1, 9, 0x60])     # with a call and a return
    out["Delayms"] = one("Delayms", y=2)
    out["VINTWait"] = one("VINTWait", setup=lambda m: m.write(0x100, 0xC0))
    out["WaitBlock"] = [*loop_runs("WaitBlock", HEADER, a=3), *loop_runs("WaitBlock", HEADER, "wrong block", a=4)]
    out["FileMatchTest"] = loop_runs("FileMatchTest", HEADER + (("WaitBlock", 3),))
    out["LoadFileData"] = loop_runs("LoadFileData", MATCHED)
    for name in ("FetchArgs", "FetchArgsProtect"):
        out[name] = stub_runs(name, bytes([0x60]), t.le(0x7000) + t.le(0x7100), a=0xFF)
    out["VRAMStructWrite"] = one("VRAMStructWrite", setup=lambda m: put(m, 0x7000, records), inline=t.le(0x7000))
    out["WriteVRAMBuffer"] = one("WriteVRAMBuffer", setup=lambda m: put(m, 0x302, bytes([0x20, 0, 2, 1, 2, 0x3F, 0, 1, 9, 0xFF])))
    out["ReadVRAMBuffer"] = one("ReadVRAMBuffer", setup=lambda m: put(m, 0x340, bytes([0x20, 0, 0, 0x21, 0, 0])), x=0x40, y=2)
    out["PrepareVRAMString"] = [*one("PrepareVRAMString", "fits", text(0x7D), t.le(0x7000), a=0x20, y=5),
                                *one("PrepareVRAMString", "full", text(3), t.le(0x7000), a=0x20, y=5)]
    out["PrepareVRAMStringZp"] = [run for case, limit in (("fits", 0x7D), ("full", 3))
                                  for run in one("PrepareVRAMStringZp", case, lambda m: (text(limit)(m), put(m, 0x00, bytes([0x00, 0x70, 0x00, 0x20, 5]))))]
    out["PrepareVRAMStrings"] = one("PrepareVRAMStrings", setup=text(0x7D, [0x23]), inline=t.le(0x7000), a=0x20)
    out["GetVRAMBufferByte"] = one("GetVRAMBufferByte", setup=lambda m: put(m, 0x00, bytes([0x20, 0])), x=0x40, y=2)
    out["Pixel2NamConv"] = one("Pixel2NamConv", setup=lambda m: put(m, 0x02, bytes([100, 200])))
    out["Nam2PixelConv"] = one("Nam2PixelConv", setup=lambda m: put(m, 0x00, bytes([0x21, 0x44])))
    out["Random"] = one("Random", setup=lambda m: put(m, 0x20, bytes([1, 2, 3, 4])), x=0x20, y=4)
    out["CounterLogic"] = one("CounterLogic", x=0x30, a=0x33, y=0x35)
    out["VRAMFill"] = [*one("VRAMFill", "nametable", a=0x20, x=0x24), *one("VRAMFill", "pattern", a=0x01, y=1)]
    out["MemFill"] = one("MemFill", a=0x55, x=0x05, y=0x06)
    out["FetchDirectPtr"] = stub_runs("FetchDirectPtr", bytes([0x60]), t.le(0x7000))
    out["JumpEngine"] = stub_runs("JumpEngine", t.le(STUB + 0x10) * 2 + bytes(9) + bytes([0x60]), b"", a=1)     # the target: an RTS at STUB + $10
    out["ReadKeyboard"] = [*one("ReadKeyboard", "absent"), *one("ReadKeyboard", "present", keyboard)]
    out["LoadTileset"] = [run for flags in (0, 1, 2, 4)
                          for run in one("LoadTileset", "flags %d" % flags, lambda m: put(m, 0x7000, bytes(range(64))), t.le(0x7000),
                                         a=flags, y=0x10, x=3)]
    out["UploadObject"] = [run for flag in (0x00, 0x80, 0x01) for run in one("UploadObject", "flag $%02X" % flag, thing(flag))]
    return out


def setUpModule():
    global IMAGE
    IMAGE = t.IMAGE = drivesim.build_image()


class WritesTest(unittest.TestCase):
    def test_every_entry_is_listed(self):
        self.assertEqual(set(ALLOWED), set(PINS) - NOT_CALLS)

    def test_no_call_writes_an_address_it_may_not(self):
        found = runs()
        self.assertEqual(set(found), set(ALLOWED))
        for name, results in found.items():
            for label, addresses in results:
                with self.subTest(name=name, label=label):
                    self.assertEqual(["$%04X" % at for at in sorted(addresses - ALLOWED[name])], [])


if __name__ == "__main__":
    unittest.main()
