# SPDX-License-Identifier: MPL-2.0
"""A headless Saturn host: boot a BIOS image with or without a disc, step frames, read and write work RAM, in a forked child.

The core is one of the two in cores.py (Beetle Saturn by default), built from its pin on first use. The BIOS under test is staged under the names that
core reads, in a fresh temp directory that holds nothing else and is removed afterwards. The core keeps
global state and cannot load a second game, so every session is a forked child that sends its result back through a pickle in the temp directory.
"""
from __future__ import annotations

import ctypes as C
import os
import tempfile
import time
import zlib
from typing import Callable, Dict, List, Optional

if __package__ in (None, ""):
    import sys
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
    __package__ = "saturnrun"

from emuboot import libretro  # noqa: E402
from emuboot.forked import HostError, isolated  # noqa: E402

from . import cores  # noqa: E402

BIOS_NAMES = cores.CORES["beetle"].bios_names
BIOS_SIZE = 512 * 1024
HWRAM = 0x06000000
LWRAM = 0x00200000
BANK = 0x100000


class Machine(libretro.Core):
    """The libretro host plus work-RAM access, a cheap per-frame picture fingerprint, the pad in port 1, and on request the picture and the sound."""

    def __init__(self, so: str, system_dir: str):
        self.hashes: List[int] = []
        self.blank: List[bool] = []
        super().__init__(so, system_dir)
        self.held: set = set()                  # libretro's button numbers: 0 is the console's A, 3 Start, 4 to 7 the directions, 8 and 11 C and B
        self.input_state = lambda port, device, index, button: int(port == 0 and button in self.held)

    def _video(self, data, width, height, pitch):
        if not data:
            self.hashes.append(0)
            self.blank.append(True)
            return
        raw = C.string_at(data, pitch * height)
        self.hashes.append(zlib.crc32(raw))
        self.blank.append(raw == raw[:4] * (len(raw) // 4))
        super()._video(data, width, height, pitch)      # keeps the picture while capture is on

    def press(self, button: int, after: int = 60, hold: int = 10) -> None:
        self.held = {button}
        self.run(hold)
        self.held = set()
        self.run(after)

    def listen(self, frames: int = 30) -> bytes:
        """The sound of the next `frames` frames: signed 16-bit little-endian stereo."""
        sound = bytearray()
        self.audio_sink = sound.extend
        try:
            self.run(frames)
        finally:
            self.audio_sink = None
        return bytes(sound)

    def picture(self, frames: int = 2):
        """(width, height, BGRA bytes) after `frames` more frames."""
        self.capture = True
        try:
            self.run(frames)
        finally:
            self.capture = False
        return self.shot

    def load(self, path: str) -> None:
        """Hand the core a path and no data (it reads the disc itself); a path that is not a disc drops the core to the BIOS's own screen."""
        info = libretro._GameInfo(path.encode(), None, 0, None)
        if not self.lib.retro_load_game(C.byref(info)):
            raise HostError("the core refused to start (is the BIOS image 512 KiB?)")
        self._loaded = True

    def _bank(self, addr: int):
        if HWRAM <= addr < HWRAM + 0x2000000:
            return BANK, (addr - HWRAM) % BANK
        if LWRAM <= addr < LWRAM + 0x200000:
            return 0, (addr - LWRAM) % BANK
        raise HostError("address %08X is not in work RAM" % addr)

    def _banks(self):
        """(low bank, high bank) addresses."""
        ptr = self.lib.retro_get_memory_data(libretro.MEMORY_SYSTEM_RAM)
        if not ptr or self.lib.retro_get_memory_size(libretro.MEMORY_SYSTEM_RAM) < 2 * BANK:
            raise HostError("the core does not expose the work RAM")
        return ptr, ptr + BANK

    def read(self, addr: int, n: int) -> bytes:
        """Bytes at a work-RAM address as the SH-2 sees them (the core keeps 16-bit words in host order)."""
        base, off = self._bank(addr)
        if off + n > BANK:
            raise HostError("read runs past the end of a RAM bank")
        lo = off & ~1
        raw = bytearray(C.string_at(self._banks()[base // BANK] + lo, ((off + n + 1) & ~1) - lo))
        raw[0::2], raw[1::2] = raw[1::2], raw[0::2]
        return bytes(raw[off - lo:off - lo + n])

    def write(self, addr: int, data: bytes) -> None:
        base, off = self._bank(addr)
        if off + len(data) > BANK:
            raise HostError("write runs past the end of a RAM bank")
        lo, hi = off & ~1, (off + len(data) + 1) & ~1
        buf = bytearray(self.read(HWRAM + lo if base else LWRAM + lo, hi - lo))
        buf[off - lo:off - lo + len(data)] = data
        buf[0::2], buf[1::2] = buf[1::2], buf[0::2]
        C.memmove(self._banks()[base // BANK] + lo, bytes(buf), len(buf))

    def u32(self, addr: int) -> int:
        return int.from_bytes(self.read(addr, 4), "big")

    def put32(self, addr: int, value: int) -> None:
        self.write(addr, (value & 0xFFFFFFFF).to_bytes(4, "big"))


def stage_bios(sysdir: str, bios: bytes, names=BIOS_NAMES) -> None:
    if len(bios) != BIOS_SIZE:
        raise HostError("a Saturn BIOS image is %d bytes, this one is %d" % (BIOS_SIZE, len(bios)))
    for name in names:
        with open(os.path.join(sysdir, name), "wb") as f:
            f.write(bios)


SAVE_RAM = 0                    # RETRO_MEMORY_SAVE_RAM: the internal backup memory, where a core leaves it to the front end
SAVE_FILE = "backup.bkr"


def restore_saves(m, home: str) -> None:
    path = os.path.join(home, SAVE_FILE)
    if not m.memory(SAVE_RAM) or not os.path.isfile(path):
        return
    with open(path, "rb") as f:
        data = f.read()
    if len(data) != len(m.memory(SAVE_RAM)):
        raise HostError("%s is %d bytes, the core's backup memory is another size" % (SAVE_FILE, len(data)))
    m.poke(SAVE_RAM, 0, data)


def keep_saves(m, home: str) -> None:
    data = m.memory(SAVE_RAM)
    if data:
        with open(os.path.join(home, SAVE_FILE), "wb") as f:
            f.write(data)


def session(bios: bytes, disc: Optional[str], drive: Callable[[Machine], object], core: Optional[str] = None, home: Optional[str] = None) -> object:
    """Boot `bios` (with `disc`, a .cue path, or without), hand the machine to `drive`, return what it returns. One forked child, one machine.
    `home`, when given, is the core's system and save folder and is kept: what one session saves, the next one reads."""
    so = cores.core_path(core)
    kind = cores.kind_of(so)
    with tempfile.TemporaryDirectory(prefix="saturnrun-") as tmp:
        sysdir = home or os.path.join(tmp, "system")
        os.makedirs(sysdir, mode=0o700, exist_ok=True)
        stage_bios(sysdir, bios, cores.CORES[kind].bios_names)

        def child():
            if not os.environ.get("SATURN_VERBOSE"):     # the core prints its own log (disc paths, region); a report carries none of it
                null = os.open(os.devnull, os.O_WRONLY)
                os.dup2(null, 1)
                os.dup2(null, 2)
            if kind == "yaba":
                from .yaba import YabaMachine
                m = YabaMachine(so, sysdir)
            else:
                m = Machine(so, sysdir)
            try:
                m.load(disc if disc else os.path.join(tmp, "no-disc.cue"))
                if home:
                    restore_saves(m, home)
                out = drive(m)
                if home:
                    keep_saves(m, home)
                return out
            finally:
                m.close()
        return isolated(child, tmp)


def now() -> float:
    return time.monotonic()
