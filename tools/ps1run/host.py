# SPDX-License-Identifier: MPL-2.0
"""A headless PlayStation host over two libretro cores: boot a BIOS image with a test disc (or an open tray), step frames, read and write RAM,
and have the probe perform calls. One forked child per boot (the cores keep global state).

The image under test is staged, under the region's file name, in a fresh system directory that holds nothing else."""
from __future__ import annotations

import ctypes as C
import os
import sys
import tempfile
import zlib
from typing import List, Optional

from emuboot import libretro, provision
from ps1run import framework

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "testcarts", "ps1"))
import ps1layout as layout  # noqa: E402
import ps1mips as mips  # noqa: E402
import ps1mkdisc as mkdisc  # noqa: E402

BIOS_SIZE = 512 * 1024
BIOS_NAMES = {"jp": "scph5500.bin", "na": "scph5501.bin", "eu": "scph5502.bin"}
CORES = {
    # name in tools/emuboot/pins.toml, override variable, core options (the whole BIOS runs: no skipping, no logo shortcut)
    "beetle": ("beetle_psx", "PS1RUN_BEETLE", lambda bios: {"beetle_psx_renderer": "software", "beetle_psx_skip_bios": "disabled",
                                                             "beetle_psx_override_bios": "disabled", "beetle_psx_internal_resolution": "1x(native)"}),
    "rearmed": ("pcsx_rearmed", "PS1RUN_REARMED", lambda bios: {"pcsx_rearmed_bios": bios, "pcsx_rearmed_show_bios_bootlogo": "enabled",
                                                                 "pcsx_rearmed_drc": "disabled", "pcsx_rearmed_memcard1": "libretro",
                                                                 # its thread makes the drive's timing depend on the host's load
                                                                 "pcsx_rearmed_cd_readahead": "0",
                                                                 "pcsx_rearmed_memcard2": "disabled"}),
}
# The same core with its recompiler, at a commit of its own. Only the checks marked drc run on it (framework.Case).
DRC = "rearmed-drc"
CORES[DRC] = ("pcsx_rearmed_drc", "PS1RUN_REARMED_DRC", lambda bios: dict(CORES["rearmed"][2](bios), pcsx_rearmed_drc="enabled"))
SHARED_RAM = 2  # RETRO_MEMORY_SYSTEM_RAM
CARD_RAM = 0    # RETRO_MEMORY_SAVE_RAM: the card in slot 1
BOOT_LIMIT = 1800


class HostError(Exception):
    pass


class Stuck(HostError, framework.Stuck):
    """A call did not come back in its frame limit (or the machine went somewhere else)."""


class NoHandoff(HostError, framework.NoHandoff):
    pass


class _DiskControl(C.Structure):
    """retro_disk_control_callback, as far as it is used."""
    _fields_ = [("set_eject_state", C.CFUNCTYPE(C.c_bool, C.c_bool)), ("get_eject_state", C.CFUNCTYPE(C.c_bool)),
                ("get_image_index", C.CFUNCTYPE(C.c_uint)), ("set_image_index", C.CFUNCTYPE(C.c_bool, C.c_uint))]


def core_path(core: str) -> str:
    pin, variable, _ = CORES[core]
    return os.environ.get(variable) or provision.ensure_core(pin)


class Machine(libretro.Core):
    def __init__(self, core: str, so: str, system_dir: str, region: str):
        self.name, self.region = core, region
        self.frame = 0
        self.last = (0, 0, b"", 0)          # width, height, raw bytes, pitch of the last frame shown
        self.hashes: List[int] = []
        self.handoff_frame: Optional[int] = None
        self.buttons = [0, 0]               # RETRO_DEVICE_ID_JOYPAD mask per port
        self._bump = layout.SCRATCH
        self._disk = None
        self._state = None
        super().__init__(so, system_dir, options=CORES[core][2](BIOS_NAMES[region]))
        self.input_state = self._input
        for name in ("retro_serialize", "retro_unserialize"):
            fn = getattr(self.lib, name)
            fn.argtypes, fn.restype = [C.c_void_p, C.c_size_t], C.c_bool
        self.lib.retro_serialize_size.restype = C.c_size_t

    def _env(self, cmd, data):
        if cmd & 0xffff == libretro.ENV_SET_DISK_CONTROL_INTERFACE and data:
            self._disk = _DiskControl.from_buffer_copy(C.string_at(data, C.sizeof(_DiskControl)))
        return super()._env(cmd, data)

    def _input(self, port, device, index, ident):
        if port > 1 or device & 0xff != 1:
            return 0
        if ident == 256:                    # RETRO_DEVICE_ID_JOYPAD_MASK
            return self.buttons[port]
        return (self.buttons[port] >> ident) & 1

    def _video(self, data, width, height, pitch):
        if not data:
            self.hashes.append(self.hashes[-1] if self.hashes else 0)
            return
        raw = C.string_at(data, pitch * height)
        self.last = (width, height, raw, pitch)
        self.hashes.append(zlib.crc32(raw))
        super()._video(data, width, height, pitch)      # keeps the picture while capture is on, and feeds a video sink

    def picture(self):
        """(width, height, BGRA bytes) of the last frame shown."""
        width, height, raw, pitch = self.last
        return width, height, libretro.to_bgra(self.fmt, raw, width, height, pitch) if raw else b""

    def load(self, path: str) -> None:
        info = libretro._GameInfo(path.encode(), None, 0, None)
        if not self.lib.retro_load_game(C.byref(info)):
            raise HostError("the core refused to start (is the BIOS image 512 KiB?)")
        self._loaded = True

    def run(self, frames: int = 1) -> None:
        for _ in range(frames):
            self.lib.retro_run()
            self.frame += 1

    # ---- RAM (both cores keep it in the console's little-endian order) ----
    def _at(self, addr: int, n: int) -> int:
        ptr = self.lib.retro_get_memory_data(SHARED_RAM)
        physical = addr & 0x1fffffff
        if not ptr or physical >= 0x800000 or (physical & 0x1fffff) + n > 0x200000:
            raise HostError("address %08X is not in main RAM" % addr)
        return ptr + (physical & 0x1fffff)

    def read(self, addr: int, n: int) -> bytes:
        return C.string_at(self._at(addr, n), n)

    def write(self, addr: int, data: bytes) -> None:
        C.memmove(self._at(addr, len(data)), bytes(data), len(data))

    def u32(self, addr: int) -> int:
        return int.from_bytes(self.read(addr, 4), "little")

    def u16(self, addr: int) -> int:
        return int.from_bytes(self.read(addr, 2), "little")

    def u8(self, addr: int) -> int:
        return self.read(addr, 1)[0]

    def put32(self, addr: int, *values: int) -> None:
        self.write(addr, b"".join((v & 0xffffffff).to_bytes(4, "little") for v in values))

    def card(self) -> bytes:
        ptr, size = self.lib.retro_get_memory_data(CARD_RAM), self.lib.retro_get_memory_size(CARD_RAM)
        return C.string_at(ptr, size) if ptr and size else b""

    def put_card(self, data: bytes) -> None:
        ptr, size = self.lib.retro_get_memory_data(CARD_RAM), self.lib.retro_get_memory_size(CARD_RAM)
        if not ptr or len(data) > size:
            raise HostError("the core exposes no memory card")
        C.memmove(ptr, bytes(data), len(data))

    # ---- the tray ----
    def set_tray(self, is_open: bool) -> None:
        if not self._disk or not self._disk.set_eject_state(is_open):
            raise HostError("the core offers no way to move the tray")

    def select_disc(self, index: int) -> None:
        if not self._disk or not self._disk.set_image_index(index):
            raise HostError("the core offers no way to change the disc")

    # ---- the saved state every check starts from ----
    def save(self) -> None:
        size = self.lib.retro_serialize_size()
        buf = C.create_string_buffer(size)
        if not self.lib.retro_serialize(buf, size):
            raise HostError("the core could not save its state")
        self._state = (buf, size, self.frame, self.card(), self.handoff_frame)

    def restore(self) -> None:
        if not self._state:
            return
        buf, size, frame, card, handoff = self._state
        if not self.lib.retro_unserialize(buf, size):
            raise HostError("the core could not restore its state")
        self.frame, self.handoff_frame = frame, handoff
        self.buttons = [0, 0]
        self.hashes = []
        self._bump = layout.SCRATCH
        if card:
            self.put_card(card)

    # ---- scratch memory, handed out per case ----
    def reset_scratch(self) -> None:
        self._bump = layout.SCRATCH
        self.write(layout.SCRATCH, bytes(layout.SCRATCH_SIZE))

    def alloc(self, n: int, align: int = 16) -> int:
        at = (self._bump + align - 1) & ~(align - 1)
        self._bump = at + n
        if self._bump > layout.SCRATCH + layout.SCRATCH_SIZE:
            raise HostError("the case asked for more scratch memory than there is")
        return at

    def data(self, payload: bytes) -> int:
        at = self.alloc(len(payload) or 1)
        self.write(at, payload)
        return at

    def cstr(self, text) -> int:
        return self.data((text.encode() if isinstance(text, str) else text) + b"\0")

    def string(self, addr: int, limit: int = 256) -> bytes:
        return self.read(addr, limit).split(b"\0")[0]

    # ---- the boot and the probe ----
    def boot(self, limit: int = BOOT_LIMIT) -> None:
        while self.frame < limit:
            self.run()
            if self.u32(layout.RESULT) == layout.MAGIC:
                self.handoff_frame = self.frame
                return
        raise NoHandoff("the disc's program was not running after %d frames" % limit)

    def helper(self, name: str) -> int:
        return self.u32(layout.RESULT + layout.HELPERS_AT + 4 * layout.HELPERS.index(name))

    def counter(self, name: str) -> int:
        return self.u32(self.helper("counters") + 4 * layout.COUNTERS.index(name))

    def snapshot(self) -> dict:
        return {n: self.u32(layout.RESULT + layout.SNAPSHOT_AT + 4 * i) for i, n in enumerate(layout.SNAPSHOT)}

    def ops(self, entries, limit: int = 240) -> List[int]:
        """Queue [(op, at, function, args...)], run until the probe has done them all, return their values."""
        if len(entries) > layout.QUEUE_MAX:
            raise HostError("too many queued operations")
        for i, (op, at, function, *args) in enumerate(entries):
            words = [op, at, function] + list(args) + [0] * (6 - len(args))
            self.put32(layout.QUEUE + 4 * (layout.QUEUE_HEADER + i * layout.ENTRY_WORDS), *words)
            self.put32(layout.RESULTS + 8 * i, 0, 0)
        self.put32(layout.QUEUE + 4, len(entries), 0)
        self.put32(layout.QUEUE, 1)
        for _ in range(limit):
            self.run()
            if not self.u32(layout.QUEUE):
                return [self.u32(layout.RESULTS + 8 * i) for i in range(len(entries))]
        raise Stuck("operation %d of %d did not come back" % (self.u32(layout.QUEUE + 8) + 1, len(entries)))

    def call(self, table: int, function: int, *args: int, limit: int = 240) -> int:
        return self.ops([(layout.OP_CALL, table, function) + args], limit)[0]

    def fn(self, address: int, *args: int, limit: int = 240) -> int:
        return self.ops([(layout.OP_FN, address, 0) + args], limit)[0]

    def syscall(self, number: int, a1: int = 0) -> int:
        return self.ops([(layout.OP_SYSCALL, 0, 0, number, a1)])[0]

    def read32(self, address: int) -> int:
        """A hardware register (RAM is read directly: u32)."""
        return self.ops([(layout.OP_READ32, address, 0)])[0]

    def read16(self, address: int) -> int:
        return self.ops([(layout.OP_READ16, address, 0)])[0]

    def write32(self, address: int, value: int) -> None:
        self.ops([(layout.OP_WRITE32, address, 0, value)])

    def write16(self, address: int, value: int) -> None:
        self.ops([(layout.OP_WRITE16, address, 0, value)])

    def stub(self, *items) -> int:
        """A small program of MIPS words (testcarts/ps1/ps1mips.py) in scratch memory; its address."""
        return self.data(mips.words(*items))

    def interrupts_on(self) -> None:
        self.syscall(2)

    def status_register(self) -> int:
        return self.fn(self.stub(mips.mfc0("v0", 12), mips.NOP, mips.jr("ra"), mips.NOP))


def stage(tmp: str, bios: bytes, exe: bytes, region: str):
    """(system dir, cue path) in tmp: the image under the region's name, and the region's test disc."""
    if len(bios) != BIOS_SIZE:
        raise HostError("a PlayStation BIOS image is %d bytes, this one is %d" % (BIOS_SIZE, len(bios)))
    system = os.path.join(tmp, "system")
    os.mkdir(system, 0o700)
    with open(os.path.join(system, BIOS_NAMES[region]), "wb") as f:
        f.write(bios)
    return system, mkdisc.write(tmp, exe, region)


def open_machine(core: str, region: str, tmp: str, bios: bytes, exe: bytes, so: Optional[str] = None, media: str = "disc") -> Machine:
    """media: disc (the test disc), tray (the same disc, the lid open from power on), bad (an unreadable disc in the drive, the test disc second
    in the core's list), cnf:<key> (a test disc that differs in what starts it, ps1mkdisc.variants), swap (the test disc in the drive, one with a file more second in
    the list, for a check to swap in)."""
    system, cue = stage(tmp, bios, exe, region)
    if media == "bad":
        cue = mkdisc.write_good_then_bad(tmp, exe, region)
    elif media.startswith("cnf:"):
        cue = mkdisc.write_good_then_variant(tmp, exe, region, media[4:])
    elif media == "swap":
        cue = mkdisc.write_good_then_variant(tmp, exe, region, "second")
    m = Machine(core, so or core_path(core), system, region)
    m.image = bios
    m.load(cue)
    if media == "tray":
        m.set_tray(True)
    if media == "bad" or media.startswith("cnf:"):
        m.set_tray(True)
        m.select_disc(1)
        m.set_tray(False)
    return m


def probe_exe() -> bytes:
    path = os.path.join(os.path.dirname(os.path.abspath(mkdisc.__file__)), "prebuilt", "probe.exe")
    with open(path, "rb") as f:
        return f.read()


def temp_dir():
    return tempfile.TemporaryDirectory(prefix="ps1run-")
