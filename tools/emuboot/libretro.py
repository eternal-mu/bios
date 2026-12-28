# SPDX-License-Identifier: MPL-2.0
"""A small headless libretro host (ctypes): load a core, give it a system folder and options, load one piece of content, run frames, read the
system RAM and the last video frame. Audio is dropped unless a `audio_sink` is set (gallery.py records it to a file, never plays it). No input, no window. Used for Geolith and, once their BIOS images exist, Beetle Lynx / Handy and
Gearcoleco. The core is the only emulator code involved; nothing is printed from it (cores log through callbacks we do not install).
"""
from __future__ import annotations

import ctypes as C
import os
import struct
from typing import Callable, Dict, Optional, Tuple

ENV_GET_SYSTEM_DIRECTORY = 9
ENV_SET_KEYBOARD_CALLBACK = 12
ENV_SET_DISK_CONTROL_INTERFACE = 13
ENV_SET_PIXEL_FORMAT = 10
ENV_GET_VARIABLE = 15
ENV_SET_VARIABLES = 16
ENV_GET_VARIABLE_UPDATE = 17
ENV_GET_LOG_INTERFACE = 27
ENV_GET_SAVE_DIRECTORY = 31
MEMORY_SYSTEM_RAM = 2
MEMORY_VIDEO_RAM = 3
PIXEL_0RGB1555, PIXEL_XRGB8888, PIXEL_RGB565 = 0, 1, 2


class EmuError(Exception):
    """The core could not be loaded or started."""


class _Var(C.Structure):
    _fields_ = [("key", C.c_char_p), ("value", C.c_char_p)]


class _AvInfo(C.Structure):
    _fields_ = [("base_w", C.c_uint), ("base_h", C.c_uint), ("max_w", C.c_uint), ("max_h", C.c_uint), ("aspect", C.c_float),
                ("fps", C.c_double), ("sample_rate", C.c_double)]


class _GameInfo(C.Structure):
    _fields_ = [("path", C.c_char_p), ("data", C.c_void_p), ("size", C.c_size_t), ("meta", C.c_char_p)]


_ENV = C.CFUNCTYPE(C.c_bool, C.c_uint, C.c_void_p)
_VIDEO = C.CFUNCTYPE(None, C.c_void_p, C.c_uint, C.c_uint, C.c_size_t)
_LOG = C.CFUNCTYPE(None, C.c_int, C.c_char_p)      # the core's printf-style log call: the first two arguments only, the rest is ignored (nothing is printed)
_AUDIO1 = C.CFUNCTYPE(None, C.c_int16, C.c_int16)
_AUDIOB = C.CFUNCTYPE(C.c_size_t, C.c_void_p, C.c_size_t)
_POLL = C.CFUNCTYPE(None)
_INPUT = C.CFUNCTYPE(C.c_int16, C.c_uint, C.c_uint, C.c_uint, C.c_uint)
_KEYBOARD = C.CFUNCTYPE(None, C.c_bool, C.c_uint, C.c_uint32, C.c_uint16)       # down, key code, character, modifiers


class _KeyboardCallback(C.Structure):
    _fields_ = [("callback", _KEYBOARD)]


def to_bgra(fmt: int, data: bytes, width: int, height: int, pitch: int) -> bytes:
    """A video frame as 4 bytes a pixel (B, G, R, 0xFF), whatever pixel format the core uses."""
    if fmt == PIXEL_XRGB8888:
        if pitch == width * 4:
            return data[:width * height * 4]
        return b"".join(data[y * pitch:y * pitch + width * 4] for y in range(height))
    out = bytearray()
    for y in range(height):
        row = data[y * pitch:y * pitch + width * 2]
        for i in range(0, width * 2, 2):
            v = row[i] | (row[i + 1] << 8)
            if fmt == PIXEL_RGB565:
                r, g, b = (v >> 11) & 31, (v >> 5) & 63, v & 31
                r, g, b = (r << 3) | (r >> 2), (g << 2) | (g >> 4), (b << 3) | (b >> 2)
            else:
                r, g, b = (v >> 10) & 31, (v >> 5) & 31, v & 31
                r, g, b = (r << 3) | (r >> 2), (g << 3) | (g >> 2), (b << 3) | (b >> 2)
            out += bytes((b, g, r, 255))
    return bytes(out)


class Core:
    def __init__(self, so_path: str, system_dir: str, options: Optional[Dict[str, str]] = None, save_dir: Optional[str] = None,
                 init_first: bool = False,      # Mesen: the video and audio sinks exist only after retro_init, and setting one earlier crashes it
                 defaults: bool = False):
        """`defaults`: answer every option the caller did not set with the core's own default, as a real front end does (some cores switch things off
        when an option has no answer at all)."""
        if not os.path.isfile(so_path):
            raise EmuError("core not found: " + os.path.basename(so_path))
        self.lib = C.CDLL(so_path)
        self.system_dir = system_dir.encode()
        self.save_dir = (save_dir or system_dir).encode()
        self.options = {k: v.encode() for k, v in (options or {}).items()}
        self.defaults = defaults
        self._keyboard = None                   # the core's key event call, once it has offered one
        self.fmt = PIXEL_0RGB1555
        self.capture = False
        self.input_state: Optional[Callable[[int, int, int, int], int]] = None          # (port, device, index, id) -> value; None: nothing held
        self.eject_disc: Optional[Callable[[bool], bool]] = None                        # the core's tray control, once it has offered one
        self.set_disc: Optional[Callable[[int], bool]] = None                           # which of the images goes in, with the tray open
        self.shot: Optional[Tuple[int, int, bytes]] = None
        self.video_sink: Optional[Callable[[int, int, bytes], None]] = None     # called with every frame's (width, height, BGRA bytes)
        self.audio_sink: Optional[Callable[[bytes], None]] = None               # called with signed 16-bit little-endian stereo samples
        self._keep = []
        self._loaded = False
        self.lib.retro_get_memory_data.restype = C.c_void_p
        self.lib.retro_get_memory_data.argtypes = [C.c_uint]
        self.lib.retro_get_memory_size.restype = C.c_size_t
        self.lib.retro_get_memory_size.argtypes = [C.c_uint]
        self._cbs = (_ENV(self._env), _VIDEO(self._video), _AUDIO1(self._audio1), _AUDIOB(self._audiob), _POLL(lambda: None),
                     _INPUT(lambda a, b, c, d: self.input_state(a, b, c, d) if self.input_state else 0))
        self.lib.retro_set_environment(self._cbs[0])
        if init_first:
            self.lib.retro_init()
        self.lib.retro_set_video_refresh(self._cbs[1])
        self.lib.retro_set_audio_sample(self._cbs[2])
        self.lib.retro_set_audio_sample_batch(self._cbs[3])
        self.lib.retro_set_input_poll(self._cbs[4])
        self.lib.retro_set_input_state(self._cbs[5])
        if not init_first:
            self.lib.retro_init()

    def _env(self, cmd, data):
        c = cmd & 0xFFFF
        if c in (ENV_GET_SYSTEM_DIRECTORY, ENV_GET_SAVE_DIRECTORY):
            buf = C.c_char_p(self.system_dir if c == ENV_GET_SYSTEM_DIRECTORY else self.save_dir)
            self._keep.append(buf)
            C.cast(data, C.POINTER(C.c_char_p))[0] = buf
            return True
        if c == ENV_GET_LOG_INTERFACE:
            self._log = _LOG(lambda level, fmt: None)       # cores that log through it crash on a missing one
            C.cast(data, C.POINTER(C.c_void_p))[0] = C.cast(self._log, C.c_void_p)
            return True
        if c == ENV_SET_KEYBOARD_CALLBACK and data:
            self._keyboard = _KEYBOARD(C.cast(C.cast(data, C.POINTER(C.c_void_p))[0], C.c_void_p).value)
            return True
        if c == ENV_SET_PIXEL_FORMAT:
            self.fmt = C.cast(data, C.POINTER(C.c_int))[0]
            return True
        if c == ENV_GET_VARIABLE:
            var = C.cast(data, C.POINTER(_Var))[0]
            key = var.key.decode() if var.key else ""
            if key in self.options:
                # the struct is a view of the core's memory: the value bytes must outlive this call, so they live as long as the core
                C.cast(data, C.POINTER(_Var))[0].value = self.options[key]
                return True
            return False
        if c == ENV_SET_DISK_CONTROL_INTERFACE and data:
            members = C.cast(data, C.POINTER(C.c_void_p * 4))[0]     # set_eject_state, get_eject_state, get_image_index, set_image_index
            if members[0]:
                self.eject_disc = C.CFUNCTYPE(C.c_bool, C.c_bool)(members[0])
            if members[3]:
                self.set_disc = C.CFUNCTYPE(C.c_bool, C.c_uint)(members[3])
            return True
        if c == ENV_SET_VARIABLES:
            if self.defaults and data:
                announced, i = C.cast(data, C.POINTER(_Var)), 0
                while announced[i].key:
                    # the value is "Description; default|other|...": the default comes first
                    self.options.setdefault(announced[i].key.decode(), announced[i].value.split(b"; ", 1)[-1].split(b"|")[0])
                    i += 1
            return True
        if c == ENV_GET_VARIABLE_UPDATE:
            C.cast(data, C.POINTER(C.c_bool))[0] = False
            return True
        return False

    def _audio1(self, left, right):
        if self.audio_sink:
            self.audio_sink(struct.pack("<hh", left, right))

    def _audiob(self, data, frames):
        if self.audio_sink and data:
            self.audio_sink(C.string_at(data, frames * 4))
        return frames

    def _video(self, data, width, height, pitch):
        if (self.capture or self.video_sink) and data:
            px = to_bgra(self.fmt, C.string_at(data, pitch * height), width, height, pitch)
            if self.capture:
                self.shot = (width, height, px)
            if self.video_sink:
                self.video_sink(width, height, px)

    def key(self, code: int, down: bool) -> None:
        """Press or release a key of the core's keyboard (libretro key codes)."""
        if not self._keyboard:
            raise EmuError("the core registered no keyboard")
        self._keyboard(down, code, 0, 0)

    def av_info(self) -> Tuple[float, float]:
        """(frames per second, audio sample rate) the core reports; call after load()."""
        info = _AvInfo()
        self.lib.retro_get_system_av_info(C.byref(info))
        return info.fps, info.sample_rate

    def load(self, path: str) -> None:
        with open(path, "rb") as f:
            blob = f.read()
        buf = C.create_string_buffer(blob, len(blob))
        self._keep.append(buf)
        info = _GameInfo(path.encode(), C.cast(buf, C.c_void_p), len(blob), None)
        if not self.lib.retro_load_game(C.byref(info)):
            raise EmuError("the core refused the content")
        self._loaded = True

    def run(self, frames: int = 1) -> None:
        for _ in range(frames):
            self.lib.retro_run()

    def serialize(self) -> bytes:
        """The core's save state, or b"" where it gives none."""
        self.lib.retro_serialize_size.restype = C.c_size_t
        self.lib.retro_serialize.argtypes = [C.c_void_p, C.c_size_t]
        self.lib.retro_serialize.restype = C.c_bool
        out = C.create_string_buffer(self.lib.retro_serialize_size())
        return out.raw if self.lib.retro_serialize(out, len(out)) else b""

    def memory(self, kind: int, offset: int = 0, size: Optional[int] = None) -> bytes:
        ptr = self.lib.retro_get_memory_data(kind)
        total = self.lib.retro_get_memory_size(kind)
        if not ptr or not total:
            return b""
        size = total - offset if size is None else min(size, total - offset)
        return C.string_at(ptr + offset, size)

    def poke(self, kind: int, offset: int, data: bytes) -> None:
        """Writes into a core's memory area; refused when it does not fit."""
        ptr = self.lib.retro_get_memory_data(kind)
        total = self.lib.retro_get_memory_size(kind)
        if not ptr or offset < 0 or offset + len(data) > total:
            raise EmuError("write outside the core's memory area")
        C.memmove(ptr + offset, bytes(data), len(data))

    def close(self) -> None:
        if self._loaded:
            self.lib.retro_unload_game()
            self._loaded = False
        self.lib.retro_deinit()
