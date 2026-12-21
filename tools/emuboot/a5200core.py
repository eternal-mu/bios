# SPDX-License-Identifier: MPL-2.0
"""A minimal headless libretro host for the a5200 core: a temp system folder holding the image under test, a cart, frames, the savestate, the
video frame digest and the core's log. No audio, no window, no core patch.

The core falls back to its built-in alternative OS **silently** when `5200.rom` is missing or short, so
every boot checks the core's log for `Read bios:` and raises `ImageNotLoaded` without it: a result about the wrong ROM is worse than none."""
from __future__ import annotations

import ctypes
import hashlib
import os
import tempfile
from typing import Callable, Dict, List, Optional

ENV_GET_SYSTEM_DIRECTORY = 9
ENV_SET_PIXEL_FORMAT = 10
ENV_GET_VARIABLE = 15
ENV_GET_VARIABLE_UPDATE = 17
ENV_GET_LOG_INTERFACE = 27
ENV_GET_SAVE_DIRECTORY = 31
BIOS_NAME = "5200.rom"
BIOS_SIZE = 2048
LOG_MARK = "Read bios:"
DEVICE_JOYPAD, DEVICE_ANALOG = 1, 5

ENV_CB = ctypes.CFUNCTYPE(ctypes.c_bool, ctypes.c_uint, ctypes.c_void_p)
VIDEO_CB = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint, ctypes.c_size_t)
AUDIO_CB = ctypes.CFUNCTYPE(None, ctypes.c_int16, ctypes.c_int16)
AUDIO_BATCH_CB = ctypes.CFUNCTYPE(ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t)
POLL_CB = ctypes.CFUNCTYPE(None)
INPUT_CB = ctypes.CFUNCTYPE(ctypes.c_int16, ctypes.c_uint, ctypes.c_uint, ctypes.c_uint, ctypes.c_uint)
# The log callback is variadic. The core formats its message itself and calls log(level, "[a5200] %s", msg): the message is the third
# argument, which a plain three-argument callback reads from the third argument register on x86-64 and aarch64.
LOG_CB = ctypes.CFUNCTYPE(None, ctypes.c_int, ctypes.c_char_p, ctypes.c_char_p)


class GameInfo(ctypes.Structure):
    _fields_ = [("path", ctypes.c_char_p), ("data", ctypes.c_void_p), ("size", ctypes.c_size_t), ("meta", ctypes.c_char_p)]


class _Var(ctypes.Structure):
    _fields_ = [("key", ctypes.c_char_p), ("value", ctypes.c_char_p)]


class CoreError(RuntimeError):
    pass


class ImageNotLoaded(CoreError):
    """The core did not log `Read bios:`: it ran its built-in alternative OS, or the image was short or missing."""


def _rmtmp(path: str) -> None:
    try:
        for name in os.listdir(path):
            os.unlink(os.path.join(path, name))
        os.rmdir(path)
    except OSError:
        pass


class Core:
    """One loaded core library. The core keeps global state, so one machine at a time per process: callers fork a child per run."""

    def __init__(self, path: str) -> None:
        if not os.path.exists(path):
            raise CoreError("no a5200 core at the configured path")
        self.path = path
        self.lib = ctypes.CDLL(path)
        lib = self.lib
        lib.retro_serialize_size.restype = ctypes.c_size_t
        lib.retro_serialize.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
        lib.retro_serialize.restype = ctypes.c_bool
        lib.retro_load_game.argtypes = [ctypes.POINTER(GameInfo)]
        lib.retro_load_game.restype = ctypes.c_bool
        lib.retro_unserialize.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
        lib.retro_unserialize.restype = ctypes.c_bool
        self._sysdir = ctypes.create_string_buffer(1)
        self._opts: Dict[str, bytes] = {"a5200_bios": b"official"}
        self.log: List[str] = []
        self.frame_hash = ""
        self.input: Callable[[int, int, int, int], int] = lambda port, dev, idx, id_: 0
        self._cb_env = ENV_CB(self._environment)
        self._cb_video = VIDEO_CB(self._video)
        self._cb_audio = AUDIO_CB(lambda l, r: None)
        self._cb_batch = AUDIO_BATCH_CB(lambda d, n: n)
        self._cb_poll = POLL_CB(lambda: None)
        self._cb_input = INPUT_CB(lambda p, d, i, k: self.input(p, d, i, k))
        self._cb_log = LOG_CB(self._log)
        lib.retro_set_environment(self._cb_env)
        lib.retro_set_video_refresh(self._cb_video)
        lib.retro_set_audio_sample(self._cb_audio)
        lib.retro_set_audio_sample_batch(self._cb_batch)
        lib.retro_set_input_poll(self._cb_poll)
        lib.retro_set_input_state(self._cb_input)
        self._inited = False
        self._busy = False

    def _log(self, level, fmt, msg) -> None:
        self.log.append((msg or fmt or b"").decode("latin-1"))

    def _environment(self, cmd: int, data: Optional[int]) -> bool:
        cmd &= 0xFFFF
        if cmd in (ENV_GET_SYSTEM_DIRECTORY, ENV_GET_SAVE_DIRECTORY):
            ctypes.cast(data, ctypes.POINTER(ctypes.c_char_p))[0] = ctypes.cast(self._sysdir, ctypes.c_char_p)
            return True
        if cmd == ENV_SET_PIXEL_FORMAT:
            return True
        if cmd == ENV_GET_LOG_INTERFACE:
            ctypes.cast(data, ctypes.POINTER(ctypes.c_void_p))[0] = ctypes.cast(self._cb_log, ctypes.c_void_p).value
            return True
        if cmd == ENV_GET_VARIABLE:
            var = ctypes.cast(data, ctypes.POINTER(_Var))[0]
            key = var.key.decode() if var.key else ""
            if key in self._opts:
                ctypes.cast(data, ctypes.POINTER(_Var))[0].value = self._opts[key]
                return True
            return False
        if cmd == ENV_GET_VARIABLE_UPDATE:
            ctypes.cast(data, ctypes.POINTER(ctypes.c_bool))[0] = False
            return True
        return False

    def _video(self, data, w, h, pitch) -> None:
        if data:
            self.frame_hash = hashlib.sha256(ctypes.string_at(data, pitch * h) + b"%d,%d" % (w, h)).hexdigest()[:16]

    def set_options(self, **opts: str) -> None:
        """Core options for the next boot (`a5200_pause_is_reset="enabled"`); the default set is kept for every other key."""
        self._opts = {"a5200_bios": b"official"}
        self._opts.update({k: v.encode() for k, v in opts.items()})

    def boot(self, bios: Optional[bytes], cart: bytes) -> "Machine":
        """Start `cart` with `bios` as 5200.rom in a fresh temp system folder (None: no file at all). Raises ImageNotLoaded when the core did not read it."""
        if self._busy:
            raise CoreError("one machine at a time per core")
        tmp = tempfile.mkdtemp(prefix="a5200-")
        try:
            os.chmod(tmp, 0o700)
            if bios is not None:
                with open(os.path.join(tmp, BIOS_NAME), "wb") as f:
                    f.write(bios)
            self._sysdir = ctypes.create_string_buffer(tmp.encode())
            self.log = []
            if not self._inited:
                self.lib.retro_init()
                self._inited = True
            self._cart = ctypes.create_string_buffer(bytes(cart), len(cart))
            info = GameInfo(b"cart.a52", ctypes.cast(self._cart, ctypes.c_void_p), len(cart), None)
            if not self.lib.retro_load_game(ctypes.byref(info)):
                raise CoreError("the core refused the cart")
            if not any(LOG_MARK in line for line in self.log):
                self.lib.retro_unload_game()
                raise ImageNotLoaded("image not loaded: the core did not read 5200.rom (it fell back to its built-in OS)")
        except BaseException:
            _rmtmp(tmp)
            raise
        self._busy = True
        return Machine(self, tmp)


class Machine:
    """A running cart. Close it (or use `with`) so the temp folder holding the image under test is removed."""

    def __init__(self, core: Core, tmp: str) -> None:
        self.core, self._tmp, self.frame, self.closed = core, tmp, 0, False
        self.frame_hashes: List[str] = []

    def run_frame(self) -> None:
        self.core.lib.retro_run()
        self.frame += 1
        self.frame_hashes.append(self.core.frame_hash)

    def state(self) -> bytes:
        lib = self.core.lib
        size = lib.retro_serialize_size()
        buf = ctypes.create_string_buffer(size)
        if not lib.retro_serialize(buf, size):
            raise CoreError("retro_serialize failed")
        return buf.raw

    def load_state(self, blob: bytes) -> None:
        """Put a savestate back (for a state patched in RAM)."""
        buf = ctypes.create_string_buffer(bytes(blob), len(blob))
        if not self.core.lib.retro_unserialize(buf, len(blob)):
            raise CoreError("retro_unserialize failed")

    def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        try:
            self.core.lib.retro_unload_game()
        finally:
            self.core._busy = False
            _rmtmp(self._tmp)

    def __enter__(self) -> "Machine":
        return self

    def __exit__(self, *exc) -> None:
        self.close()
