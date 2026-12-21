# SPDX-License-Identifier: MPL-2.0
"""The case tables of the FDS test disks: one place that says which calls the data-driven disks make, with which inputs, and what each case is called.

`calls.s` and `helpers.s` are small interpreters. A disk carries its table as the boot file CASES (loaded at `DATA`); the python here builds the table,
`records.py` reuses the names to label the result records, and `mkdisks.py` puts both on the disks. So the sources hold no per-case logic and the
names the checks print (`load.dummy-zp`, `random.regs`) live next to the inputs that make them.

Everything here is a test of a public contract. No BIOS byte is read or contained.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple, Union

import fdsdisk as d

DATA = 0x7000                     # where the CASES file is loaded (PRG-RAM)
MAX_CASES = 54                    # result records at $0410-$076F; $0780-$07FF stay free for the load-window cases
CASE_LEN = 16
PREFILL = 0xEE                    # no file content has this value
BUF_INFO = 0x7C00                 # GetDiskInfo destination
SRC_RAM = 0x7D00                  # RAM source of the write cases
SRC_VRAM = 0x2400                 # VRAM source of the write cases
KIND_NONE, KIND_RAM, KIND_VRAM = 0, 1, 2

# name -> (address, inline pointers after the JSR). The low-level routines take zero-page pointers instead: ptr1 -> $00/$01, ptr2 -> $02/$03.
CALLS: Dict[str, Tuple[int, int]] = {
    "LoadFiles": (0xE1F8, 2), "AppendFile": (0xE237, 2), "WriteFile": (0xE239, 2), "CheckFileCount": (0xE2B7, 1), "AdjustFileCount": (0xE2BB, 1),
    "SetFileCount1": (0xE301, 1), "SetFileCount": (0xE305, 1), "GetDiskInfo": (0xE32A, 1),
    "CheckDiskHeader": (0xE445, 0), "GetNumFiles": (0xE484, 0), "SetNumFiles": (0xE492, 0), "FileMatchTest": (0xE4A0, 0), "SkipFiles": (0xE4DA, 0),
}
CALL_ORDER = list(CALLS)

# Disk ID: bytes $0F-$18 of the info block. $FF in a field matches any value.
ID_FIELDS = ["licensee", "name0", "name1", "name2", "gametype", "version", "side", "disk", "disktype", "unknown"]
ID_ANY = b"\xff" * 10
ID_BOOT = b"\xff" * 6 + b"\x00\x00" + b"\xff\xff"            # what the BIOS compares at boot: every field any, side and disk number 0
ID_EXACT = bytes([0x00, 0x52, 0x4C, 0x42, 0x20, 0x00, 0x00, 0x00, 0x00, 0x00])    # the info block fdsdisk.info_block writes by default ("RLB")


def disk_id_with(field_name: str, value: int, base: bytes = ID_ANY) -> bytes:
    b = bytearray(base)
    b[ID_FIELDS.index(field_name)] = value
    return bytes(b)


def file_list(ids: Sequence[int]) -> bytes:
    return bytes(ids) + b"\xff"


def file_header(fid: int, name: str, addr: int, size: int, ftype: int, src: int, src_type: int) -> bytes:
    """The File Header structure of AppendFile and WriteFile: 14 bytes of header block, then the data block's source address and type."""
    return bytes([fid]) + name.encode("ascii").ljust(8, b" ") + addr.to_bytes(2, "little") + size.to_bytes(2, "little") + bytes([ftype]) + src.to_bytes(2, "little") + bytes([src_type])


Ptr = Union[None, int, bytes]


@dataclass
class Case:
    name: str
    call: str
    a: int = 0
    x: int = 0
    y: int = 0
    p1: Ptr = None                # bytes: placed in the pool and its address used; int: used as it is
    p2: Ptr = None
    prefill: int = PREFILL
    probe: Optional[Tuple[int, int, int]] = None      # (kind, address, length; 0 = 256)
    zp06: Optional[int] = None


class Table:
    """Collects cases, then lays out table and pool at `DATA`. Pool items are deduplicated."""

    def __init__(self) -> None:
        self.cases: List[Case] = []

    def add(self, *args, **kw) -> "Table":
        self.cases.append(Case(*args, **kw))
        return self

    def names(self) -> List[str]:
        return [c.name for c in self.cases]

    def encode(self) -> bytes:
        n = len(self.cases)
        if not 0 < n <= MAX_CASES:
            raise ValueError("%d cases: the result block holds 1 to %d" % (n, MAX_CASES))
        base = DATA + 2 + CASE_LEN * n
        pool = bytearray()
        where: Dict[bytes, int] = {}

        def ptr(v: Ptr) -> int:
            if v is None:
                return 0
            if isinstance(v, int):
                return v
            if v not in where:
                where[v] = base + len(pool)
                pool.extend(v)
            return where[v]
        out = bytearray([n, 0])
        for i, c in enumerate(self.cases):
            kind, addr, ln = c.probe or (KIND_NONE, 0, 0)
            out += bytes([i + 1, CALL_ORDER.index(c.call), c.a, c.x, c.y]) + ptr(c.p1).to_bytes(2, "little") + ptr(c.p2).to_bytes(2, "little")
            out += bytes([c.prefill, kind]) + addr.to_bytes(2, "little") + bytes([ln & 0xFF, 0 if c.zp06 is None else 1, c.zp06 or 0])
        out += pool
        if len(out) > 0x400:
            raise ValueError("CASES is %d bytes, over 1 KiB" % len(out))
        return bytes(out)


# ---- the data files LoadFiles loads in the calls-load disk (IDs from 5; boot files are 0-3) ----
def _content(fid: int, n: int) -> bytes:
    return bytes(((fid << 4) + i) & 0x7F | 1 for i in range(n))     # always below $80, never PREFILL


LOAD_FILES: List[d.File] = [
    d.File(5, "PLAIN", 0x7400, _content(5, 16)), d.File(6, "SECOND", 0x7440, _content(6, 16)), d.File(7, "THIRD", 0x7480, _content(7, 16)),
    d.File(6, "AGAIN", 0x7460, _content(0x16, 16)),                                    # a second file with ID 6
    d.File(8, "LOWWIN", 0x0790, _content(8, 16)), d.File(9, "MIRWIN", 0x1790, _content(9, 16)),
    d.File(10, "DUMMY1", 0x0A00, _content(10, 16)), d.File(11, "DUMMY2", 0x1A00, _content(11, 16)), d.File(12, "ZEROPG", 0x0090, _content(12, 16)),
    d.File(13, "OPEN", 0x5000, _content(13, 16)), d.File(14, "WRAP", 0xFFF0, _content(14, 32)), d.File(15, "EDGE", 0xFFE0, _content(15, 32)),
    # no size-0 file: the BIOS reads one byte past an empty data block (found on a first run), which a byte-accurate drive (Mesen) turns into a hang of every call
    d.File(17, "CHR", 0x0800, _content(17, 32), d.CHR), d.File(18, "NAM", 0x2400, _content(18, 32), d.NAM), d.File(19, "NAM3", 0x2080, _content(19, 32), 3),
    d.File(20, "BIG", 0x7800, _content(20, 1024)),
]
WRITE_FILES: List[d.File] = [d.File(5, "KEEP1", 0x7400, _content(5, 16)), d.File(6, "KEEP2", 0x7440, _content(6, 16)), d.File(7, "KEEP3", 0x7480, _content(7, 16))]
ERROR_FILES: List[d.File] = [d.File(5, "PLAIN", 0x7400, _content(5, 16)), d.File(6, "SECOND", 0x7440, _content(6, 16)), d.File(0x20, "FAULTY", 0x7500, _content(0x20, 64)),
                             d.File(7, "THIRD", 0x7480, _content(7, 16))]
INFO_FILES: List[d.File] = [d.File(5, "ALPHA", 0x7400, _content(5, 16)), d.File(6, "BRAVO", 0x7440, _content(6, 12)), d.File(7, "CHARLIE", 0x7480, _content(7, 20))]


BOOT_FILES = 4                    # CODE, the table, VECTORS, NMIEN (data-driven disks with one table; helpers has PARAMS too); then the stall file
STALL_FILES = 1


def total_files(data_files: Sequence[d.File]) -> int:
    """The file count of a calls disk's file-amount block: the boot files, the stall file and the data files."""
    return BOOT_FILES + STALL_FILES + len(data_files)


def load_table() -> Table:
    t = Table()
    r = lambda addr, n=16: (KIND_RAM, addr, n)         # noqa: E731
    v = lambda addr, n=16: (KIND_VRAM, addr, n)        # noqa: E731
    L = file_list
    t.add("load.empty-list", "LoadFiles", p1=ID_BOOT, p2=L([]))
    t.add("load.one", "LoadFiles", p1=ID_BOOT, p2=L([5]), probe=r(0x7400))
    t.add("load.two-listed-backwards", "LoadFiles", p1=ID_BOOT, p2=L([7, 5]), probe=r(0x7400, 0))
    t.add("load.duplicate-in-list", "LoadFiles", p1=ID_BOOT, p2=L([5, 5]), probe=r(0x7400))
    t.add("load.duplicate-id-on-disk", "LoadFiles", p1=ID_BOOT, p2=L([6]), probe=r(0x7440, 0x40))
    t.add("load.twenty-ids", "LoadFiles", p1=ID_BOOT, p2=L([5, 6, 7, 8, 9, 5, 6, 7, 8, 9, 5, 6, 7, 8, 9, 5, 6, 7, 8, 9]), probe=r(0x7400, 0))
    t.add("load.twenty-one-ids", "LoadFiles", p1=ID_BOOT, p2=L([5, 6, 7, 8, 9, 5, 6, 7, 8, 9, 5, 6, 7, 8, 9, 5, 6, 7, 8, 9, 10]), probe=r(0x7400, 0))
    t.add("load.ff-first", "LoadFiles", p1=ID_BOOT, p2=bytes([0xFF, 5]), probe=r(0x7400))
    t.add("load.missing-id", "LoadFiles", p1=ID_BOOT, p2=L([0x7E]), probe=r(0x7400))
    t.add("load.ram-window-low", "LoadFiles", p1=ID_BOOT, p2=L([8]), probe=r(0x0790))
    t.add("load.ram-window-mirror", "LoadFiles", p1=ID_BOOT, p2=L([9]), probe=r(0x0790))
    t.add("load.dummy-below-window", "LoadFiles", p1=ID_BOOT, p2=L([10]), probe=r(0x0200, 0))
    t.add("load.dummy-high-mirror", "LoadFiles", p1=ID_BOOT, p2=L([11]), probe=r(0x0200, 0))
    t.add("load.dummy-zero-page", "LoadFiles", p1=ID_BOOT, p2=L([12]), probe=r(0x0090))
    t.add("load.open-area", "LoadFiles", p1=ID_BOOT, p2=L([13]))
    t.add("load.wraps-past-ffff", "LoadFiles", p1=ID_BOOT, p2=L([14]))
    t.add("load.ends-at-ffff", "LoadFiles", p1=ID_BOOT, p2=L([15]))
    t.add("load.chr", "LoadFiles", p1=ID_BOOT, p2=L([17]), probe=v(0x0800, 32))
    t.add("load.nametable", "LoadFiles", p1=ID_BOOT, p2=L([18]), probe=v(0x2400, 32))
    t.add("load.type-three", "LoadFiles", p1=ID_BOOT, p2=L([19]), probe=v(0x2080, 32))
    t.add("load.one-kilobyte", "LoadFiles", p1=ID_BOOT, p2=L([20]), probe=r(0x7800, 0))
    t.add("load.every-type", "LoadFiles", p1=ID_BOOT, p2=L([17, 18, 19, 5]), probe=r(0x7400))
    t.add("load.wrong-side", "LoadFiles", p1=disk_id_with("side", 1, ID_BOOT), p2=L([5]), probe=r(0x7400))
    t.add("load.wrong-disk", "LoadFiles", p1=disk_id_with("disk", 1, ID_BOOT), p2=L([5]), probe=r(0x7400))
    return t


def info_table(nfiles: int) -> Table:
    t = Table()
    r = lambda addr, n=16: (KIND_RAM, addr, n)         # noqa: E731
    t.add("info.get-disk-info", "GetDiskInfo", p1=BUF_INFO, probe=r(BUF_INFO, 0))
    t.add("info.header-all-any", "CheckDiskHeader", p1=ID_ANY)
    t.add("info.header-exact", "CheckDiskHeader", p1=ID_EXACT)
    for f in ID_FIELDS:
        t.add("info.header-bad-%s" % f, "CheckDiskHeader", p1=disk_id_with(f, ID_EXACT[ID_FIELDS.index(f)] ^ 0x5A))
    t.add("info.header-boot-form", "CheckDiskHeader", p1=ID_BOOT)
    t.add("info.count-equal", "CheckFileCount", a=nfiles, p1=ID_BOOT)
    t.add("info.count-larger", "CheckFileCount", a=nfiles + 1, p1=ID_BOOT)
    t.add("info.adjust-zero", "AdjustFileCount", a=0, p1=ID_BOOT)
    t.add("info.adjust-too-many", "AdjustFileCount", a=nfiles + 1, p1=ID_BOOT)
    t.add("info.set-same", "SetFileCount", a=nfiles, p1=ID_BOOT)
    t.add("info.set1-same", "SetFileCount1", a=nfiles - 1, p1=ID_BOOT)
    t.add("info.count-wrong-side", "CheckFileCount", a=nfiles, p1=disk_id_with("side", 1, ID_BOOT))
    t.add("info.count-unchanged", "GetDiskInfo", p1=BUF_INFO, probe=r(BUF_INFO, 0))
    # GetNumFiles, SetNumFiles, FileMatchTest and SkipFiles are not called on their own: each continues from where the drive's head stopped after the call before it
    # (CheckDiskHeader, then GetNumFiles ...), and FileMatchTest needs an internal wait for the file header block first. Called alone they wait for a byte the drive
    # never sends (found on a first run); LoadFiles, AppendFile, WriteFile and the count routines drive them, so their cases cover them.
    return t


def write_table(nfiles: int) -> Table:
    """AppendFile and WriteFile with RAM and VRAM sources, each read back by LoadFiles and GetDiskInfo. The side image is checked after the run."""
    t = Table()
    r = lambda addr, n=16: (KIND_RAM, addr, n)         # noqa: E731
    v = lambda addr, n=16: (KIND_VRAM, addr, n)        # noqa: E731
    ram_hdr = file_header(0x40, "APPENDED", 0x7600, 16, d.PRG, SRC_RAM, 0)
    ram_hdr2 = file_header(0x41, "WRITTEN", 0x7620, 16, d.PRG, SRC_RAM, 0)
    vram_hdr = file_header(0x42, "FROMPPU", 0x7640, 16, d.PRG, SRC_VRAM, 1)
    t.add("write.bad-disk-id", "AppendFile", p1=disk_id_with("side", 1, ID_BOOT), p2=ram_hdr, prefill=0x3C, probe=r(SRC_RAM))
    t.add("write.append-ram", "AppendFile", p1=ID_BOOT, p2=ram_hdr, prefill=0x3C, probe=r(SRC_RAM))
    t.add("write.read-back", "LoadFiles", p1=ID_BOOT, p2=file_list([0x40]), probe=r(0x7600))
    t.add("write.count-after-append", "GetDiskInfo", p1=BUF_INFO, probe=r(BUF_INFO, 0))
    t.add("write.write-after-last", "WriteFile", a=nfiles + 1, p1=ID_BOOT, p2=ram_hdr2, prefill=0x3C, probe=r(SRC_RAM))
    t.add("write.read-back-second", "LoadFiles", p1=ID_BOOT, p2=file_list([0x41]), probe=r(0x7620))
    t.add("write.count-after-write", "GetDiskInfo", p1=BUF_INFO, probe=r(BUF_INFO, 0))
    t.add("write.append-vram", "AppendFile", p1=ID_BOOT, p2=vram_hdr, prefill=0x4D, probe=v(SRC_VRAM))
    t.add("write.read-back-vram", "LoadFiles", p1=ID_BOOT, p2=file_list([0x42]), probe=r(0x7640))
    t.add("write.overwrite-hides-later", "WriteFile", a=1, p1=ID_BOOT, p2=file_header(0x43, "HIDES", 0x7660, 16, d.PRG, SRC_RAM, 0), prefill=0x2B, probe=r(SRC_RAM))
    t.add("write.count-after-overwrite", "GetDiskInfo", p1=BUF_INFO, probe=r(BUF_INFO, 0))
    t.add("write.hidden-file-not-loaded", "LoadFiles", p1=ID_BOOT, p2=file_list([6, 7]), probe=r(0x7440, 0x60))
    return t


def errors_table() -> Table:
    """The error paths a disk fault shows: run on every errors-* disk, so the same table meets each fault. `calls.s` records A and Y per case."""
    t = Table()
    r = lambda addr, n=16: (KIND_RAM, addr, n)         # noqa: E731
    L = file_list
    for f in ("licensee", "name0", "gametype", "version", "side", "disk", "disktype", "unknown"):
        t.add("error.id-%s" % f, "LoadFiles", p1=disk_id_with(f, ID_EXACT[ID_FIELDS.index(f)] ^ 0x5A, ID_BOOT), p2=L([5]), probe=r(0x7400))
    t.add("error.load-the-first", "LoadFiles", p1=ID_BOOT, p2=L([5]), probe=r(0x7400))
    t.add("error.load-the-fault", "LoadFiles", p1=ID_BOOT, p2=L([0x20]), probe=r(0x7500))
    t.add("error.load-everything-listed", "LoadFiles", p1=ID_BOOT, p2=L([5, 6, 0x20, 7]), probe=r(0x7400, 0))
    t.add("error.info-after", "GetDiskInfo", p1=BUF_INFO, probe=r(BUF_INFO, 0))
    t.add("error.count-check", "CheckFileCount", a=1, p1=ID_BOOT)
    return t


# ---- helpers: ops of the fuzz interpreter in helpers.s ----
OP_END_TABLE, OP_REGA, OP_REGX, OP_REGY, OP_RND, OP_STORE, OP_FILL, OP_PTR, OP_VFILL, OP_SUMRAM, OP_SUMVRAM, OP_VSYNC, OP_SUMBYTES, OP_REGMASK, OP_ZPCLEAR, OP_CALL, OP_END_ENTRY = 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 0x80, 0xFF
OP_LEN = 5

BUF = 0x7A00                       # scratch buffer the helper recipes build their structures in


def _op(kind: int, a: int = 0, b: int = 0, c: int = 0, e: int = 0) -> bytes:
    return bytes([kind, a & 0xFF, b & 0xFF, c & 0xFF, e & 0xFF])


def rega(mask=0xFF, orv=0): return _op(OP_REGA, mask, orv)                                  # noqa: E704
def regx(mask=0xFF, orv=0): return _op(OP_REGX, mask, orv)                                  # noqa: E704
def regy(mask=0xFF, orv=0): return _op(OP_REGY, mask, orv)                                  # noqa: E704
def rnd(addr, mask=0xFF, orv=0): return _op(OP_RND, addr, addr >> 8, mask, orv)             # noqa: E704
def store(addr, value): return _op(OP_STORE, addr, addr >> 8, value)                        # noqa: E704
def fill(page, pages, mask=0xFF, orv=0): return _op(OP_FILL, page, pages, mask, orv)        # noqa: E704
def ptr(addr): return _op(OP_PTR, addr, addr >> 8)                                          # noqa: E704
def vfill(hi, pages, mask=0xFF, orv=0): return _op(OP_VFILL, hi, pages, mask, orv)          # noqa: E704
def sumram(addr, pages): return _op(OP_SUMRAM, addr, addr >> 8, pages)                      # noqa: E704
def sumvram(hi, pages): return _op(OP_SUMVRAM, hi, pages)                                   # noqa: E704
def regmask(a=0xFF, x=0xFF, y=0xFF, p=0xFF): return _op(OP_REGMASK, a, x, y, p)                # noqa: E704
def zpclear(lo, hi=0): return _op(OP_ZPCLEAR, lo, hi)                                           # noqa: E704
def sumbytes(addr, n): return _op(OP_SUMBYTES, addr, addr >> 8, n)                         # noqa: E704
def vsync(): return _op(OP_VSYNC)                                                           # noqa: E704
CALL = _op(OP_CALL)


@dataclass
class Helper:
    name: str
    addr: int
    inline: int = 0                 # 1: a pointer follows the JSR (the PTR op sets it); 2: the pointer follows a wrapper's JSR (FetchDirectPtr)
    pre: List[bytes] = field(default_factory=list)
    post: List[bytes] = field(default_factory=list)


def _struct(*, hi_mask=0x0F, hi_or=0x20, length=8, flags=0, extra=()):
    """A VRAM transfer structure at BUF: address (random inside a nametable), length byte, `length` random data bytes, terminator."""
    ops = [rnd(BUF, hi_mask, hi_or), rnd(BUF + 1), store(BUF + 2, flags | length)]
    n = 1 if flags & 0x40 else length
    ops += [rnd(BUF + 3 + i) for i in range(n)]
    ops += [store(BUF + 3 + n, 0xFF)]
    ops += list(extra)
    return ops + [ptr(BUF)]


def _nam():
    """Fill the first nametable with seeded bytes (and prime the PPU's read buffer): what the BIOS's own boot screen left there is not state a game can rely on."""
    return [vsync(), vfill(0x20, 4)]


def _upload(*, offset: int, y: int, rows: int, cols: int, flags: int = 0, base: int = 0x0010, step: int = 1) -> List[bytes]:
    """A fixed 12-byte UploadObject structure at BUF (its address in `$00-$01`): draw flag 0, Y, byte 2 (unused) 0, X $40, byte 4 0, tile step, tile base (big-endian word
    in bytes 6 and 7), the flags and palette, rows in the high nibble of byte 10, columns in the low, the OAM start offset in byte 11."""
    return [store(0x00, BUF & 0xFF), store(0x01, BUF >> 8), store(BUF, 0), store(BUF + 1, y), store(BUF + 2, 0), store(BUF + 3, 0x40), store(BUF + 4, 0), store(BUF + 5, step),
            store(BUF + 6, base >> 8), store(BUF + 7, base & 0xFF), store(BUF + 8, flags), store(BUF + 9, 0x01), store(BUF + 10, rows << 4 | cols), store(BUF + 11, offset)]


def helper_list() -> List[Helper]:
    page2 = [fill(2, 2, 0xFF, 0)]
    vbuf = [store(0x0300, 0x7D), store(0x0301, 0)]
    out = [
        Helper("Delayms", 0xE153, pre=[regy(0x03, 1)]),
        Helper("DisPFObj", 0xE161, pre=[rnd(0xFE)]), Helper("EnPFObj", 0xE16B, pre=[rnd(0xFE)]),
        Helper("DisObj", 0xE171, pre=[rnd(0xFE)]), Helper("EnObj", 0xE178, pre=[rnd(0xFE)]),
        Helper("DisPF", 0xE17E, pre=[rnd(0xFE)]), Helper("EnPF", 0xE185, pre=[rnd(0xFE)]),
        Helper("VRAMStructWrite", 0xE7BB, 1, pre=_nam() + _struct() + [rnd(0xFF, 0x04, 0x10), vsync()], post=[sumvram(0x20, 4)]),
        Helper("VRAMStructWrite.fill", 0xE7BB, 1, pre=_nam() + _struct(flags=0x40) + [rnd(0xFF, 0x04, 0x10), vsync()], post=[sumvram(0x20, 4)]),
        Helper("VRAMStructWrite.inc32", 0xE7BB, 1, pre=_nam() + _struct(flags=0x80) + [rnd(0xFF, 0x04, 0x10), vsync()], post=[sumvram(0x20, 4)]),
        Helper("FetchDirectPtr", 0xE844, 2, pre=[ptr(BUF)]),
        Helper("WriteVRAMBuffer", 0xE86A, pre=_nam() + vbuf + [store(0x0301, 0), store(0x0302, 0x21), rnd(0x0303), store(0x0304, 4), rnd(0x0305), rnd(0x0306), rnd(0x0307),
                                                    rnd(0x0308), store(0x0309, 0xFF), rnd(0xFF, 0x04, 0x10), vsync()], post=[sumvram(0x20, 4)]),
        Helper("ReadVRAMBuffer", 0xE8B3, pre=_nam() + vbuf + [rnd(0x0300 + 3 * k + j, 0x03 if j == 0 else 0xFF, 0x20 if j == 0 else 0) for k in range(4) for j in range(2)] +
                                                    [regx(0, 0), regy(0x03, 1), rnd(0xFF, 0x04, 0x10), vsync()]),
        Helper("PrepareVRAMString", 0xE8D2, 1, pre=vbuf + [rega(0x0F, 0x20), regx(), regy(0x07, 1), fill(0x7A, 1, 0x7F, 0x20), ptr(BUF)]),
        Helper("PrepareVRAMStrings", 0xE8E1, 1, pre=vbuf + [rega(0x0F, 0x20), regx(), store(BUF, 0x22), rnd(BUF + 1), rnd(BUF + 2), rnd(BUF + 3), rnd(BUF + 4), rnd(BUF + 5),
                                                         rnd(BUF + 6), rnd(BUF + 7), ptr(BUF)]),
        Helper("GetVRAMBufferByte", 0xE94F, pre=vbuf + [regx(0, 0), regy(0, 1), rnd(0x00, 0xFF), rnd(0x01, 0xFF), store(0x0302, 0), store(0x0303, 0), rnd(0x0304)]),
        Helper("Pixel2NamConv", 0xE97D, pre=[rnd(0x02, 0xFF), rnd(0x03, 0xFF)]),
        Helper("Nam2PixelConv", 0xE997, pre=[rnd(0x00, 0x03, 0x20), rnd(0x01, 0xFF)]),
        Helper("Random", 0xE9B1, pre=[regx(0, 0x10), regy(0x03, 1), rnd(0x10), rnd(0x11), rnd(0x12), rnd(0x13)], post=[sumbytes(0x10, 4)]),
        Helper("SpriteDMA", 0xE9C8, pre=page2),
        # CounterLogic counts down from A or Y to X + 1: both stay above X
        Helper("CounterLogic", 0xE9D3, pre=[regx(0, 0x10), rega(0x01, 0x12), regy(0x01, 0x12), rnd(0x10), rnd(0x11), rnd(0x12), rnd(0x13)]),
        Helper("VRAMFill.nametable", 0xEA84, pre=_nam() + [rega(0x03, 0x20), regx(), regy(0x0F, 0), rnd(0xFF, 0x04, 0x10), vsync()], post=[sumvram(0x20, 4)]),
        Helper("VRAMFill.pattern", 0xEA84, pre=[vsync(), vfill(0x00, 4), rega(0x03, 0x00), regx(), regy(0x03, 1), rnd(0xFF, 0x04, 0x10), vsync()], post=[sumvram(0x00, 4)]),
        Helper("MemFill", 0xEAD2, pre=[rega(), regx(0, 0x7B), regy(0, 0x7D)], post=[sumram(0x7B00, 3)]),
        Helper("SetScroll", 0xEAEA, pre=[rnd(0xFC), rnd(0xFD), rnd(0xFF, 0x7F, 0)]),
        # LoadTileset: the public documentation lists A, X, Y and $00-$04 as the routine's own scratch (and FetchDirectPtr's $05-$06): the registers and those bytes are
        # not compared, the VRAM it writes and $FF are.
        Helper("LoadTileset", 0xEBAF, 1, pre=[vsync(), vfill(0x00, 1), rega(0xFF, 0), regy(0x01, 0), regx(0x07, 1), fill(0x7A, 1, 0xFF, 0), ptr(BUF), vsync()],
               post=[zpclear(0x7F), regmask(0, 0, 0, 0), sumvram(0x00, 1)]),
        # UploadObject: render flag 0 draws, $80 hides (Y $F4), anything else draws nothing; A, X, Y and $02-$0C are scratch; the OAM buffer is what a game sees.
        Helper("UploadObject", 0xEC22, pre=page2 + [store(0x00, BUF & 0xFF), store(0x01, BUF >> 8), rnd(BUF, 0x80, 0), rnd(BUF + 1), store(BUF + 2, 0), rnd(BUF + 3),
                                                  store(BUF + 4, 0), store(BUF + 5, 0), store(BUF + 6, 0), rnd(BUF + 7), rnd(BUF + 8, 0x11, 0), rnd(BUF + 9, 0x03, 0),
                                                  rnd(BUF + 10, 0x77, 0x11), rnd(BUF + 11, 0x3C, 0)],
               post=[zpclear(0xFC, 0x1F), regmask(0, 0, 0, 0), sumram(0x0200, 1)]),
        # the remaining edges. They come last so the earlier tags do not move.
        # MemFill with the first page equal to the last: one page, and the carry.
        Helper("MemFill.equal", 0xEAD2, pre=[rega(), regx(0, 0x7B), regy(0, 0x7B)], post=[sumram(0x7B00, 3)]),
        # VRAMFill with a high byte whose attribute address (high + 3) wraps: the carry of that add, the address the attribute run lands on.
        Helper("VRAMFill.high-FD", 0xEA84, pre=[vsync(), vfill(0x00, 4), rega(0, 0xFD), regx(), regy(0x0F, 0), rnd(0xFF, 0x04, 0x10), vsync()], post=[sumvram(0x00, 4)]),
        Helper("VRAMFill.high-FE", 0xEA84, pre=[vsync(), vfill(0x00, 4), rega(0, 0xFE), regx(), regy(0x0F, 0), rnd(0xFF, 0x04, 0x10), vsync()], post=[sumvram(0x00, 4)]),
        Helper("VRAMFill.high-FC", 0xEA84, pre=[vsync(), vfill(0x00, 4), rega(0, 0xFC), regx(), regy(0x0F, 0), rnd(0xFF, 0x04, 0x10), vsync()], post=[sumvram(0x00, 4)]),
        # UploadObject past the end of page 2 (pass 1 runs on into page 3) and a column whose Y lands exactly on $F4, and one that steps over it.
        Helper("UploadObject.page3", 0xEC22, pre=page2 + _upload(offset=0xF0, y=0x40, rows=4, cols=4), post=[zpclear(0xFC, 0x1F), regmask(0, 0, 0, 0), sumram(0x0200, 2)]),
        Helper("UploadObject.hit-F4", 0xEC22, pre=page2 + _upload(offset=0x10, y=0xE4, rows=5, cols=2), post=[zpclear(0xFC, 0x1F), regmask(0, 0, 0, 0), sumram(0x0200, 1)]),
        Helper("UploadObject.skip-F4", 0xEC22, pre=page2 + _upload(offset=0x10, y=0xF0, rows=5, cols=2), post=[zpclear(0xFC, 0x1F), regmask(0, 0, 0, 0), sumram(0x0200, 1)]),
        Helper("UploadObject.wrap-pass2", 0xEC22, pre=page2 + _upload(offset=0xF8, y=0x40, rows=3, cols=3, flags=0), post=[zpclear(0xFC, 0x1F), regmask(0, 0, 0, 0), sumram(0x0200, 2)]),
    ]
    return out


def encode_helper(h: Helper) -> bytes:
    """tag filled in by the caller; entry = tag, address (2), inline, ops..., END_ENTRY."""
    body = b"".join(h.pre) + CALL + b"".join(h.post) + _op(OP_END_ENTRY)
    return bytes([0, h.addr & 0xFF, h.addr >> 8, h.inline]) + body


def helpers_table() -> Tuple[bytes, List[str]]:
    """(the HELPERS file, the names in tag order). Tag of entry i is i + 1."""
    out = bytearray()
    names = []
    for i, h in enumerate(helper_list()):
        e = bytearray(encode_helper(h))
        e[0] = i + 1
        out += e
        names.append(h.name)
    out += bytes([OP_END_TABLE])
    if len(out) > 0x7F0:
        raise ValueError("HELPERS is %d bytes, over $7F0" % len(out))
    return bytes(out), names


PARAMS_LEN = 12                    # seed (2), cases (1), pad (1), call mask (8)
DEFAULT_SEED, DEFAULT_CASES = 0xACE1, 16


def params(seed: int = DEFAULT_SEED, cases: int = DEFAULT_CASES, mask: Optional[Sequence[int]] = None) -> bytes:
    """The PARAMS file of a fuzz disk. `mask` is a list of helper indices to run (default: all of them); it is patched per run."""
    m = bytearray(8)
    for i in (range(64) if mask is None else mask):
        m[i // 8] |= 1 << (i % 8)
    if not 1 <= cases <= 255:
        raise ValueError("cases must be 1 to 255")
    return (seed & 0xFFFF).to_bytes(2, "little") + bytes([cases, 0]) + bytes(m)


# ---- pads ----
PAD_VARIANTS = ["ReadPads", "OrPads", "ReadDownPads", "ReadOrDownPads", "ReadDownVerifyPads", "ReadOrDownVerifyPads", "ReadDownExpPads", "ReadKeyboard"]
PAD_ADDRS = [0xE9EB, 0xEA0D, 0xEA1A, 0xEA1F, 0xEA36, 0xEA4C, 0xEA68, 0xEB13]
PAD_WINDOW = 16                    # frames per variant; the script below repeats in every window
# (port 1 buttons, port 2 buttons) per frame of a window; bit 0 A, 1 B, 2 select, 3 start, 4 up, 5 down, 6 left, 7 right
PAD_SCRIPT: List[Tuple[int, int]] = [(0x00, 0x00), (0x01, 0x00), (0x01, 0x80), (0x03, 0x80), (0x03, 0x40), (0x81, 0x40), (0x81, 0x00), (0x80, 0x01),
                                     (0x00, 0x01), (0x00, 0x00), (0xFF, 0xFF), (0xFF, 0xFF), (0x55, 0xAA), (0xAA, 0x55), (0x10, 0x20), (0x00, 0x00)]
