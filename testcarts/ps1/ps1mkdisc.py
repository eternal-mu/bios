#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
"""Builds the PlayStation test disc: a CD-ROM XA image (Mode 2 Form 1, 2352 byte sectors) with SYSTEM.CNF, the probe and a few data files.
Standard library only, nothing proprietary: the 16 sectors of the licence area are blank. The three region images differ only in the boot file's
name, which has the serial shape emulators take the region from.

  ps1mkdisc.py disc PROBE.EXE OUTDIR      na, eu and jp .bin/.cue
  ps1mkdisc.py exe CODE.bin OUT.exe       a PS-EXE from a raw image linked at the load address
  ps1mkdisc.py header OUT.h               ps1layout.py as a C header for the probe
"""
import os
import random
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ps1layout as layout  # noqa: E402
import ps1mips as mips  # noqa: E402

REGIONS = ("na", "eu", "jp")
BOOT_NAMES = {"na": "SLUS_999.99", "eu": "SLES_999.99", "jp": "SLPS_999.99"}
SECTOR = 2352
DATA_SIZE = 70000          # DATA.BIN: seeded bytes, longer than several sectors and not a multiple of one
NESTED = b"A file one directory down.\r\n"
TINY = b"tiny"
SECOND = b"other"          # SECOND.TXT: only the disc a check swaps in has it


def data_file():
    return random.Random(1).randbytes(DATA_SIZE)


def ps_exe(code, at=layout.LOAD, gp=0, fill=(0, 0), stack=(layout.STACK, 0)):
    code = code + bytes(-len(code) % 2048)
    head = bytearray(2048)
    head[:8] = b"PS-X EXE"
    struct.pack_into("<4I", head, 0x10, at, gp, at, len(code))
    struct.pack_into("<4I", head, 0x28, fill[0], fill[1], stack[0], stack[1])
    return bytes(head) + code


def sub_exe():
    """SUB.EXE: stores a0, a1, gp and sp at SUB_OUT, then returns."""
    code = mips.words(mips.li("t0", layout.SUB_OUT), mips.sw("a0", 0, "t0"), mips.sw("a1", 4, "t0"), mips.sw("gp", 8, "t0"),
                      mips.sw("sp", 12, "t0"), mips.jr("ra"), mips.NOP)
    return ps_exe(code, at=layout.SUB_AT, gp=layout.SUB_GP, fill=(layout.SUB_FILL, layout.SUB_FILL_SIZE),
                  stack=(layout.SUB_STACK, layout.SUB_STACK_SIZE))


def bcd(n):
    return (n // 10) << 4 | n % 10


def _tables():
    f, b, c = [0] * 256, [0] * 256, [0] * 256
    for i in range(256):
        j = ((i << 1) ^ (0x11d if i & 0x80 else 0)) & 0xff
        f[i] = j
        b[i ^ j] = i
        v = i
        for _ in range(8):
            v = (v >> 1) ^ (0xd8018001 if v & 1 else 0)
        c[i] = v
    return f, b, c


_F, _B, _C = _tables()


def edc(data):
    v = 0
    for x in data:
        v = (v >> 8) ^ _C[(v ^ x) & 0xff]
    return v


def _parity(sector, count, length, mult, inc, dest):
    for major in range(count):
        at = (major >> 1) * mult + (major & 1)
        a = b = 0
        for _ in range(length):
            x = sector[12 + at]
            at = (at + inc) % (count * length)
            a, b = _F[a ^ x], b ^ x
        a = _B[_F[a] ^ b]
        sector[dest + major] = a
        sector[dest + count + major] = a ^ b


def sector(lba, data):
    s = bytearray(SECTOR)
    s[1:11] = b"\xff" * 10
    s[16:24] = bytes([0, 0, 8, 0]) * 2
    s[24:24 + len(data)] = data
    struct.pack_into("<I", s, 2072, edc(s[16:2072]))
    _parity(s, 86, 24, 2, 86, 0x81c)     # ECC is computed with the header zero, so it is written after
    _parity(s, 52, 43, 86, 88, 0x8c8)
    total = lba + 150
    s[12:16] = bytes([bcd(total // 4500), bcd(total // 75 % 60), bcd(total % 75), 2])
    return bytes(s)


def _both16(v):
    return struct.pack("<H", v) + struct.pack(">H", v)


def _both32(v):
    return struct.pack("<I", v) + struct.pack(">I", v)


def _record(name, lba, size, directory=False):
    length = 33 + len(name) + (1 - len(name) % 2)
    r = bytes([length, 0]) + _both32(lba) + _both32(size) + bytes([100, 1, 1, 0, 0, 0, 0]) + bytes([2 if directory else 0, 0, 0]) + _both16(1)
    r += bytes([len(name)]) + name
    return r.ljust(length, b"\0")


def _directory(own, parent, entries):
    out = _record(b"\0", own, 2048, True) + _record(b"\1", parent, 2048, True)
    for name, lba, size, is_dir in sorted(entries):
        out += _record(name.encode(), lba, size, is_dir)
    assert len(out) <= 2048
    return out


def system_cnf(region):
    return ("BOOT = cdrom:\\%s;1\r\nTCB = %X\r\nEVENT = %X\r\nSTACK = %08X\r\n"
            % (BOOT_NAMES[region], layout.THREADS, layout.EVENTS, layout.STACK)).encode()


def patching_exe():
    """A boot program that puts its own routine in the A table's SystemError entry (A0h:A1h) and returns. The routine stores a0, a1 and
    RETURN_MARK at SUB_OUT and stays."""
    head = mips.words(mips.li("t0", 0x200 + 0xa1 * 4), mips.li("t1", layout.LOAD + 0x100), mips.sw("t1", 0, "t0"), mips.jr("ra"), mips.NOP)
    routine = mips.words(mips.li("t0", layout.SUB_OUT), mips.sw("a0", 0, "t0"), mips.sw("a1", 4, "t0"), mips.li("t1", RETURN_MARK),
                         mips.sw("t1", 8, "t0"), mips.branch(-1), mips.NOP)
    return ps_exe(head.ljust(0x100, b"\0") + routine)


def with_memfill(exe):
    """The program grown to MEMFILL_AT, then a sector of MEMFILL_MARK whose first half its header asks to have zero-filled."""
    body = exe[2048:].ljust(MEMFILL_AT - layout.LOAD, b"\0") + bytes([MEMFILL_MARK]) * 2048
    head = bytearray(exe[:2048])
    struct.pack_into("<I", head, 0x1c, len(body))
    struct.pack_into("<2I", head, 0x28, MEMFILL_AT, 1024)
    return bytes(head) + body


MEMFILL_AT, MEMFILL_MARK = 0x80030000, 0x55
RETURN_MARK = 0x52455431
LONG_ARGS = b"".join(b"%03d," % i for i in range(50))


def _cnf(boot, *rest, end="\r\n"):
    return "".join(line + end for line in ("BOOT = " + boot,) + (rest or ("TCB = 4", "EVENT = 10", "STACK = 801FFF00"))).encode()


def variants(name):
    """The discs that differ in what starts them: key -> (SYSTEM.CNF or None, the program's file name, the program or
    None for the probe). `name` is the region's boot file name."""
    path = "cdrom:\\%s;1" % name
    forms = "\r\n".join(["", "; a line that is no key", "tcb = 2", "  TCB = 9", "\tEVENT = 30", " STACK = 801FD000", "TCB = 3", "TCB = 7", "EVENT = C", "EVENT = 20", "STACK = 801FFE00",
                         "STACK = 801FF000", "BOOT\t=\t cdrom:%s abc" % name, " BOOT = cdrom:\\NOTHERE.EXE;1", ""]).encode()
    lines = ("TCB = 4", "EVENT = 10", "STACK = 801FFF00")
    return {
        "forms": (forms, name, None),
        "lower": (_cnf("cdrom:\\%s" % name.lower()), name, None),
        "spaces": (_cnf(path + "   two"), name, None),
        "long": (_cnf(path + " " + LONG_ARGS.decode()), name, None),
        "lf": (_cnf(path, *lines, end="\n"), name, None),
        "stack0": (_cnf(path, "TCB = 4", "EVENT = 10", "STACK = 0"), name, None),
        "stack0x": (_cnf(path, "TCB = 4", "EVENT = 10", "STACK = 0x801FFF00"), name, None),
        "psxexe": (None, "PSX.EXE", None),
        "cr": (_cnf(path, *lines, end="\r"), name, None),
        "slash": (_cnf("cdrom:/%s;1" % name), name, None),
        "nothing": (None, name, None),
        "missing": (_cnf("cdrom:\\NOTHERE.EXE;1"), name, None),
        "returns": (_cnf(path), name, patching_exe()),
        "second": (_cnf(path), name, None),
        "fill": (_cnf(path), name, None),
    }


def image(exe, region, variant=None):
    pvd_at, root_at, sub_at = 16, 22, 23
    name, cnf = BOOT_NAMES[region], system_cnf(region)
    if variant:
        cnf, name, program = variants(name)[variant]
        exe = program or exe
        if variant == "fill":
            exe = with_memfill(exe)
    files = [(name + ";1", exe), ("DATA.BIN;1", data_file()), ("TINY.TXT;1", TINY), ("SUB.EXE;1", sub_exe())]
    if cnf is not None:
        files.insert(0, ("SYSTEM.CNF;1", cnf))
    if variant == "second":
        files.append(("SECOND.TXT;1", SECOND))
    sectors = {}
    at = 24
    entries = []
    for name, body in files + [("NESTED.TXT;1", NESTED)]:
        for i in range(0, max(len(body), 1), 2048):
            sectors[at + i // 2048] = body[i:i + 2048]
        entries.append((name, at, len(body), False))
        at += max(1, (len(body) + 2047) // 2048)
    nested = entries.pop()
    sectors[root_at] = _directory(root_at, root_at, entries + [("DIR1", sub_at, 2048, True)])
    sectors[sub_at] = _directory(sub_at, root_at, [nested])
    total = at + 150    # trailing blank sectors, so a read-ahead past the last file stays on the disc

    def table(order):
        out = bytes([1, 0]) + struct.pack(order + "I", root_at) + struct.pack(order + "H", 1) + b"\0\0"
        return out + bytes([4, 0]) + struct.pack(order + "I", sub_at) + struct.pack(order + "H", 1) + b"DIR1"

    sectors[18] = sectors[19] = table("<")
    sectors[20] = sectors[21] = table(">")
    pvd = bytearray(2048)
    pvd[:8] = b"\x01CD001\x01\x00"
    pvd[8:40] = b"PLAYSTATION".ljust(32)    # the system identifier a CD-ROM XA disc for this console carries
    pvd[40:72] = b"RELIABIOS_TEST".ljust(32)
    pvd[80:88] = _both32(total)
    pvd[120:124] = _both16(1)
    pvd[124:128] = _both16(1)
    pvd[128:132] = _both16(2048)
    pvd[132:140] = _both32(len(table("<")))
    struct.pack_into("<2I", pvd, 140, 18, 19)
    struct.pack_into(">2I", pvd, 148, 20, 21)
    pvd[156:190] = _record(b"\0", root_at, 2048, True)
    pvd[1024:1032] = b"CD-XA001"
    pvd[881] = 1
    sectors[pvd_at] = bytes(pvd)
    sectors[pvd_at + 1] = b"\xffCD001\x01"
    return b"".join(sector(i, sectors.get(i, b"")) for i in range(total))


def write(directory, exe, region):
    with open(os.path.join(directory, region + ".bin"), "wb") as f:
        f.write(image(exe, region))
    return _cue(directory, region)


def _cue(directory, name):
    cue = os.path.join(directory, name + ".cue")
    with open(cue, "w", encoding="ascii") as f:
        f.write('FILE "%s.bin" BINARY\n  TRACK 01 MODE2/2352\n    INDEX 01 00:00:00\n' % name)
    return cue


def write_good_then_bad(directory, exe, region):
    """A playlist of two discs: the region's test disc, then one with nothing readable on it (blank sectors). A core may refuse to load a playlist
    whose first disc it cannot read, so the runner swaps to the second before the power-on frame."""
    with open(os.path.join(directory, "bad.bin"), "wb") as f:
        f.write(b"".join(sector(i, b"") for i in range(600)))
    _cue(directory, "bad")
    write(directory, exe, region)
    playlist = os.path.join(directory, "discs.m3u")
    with open(playlist, "w", encoding="ascii") as f:
        f.write("%s.cue\nbad.cue\n" % region)
    return playlist


def write_good_then_variant(directory, exe, region, variant):
    """A playlist of the region's test disc, then a variant of it. A core may refuse to load a playlist whose first disc it does not
    understand, so the harness swaps to the second before the power-on frame."""
    write(directory, exe, region)
    with open(os.path.join(directory, variant + ".bin"), "wb") as f:
        f.write(image(exe, region, variant))
    _cue(directory, variant)
    playlist = os.path.join(directory, "discs.m3u")
    with open(playlist, "w", encoding="ascii") as f:
        f.write("%s.cue\n%s.cue\n" % (region, variant))
    return playlist


def header():
    out = ["// SPDX-License-Identifier: MPL-2.0", "// Generated from testcarts/ps1/ps1layout.py: never edit."]
    for k, v in vars(layout).items():
        if k.isupper() and isinstance(v, int):
            out.append("#define %s 0x%Xu" % (k, v))
    for prefix, names in (("SNAP", layout.SNAPSHOT), ("HELP", layout.HELPERS), ("CNT", layout.COUNTERS)):
        out += ["#define %s_%s %d" % (prefix, n, i) for i, n in enumerate(names)]
    return "\n".join(out) + "\n"


def main(argv):
    if len(argv) == 4 and argv[1] == "disc":
        with open(argv[2], "rb") as f:
            exe = f.read()
        os.makedirs(argv[3], exist_ok=True)
        for r in REGIONS:
            write(argv[3], exe, r)
    elif len(argv) == 4 and argv[1] == "exe":
        with open(argv[2], "rb") as f:
            code = f.read()
        with open(argv[3], "wb") as f:
            f.write(ps_exe(code))
    elif len(argv) == 3 and argv[1] == "header":
        os.makedirs(os.path.dirname(argv[2]) or ".", exist_ok=True)
        with open(argv[2], "w", encoding="ascii") as f:
            f.write(header())
    else:
        print(__doc__, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
