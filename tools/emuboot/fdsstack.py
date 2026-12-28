# SPDX-License-Identifier: MPL-2.0
"""The Famicom Disk System stack-page check. A program may keep a disk call's parameter blocks anywhere in the stack page from $0104 up, so every disk
call is made with each of its blocks at each place there (testcarts/fds/stack.s makes the calls on this module's orders), and three things are judged:

- the result is right (the code, the files loaded, the information returned);
- the bytes the caller owns are unchanged (all of RAM but the BIOS's $00-$0E, its shadows, the stack below the caller's and what the call returns);
- no block of the disk changes except the ones the call was asked to write.

A call that does not return has the disk side changed under it, as a player would, and both sides are compared afterwards."""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from . import fdssave, provision
from .libretro import MEMORY_SYSTEM_RAM, EmuError
from .trace import Check, Trace

CARTS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "testcarts", "fds")
if CARTS not in sys.path:
    sys.path.append(CARTS)
import cases as tables  # noqa: E402
import fdsdisk as d  # noqa: E402
import mkdisks  # noqa: E402

CART = "stack.fds"
CORES = fdssave.CORES
OPTIONS = fdssave.OPTIONS
MEMORY_SAVE_RAM = fdssave.MEMORY_SAVE_RAM
FRAMES = 60000                  # the runner's budget for one core (the item list shows it)
BOOT_LIMIT, CALL_LIMIT, AFTER_SWAP = 2000, 1200, 900    # frames
MAX_BOOTS = 4                   # after this many calls that never came back the rest are not tried

# the mailbox of stack.s
READY, GO, DONE, CALL, W_A, W_S, P1, P2 = (0x400 + i for i in (0, 1, 2, 3, 4, 5, 6, 8))
R_A, R_Y = 0x410, 0x412
RESULTS = range(0x410, 0x420)
CALL_INDEX = ["LoadFiles", "AppendFile", "WriteFile", "CheckFileCount", "AdjustFileCount", "SetFileCount1", "SetFileCount", "GetDiskInfo",
              "CheckDiskHeader", "OwnLoop"]
PARAMS = {"LoadFiles": ("id", "list"), "AppendFile": ("id", "header", "source"), "WriteFile": ("id", "header", "source"), "CheckFileCount": ("id",),
          "AdjustFileCount": ("id",), "SetFileCount1": ("id",), "SetFileCount": ("id",), "GetDiskInfo": ("buffer",), "CheckDiskHeader": ("id",),
          "OwnLoop": ("id", "list")}        # a program's own loop: the pointers' entry, CheckDiskHeader, GetNumFiles and per file the rest
RESERVE = 0x20                  # stack bytes below the caller's S a call may use (the built image uses at most 21)
AT_ID, AT_LIST, AT_HEADER, AT_SOURCE, AT_INFO = 0x440, 0x450, 0x460, 0x480, 0x600      # a block that is not the one being placed

ALPHA, BETA = mkdisks.STACK_FILES
COUNT = mkdisks.STACK_COUNT     # files on side A
NEW_ADDR, NEW_DATA = 0x0700, mkdisks.STACK_NEW
ID = tables.ID_EXACT
BAD_ID = tables.disk_id_with("licensee", 0x55, ID)
LIST = tables.file_list([ALPHA.id, BETA.id])


def _header(source: int) -> bytes:
    return tables.file_header(0x42, "SAVED", NEW_ADDR, len(NEW_DATA), d.PRG, source, 0)


# ---- the disk ----
def fds_side(n: int) -> bytes:
    with open(os.path.join(CARTS, "prebuilt", CART), "rb") as f:
        return d.sides_of(f.read())[n]


def _block_length(data: bytes, at: int, last: bytes) -> int:
    kind = data[at]
    if kind == 1:
        return d.INFO_LEN
    if kind == 2:
        return 2
    if kind == 3:
        return 16
    if kind == 4 and len(last) == 16 and last[0] == 3:
        return 1 + int.from_bytes(last[13:15], "little")
    return 0


def blocks_of_fds(side: bytes) -> List[bytes]:
    """The blocks of a side laid out as in a `.fds` file, one after the other; anything left over that is not zero is a last entry of its own."""
    out, at = [], 0
    while at < len(side):
        n = _block_length(side, at, out[-1] if out else b"")
        if not n:
            break
        out.append(bytes(side[at:at + n]))
        at += n
    rest = bytes(side[at:]).rstrip(b"\0")
    return out + [rest] if rest else out


def blocks_of_track(track: bytes) -> List[bytes]:
    """The blocks of a track with its gaps: zeros, the start mark $80, the block, two CRC bytes."""
    out, at = [], 0
    while True:
        while at < len(track) and not track[at]:
            at += 1
        if at + 1 >= len(track) or track[at] != 0x80:
            break
        n = _block_length(track, at + 1, out[-1] if out else b"")
        if not n:
            break
        out.append(bytes(track[at + 1:at + 1 + n]))
        at += 1 + n + 2
    rest = bytes(track[at:]).rstrip(b"\0")
    return out + [rest] if rest else out


def pristine(n: int) -> List[bytes]:
    return blocks_of_fds(fds_side(n))


def apply_ips(data: bytes, patch: bytes) -> bytes:
    if patch[:5] != b"PATCH":
        raise ValueError("not an IPS patch")
    out, at = bytearray(data), 5
    while patch[at:at + 3] != b"EOF":
        if at + 5 > len(patch):
            raise ValueError("a short IPS patch")
        offset, size = int.from_bytes(patch[at:at + 3], "big"), int.from_bytes(patch[at + 3:at + 5], "big")
        at += 5
        if size:
            chunk, at = patch[at:at + size], at + size
        else:
            chunk, at = patch[at + 2:at + 3] * int.from_bytes(patch[at:at + 2], "big"), at + 3
        out[offset:offset + len(chunk)] = chunk
    return bytes(out)


def written(side: List[bytes], position: int) -> List[bytes]:
    """The side after the new file is written at `position`: the count follows it, and what stood from there on is gone."""
    block = d.file_blocks(d.File(0x42, "SAVED", NEW_ADDR, NEW_DATA), position)
    return [side[0], bytes([2, position + 1])] + side[2:2 + 2 * position] + [block[:16], block[16:]]


# ---- the cases ----
@dataclass(frozen=True)
class Case:
    group: str                          # "<call> <block>": one check of the summary
    call: str
    at: int                             # where the block being placed starts
    blocks: Dict[int, bytes]            # everything the runner puts in RAM for this call
    p1: int = AT_ID
    p2: int = 0
    a: int = 0
    sp: int = 0xFF                      # the caller's S before its JSR
    want_a: Optional[int] = 0
    want_y: Optional[int] = None
    outputs: Dict[int, bytes] = field(default_factory=dict)
    count: Optional[int] = None         # the file count the call writes
    writes_file: bool = False

    def __str__(self) -> str:
        return "%s at $%04X%s" % (self.group, self.at, "" if self.sp == 0xFF else " (S=$%02X)" % self.sp)


def places(length: int, sp: int = 0xFF) -> List[int]:
    """Where a block of `length` bytes goes. With the stack at the top of the page: every start from $0104 to $010D, then end to end up to the stack.
    With a low stack the block sits above it."""
    if sp != 0xFF:
        return [0x101 + sp, 0x180, 0x200 - length]
    last = 0x200 - RESERVE - length
    return sorted(set(range(0x104, 0x10E)) | set(range(0x10E, last + 1, length)) | {last})


def info_block_bytes() -> bytes:
    """What GetDiskInfo returns for side A: the Disk ID, the count, each file's ID and name, then the size (high byte first)."""
    files = d.parse_side(fds_side(0))
    head = fds_side(0)[0x0F:0x19]
    out = bytearray(head) + bytes([len(files)])
    total = 0
    for f in files:
        out += bytes([f["id"]]) + f["name"].encode("ascii").ljust(8, b" ")
        total += f["size"] + 261
    return bytes(out) + (total & 0xFFFF).to_bytes(2, "big")


COUNT_A = {"CheckFileCount": COUNT, "AdjustFileCount": 0, "SetFileCount1": COUNT - 1, "SetFileCount": COUNT}
COUNT_CHANGED_A = {"CheckFileCount": COUNT - 2, "AdjustFileCount": 2, "SetFileCount1": COUNT - 3, "SetFileCount": COUNT - 2}      # each leaves COUNT - 2


def _make(call: str, param: str, at: int, sp: int = 0xFF, disk_id: bytes = ID, a: Optional[int] = None) -> Case:
    blocks = {AT_ID: ID, AT_LIST: LIST, AT_HEADER: _header(AT_SOURCE), AT_SOURCE: NEW_DATA}
    p1, p2, want_y, outputs, count, writes, want_a = AT_ID, 0, None, {}, None, False, 0
    moved = {"id": AT_ID, "list": AT_LIST, "header": AT_HEADER, "source": AT_SOURCE, "buffer": AT_INFO}[param]
    where = {moved: at}
    if param != "buffer":
        data = {"id": disk_id, "list": LIST, "header": blocks[AT_HEADER], "source": NEW_DATA}[param]
        del blocks[moved]
        if param == "source":
            blocks[AT_HEADER] = _header(at)
        blocks[at] = data
    p1 = where.get(AT_ID, AT_ID)
    if call in ("LoadFiles", "OwnLoop"):
        p2, want_y = where.get(AT_LIST, AT_LIST), 2 if call == "LoadFiles" else None
        outputs = {ALPHA.addr: ALPHA.data, BETA.addr: BETA.data}
        a = 0
    elif call in ("AppendFile", "WriteFile"):
        p2, writes, a = where.get(AT_HEADER, AT_HEADER), True, COUNT
    elif call == "GetDiskInfo":
        p1, outputs, a = at, {at: info_block_bytes()}, 0
    elif call == "CheckDiskHeader":
        want_a, a = 0x20, 0                     # A = $20 is what the routine leaves on success
    else:
        a = COUNT_A[call] if a is None else a
        count = a + 1 if call == "SetFileCount1" else COUNT - a if call == "AdjustFileCount" else a
    if disk_id != ID:
        want_a, want_y, outputs, count, writes = 0x04, None, {}, None, False
    group = "%s %s" % (call, param)
    return Case(group, call, at, blocks, p1, p2, a, sp, want_a, want_y, outputs, count, writes)


def cases() -> List[Case]:
    out: List[Case] = []
    for call, params in PARAMS.items():
        for param in params:
            n = {"id": len(ID), "list": len(LIST), "header": len(_header(0)), "source": len(NEW_DATA), "buffer": len(info_block_bytes())}[param]
            out += [_make(call, param, at) for at in places(n)]
            out += [_make(call, param, at, sp=0x40) for at in places(n, 0x40)]
        if "id" in params:
            out.append(_make(call, "id", 0x104, disk_id=BAD_ID))        # the ID in the stack page is really compared
        if call in COUNT_CHANGED_A:                                     # a count that really changes, then the old one back
            out.append(_make(call, "id", 0x105, a=COUNT_CHANGED_A[call]))
            out.append(_make("SetFileCount", "id", 0x106))
    return out


def plan(all_cases: List[Case], restores: bool) -> List[Case]:
    """A core whose disk the runner can put back runs the cases as they are. Otherwise a written file is hidden again, so the next write lands in the
    same place and the disk after the whole boot is still known."""
    if restores:
        return all_cases
    out: List[Case] = []
    for c in all_cases:
        out.append(c)
        if c.writes_file:
            out.append(_make("SetFileCount", "id", 0x106))
    return out


def effect(side: List[bytes], c: Case) -> List[bytes]:
    """Side A after the call, if it did only what it was asked."""
    if c.writes_file:
        return written(side, COUNT)
    if c.count is not None:
        return [side[0], bytes([2, c.count])] + side[2:]
    return side


# ---- judging ----
def pattern(at: int) -> int:
    return (at * 7 + 3 + (at >> 8)) & 0xFF


def ram_before(c: Case) -> bytes:
    """RAM as the runner leaves it for the call: a pattern everywhere the BIOS has no business, then the blocks and the mailbox."""
    ram = bytearray(pattern(i) for i in range(0x800))
    ram[0x100:0x104] = bytes([0x80, 0xC0, 0x35, 0xAC])
    for at, data in c.blocks.items():
        ram[at:at + len(data)] = data
    ram[0x400:0x440] = bytes(0x40)
    ram[READY], ram[CALL], ram[W_A], ram[W_S] = 0x5A, CALL_INDEX.index(c.call), c.a, c.sp
    for at, v in ((P1, c.p1), (P2, c.p2)):
        ram[at:at + 2] = v.to_bytes(2, "little")
    return bytes(ram)


POKED = ((0x0F, 0xF5), (0x100, 0x800))          # the rest of page zero is the BIOS's own and its shadows: left as the core has them


def judge_ram(c: Case, before: bytes, after: bytes) -> str:
    wrong = []
    for name, at, want in (("A", R_A, c.want_a), ("Y", R_Y, c.want_y)):
        if want is not None and after[at] != want:
            wrong.append("%s=$%02X not $%02X" % (name, after[at], want))
    for at, data in c.outputs.items():
        for i, b in enumerate(data):
            if after[at + i] != b:
                wrong.append("returned data wrong from $%04X" % (at + i))
                break
    allowed = set(RESULTS) | {GO, DONE} | set(range(0x100 + c.sp - RESERVE + 1, 0x100 + c.sp + 1))
    for at, data in c.outputs.items():
        allowed |= set(range(at, at + len(data)))
    changed = [at for lo, hi in POKED for at in range(lo, hi) if before[at] != after[at] and at not in allowed]
    if changed:
        wrong.append("changed %d of the caller's bytes: %s" % (len(changed), " ".join("$%04X" % a for a in changed[:4])))
    return ", ".join(wrong)


def judge_disk(sides: List[List[bytes]], want: List[List[bytes]]) -> str:
    wrong = []
    for name, got, expected in zip("AB", sides, want):
        if got != expected:
            at = next((i for i, (a, b) in enumerate(zip(got, expected)) if a != b), min(len(got), len(expected)))
            wrong.append("side %s of the disk changed at block %d (%d blocks, %d expected)" % (name, at, len(got), len(expected)))
    return ", ".join(wrong)


# ---- running ----
def _boot(host) -> bool:
    for _ in range(BOOT_LIMIT // 10):
        host.run(10)
        ram = host.ram()
        if len(ram) > READY and ram[READY] == 0x5A:
            return True
    return False


def _call(host, c: Case, seq: int) -> "tuple[bytes, bytes, bool]":
    before = bytearray(ram_before(c))
    before[GO] = seq
    before[DONE] = host.ram()[DONE]
    for lo, hi in POKED:
        host.poke(lo, bytes(before[lo:hi]))
    getattr(host, "start", lambda case: None)(c)
    for _ in range(CALL_LIMIT // 2):
        host.run(2)
        ram = host.ram()
        if ram[DONE] == seq:
            return bytes(before), ram, True
    return bytes(before), host.ram(), False


def check(open_host, all_cases: List[Case]) -> List[Check]:
    """Every case on one core. `open_host()` boots a fresh one."""
    groups: Dict[str, List[str]] = {}
    ran: Dict[str, int] = {}
    extra: List[Check] = []
    todo: Optional[List[Case]] = None
    boots = seq = 0
    while todo is None or todo:
        host = open_host()
        boots += 1
        hung = False
        sides = [pristine(0), pristine(1)]
        try:
            restores = host.disk() is not None
            if todo is None:
                todo = plan(all_cases, restores)
            if not _boot(host):
                extra.append(Check("boot", False, "the test program was never reached"))
                break
            while todo and not hung:
                c = todo.pop(0)
                seq = seq % 250 + 1
                if restores:
                    host.restore()
                    sides = [pristine(0), pristine(1)]
                before, after, returned = _call(host, c, seq)
                ran[c.group] = ran.get(c.group, 0) + 1
                sides = [effect(sides[0], c), sides[1]]
                why = []
                if returned:
                    why.append(judge_ram(c, before, after))
                else:
                    hung = True
                    host.swap_side()            # what a player does with a game that stopped
                    host.run(AFTER_SWAP)
                    why.append("did not return")
                if restores:
                    why.append(judge_disk(host.disk(), sides))
                why = ", ".join(w for w in why if w)
                if why:
                    groups.setdefault(c.group, []).append("%s: %s" % (str(c).split(" at ", 1)[1], why))
        finally:
            final = host.close()
        if final is not None and not restores and not hung:
            damage = judge_disk(final, sides)
            extra.append(Check("disk after the whole boot", not damage, damage))
        if hung and not restores:
            damage = judge_disk(final, sides)
            if damage:
                extra.append(Check("disk after a call that did not return", False, damage))
        if boots >= MAX_BOOTS:
            break
    for c in todo or []:
        groups.setdefault(c.group, []).append("$%04X: not run, too many calls never came back" % c.at)
    names = ["%s %s" % (call, p) for call, params in PARAMS.items() for p in params]
    out = []
    for g in names:
        bad = groups.get(g, [])
        out.append(Check(g, not bad and bool(ran.get(g)), "%d of %d places wrong: %s" % (len(bad), ran.get(g, 0), "; ".join(bad[:3])) if bad else "%d places" % ran.get(g, 0)))
    return out + extra


class LibretroHost:
    """One boot of the stack disk on a libretro core, in its own system folder, which is also the save folder."""

    def __init__(self, name: str, core, path: str, tmp: str):
        self.name, self.core, self.path, self.tmp = name, core, path, tmp
        core.load(path)
        self.saved = core.memory(MEMORY_SAVE_RAM)       # empty: this core keeps a patch file of its own instead (Mesen)

    def ram(self) -> bytes:
        return self.core.memory(MEMORY_SYSTEM_RAM, 0, 0x800)

    def poke(self, at: int, data: bytes) -> None:
        self.core.poke(MEMORY_SYSTEM_RAM, at, data)

    def run(self, frames: int) -> None:
        self.core.run(frames)

    def _sides(self, memory: bytes) -> List[List[bytes]]:
        each = len(memory) // 2
        parse = blocks_of_fds if each == d.SIDE_BYTES else blocks_of_track
        return [parse(memory[:each]), parse(memory[each:])]

    def disk(self):
        return self._sides(self.core.memory(MEMORY_SAVE_RAM)) if self.saved else None

    def restore(self) -> None:
        self.core.poke(MEMORY_SAVE_RAM, 0, self.saved)

    def swap_side(self) -> None:
        if self.core.eject_disc and self.core.set_disc:
            self.core.eject_disc(True)
            self.core.run(30)
            self.core.set_disc(1)
            self.core.run(30)
            self.core.eject_disc(False)

    def close(self):
        self.core.close()
        if self.saved:
            return None
        with open(self.path, "rb") as f:
            data = f.read()
        patch = os.path.splitext(self.path)[0] + ".ips"
        if os.path.isfile(patch):
            with open(patch, "rb") as f:
                data = apply_ips(data, f.read())
        return [blocks_of_fds(side) for side in d.sides_of(data)]


def run_stack(core_name, sysdir_files, disk, tmp, open_core=None):
    trace = Trace(core_name)
    open_core = open_core or fdssave._default_core
    boot = [0]

    def open_host():
        boot[0] += 1
        sysdir = os.path.join(tmp, "boot%d" % boot[0])         # fresh each time: no patch of an earlier boot is loaded
        os.makedirs(sysdir, exist_ok=True)
        for name, data in sysdir_files.items():
            with open(os.path.join(sysdir, name), "wb") as f:
                f.write(data)
        copy = os.path.join(sysdir, CART)
        with open(disk, "rb") as f, open(copy, "wb") as out:
            out.write(f.read())
        return LibretroHost(core_name, open_core(core_name, sysdir, dict(OPTIONS.get(core_name, {}))), copy, tmp)

    try:
        trace.checks = check(open_host, cases())
    except (EmuError, provision.ProvisionError, OSError, ValueError) as e:
        trace.crashed = str(e).splitlines()[0][:200]
    return trace


def plan_items(sysdir_files):
    """(core, run) per core, for the runner."""
    disk = os.path.join(CARTS, "prebuilt", CART)
    return [(c, lambda tmp, c=c: run_stack(c, sysdir_files, disk, tmp)) for c in CORES]
