# SPDX-License-Identifier: MPL-2.0
"""The second core (Yaba Sanshiro, libretro) on the same host as Beetle. Two differences the host has to cover:

- the pinned build draws with OpenGL only, so the host gives it an offscreen context (EGL with no window) and reads each frame back; a patched
  build that draws in software asks for none and hands its frames over like any core;
- it exposes no work RAM through libretro, so the two banks are found through the symbols of the built library (`nm`; a stripped build will not do).
"""
from __future__ import annotations

import ctypes as C
import subprocess
import zlib
from typing import Dict

from . import cores, host

ENV_SET_HW_RENDER = 14
ENV_GET_LOG_INTERFACE = 27
EGL_PLATFORM_SURFACELESS = 0x31DD
EGL_OPENGL_API = 0x30A2
FRAME_SIZE = 1024          # the offscreen buffer's side: more than any picture at its native resolution

_RESET = C.CFUNCTYPE(None)
_FBO = C.CFUNCTYPE(C.c_size_t)
_PROC = C.CFUNCTYPE(C.c_void_p, C.c_char_p)
_LOG = C.CFUNCTYPE(None, C.c_int, C.c_char_p)          # printf-like; what follows the format is not read
_log = _LOG(lambda level, fmt: None)


class _HwRender(C.Structure):
    _fields_ = [("context_type", C.c_uint), ("context_reset", C.c_void_p), ("get_current_framebuffer", C.c_void_p), ("get_proc_address", C.c_void_p),
                ("depth", C.c_bool), ("stencil", C.c_bool), ("bottom_left_origin", C.c_bool), ("version_major", C.c_uint), ("version_minor", C.c_uint),
                ("cache_context", C.c_bool), ("context_destroy", C.c_void_p), ("debug_context", C.c_bool)]


def parse_symbols(listing: str) -> Dict[str, int]:
    """`nm` output as {name: address}; undefined symbols have no address and are left out."""
    out = {}
    for line in listing.splitlines():
        parts = line.split()
        if len(parts) == 3:
            out[parts[2]] = int(parts[0], 16)
    return out


def gl_to_bgra(raw: bytes, width: int, height: int) -> bytes:
    """An OpenGL read-back (RGBA, bottom row first) as the host's pictures are: BGRA, top row first."""
    row = width * 4
    out = bytearray(b"".join(raw[y * row:(y + 1) * row] for y in range(height - 1, -1, -1)))
    out[0::4], out[2::4] = out[2::4], out[0::4]
    out[3::4] = b"\xff" * (width * height)
    return bytes(out)


class _Offscreen:
    """An OpenGL context without a window, and the framebuffer the core draws into."""

    def __init__(self, major: int, minor: int):
        try:
            self.egl = C.CDLL("libEGL.so.1")
        except OSError as e:
            raise host.HostError("the second core needs OpenGL through libEGL: %s" % e)
        vp = C.c_void_p
        e = self.egl
        e.eglGetProcAddress.restype, e.eglGetProcAddress.argtypes = vp, [C.c_char_p]
        e.eglGetPlatformDisplay.restype, e.eglGetPlatformDisplay.argtypes = vp, [C.c_uint, vp, vp]
        e.eglInitialize.argtypes = [vp, vp, vp]
        e.eglChooseConfig.argtypes = [vp, vp, vp, C.c_int, vp]
        e.eglCreateContext.restype, e.eglCreateContext.argtypes = vp, [vp, vp, vp, vp]
        e.eglMakeCurrent.argtypes = [vp, vp, vp, vp]
        display = e.eglGetPlatformDisplay(EGL_PLATFORM_SURFACELESS, None, None)
        if not display or not e.eglInitialize(display, None, None) or not e.eglBindAPI(EGL_OPENGL_API):
            raise host.HostError("no offscreen OpenGL display")
        any_surface = (C.c_int * 3)(0x3033, 0, 0x3038)
        config, count = vp(), C.c_int()
        e.eglChooseConfig(display, any_surface, C.byref(config), 1, C.byref(count))
        wanted = (C.c_int * 7)(0x3098, major or 3, 0x30FB, minor or 3, 0x30FD, 2, 0x3038)      # compatibility profile
        context = e.eglCreateContext(display, config if count.value else None, None, wanted)
        if not context or not e.eglMakeCurrent(display, None, None, context):
            raise host.HostError("no OpenGL %d.%d context" % (major or 3, minor or 3))
        self.fbo = self._framebuffer()

    def proc(self, name: bytes):
        return self.egl.eglGetProcAddress(name)

    def gl(self, name: str, result, *args):
        return C.CFUNCTYPE(result, *args)(self.proc(name.encode()))

    def _framebuffer(self) -> int:
        color, depth, fbo = C.c_uint(), C.c_uint(), C.c_uint()
        gen = lambda what, into: self.gl(what, None, C.c_int, C.c_void_p)(1, C.byref(into))
        gen("glGenRenderbuffers", color)
        gen("glGenRenderbuffers", depth)
        gen("glGenFramebuffers", fbo)
        bind = self.gl("glBindRenderbuffer", None, C.c_uint, C.c_uint)
        store = self.gl("glRenderbufferStorage", None, C.c_uint, C.c_uint, C.c_int, C.c_int)
        attach = self.gl("glFramebufferRenderbuffer", None, C.c_uint, C.c_uint, C.c_uint, C.c_uint)
        bind(0x8D41, color.value)
        store(0x8D41, 0x8058, FRAME_SIZE, FRAME_SIZE)        # RGBA8
        bind(0x8D41, depth.value)
        store(0x8D41, 0x88F0, FRAME_SIZE, FRAME_SIZE)        # depth 24, stencil 8
        self.gl("glBindFramebuffer", None, C.c_uint, C.c_uint)(0x8D40, fbo.value)
        attach(0x8D40, 0x8CE0, 0x8D41, color.value)
        attach(0x8D40, 0x821A, 0x8D41, depth.value)
        return fbo.value

    def pixels(self, width: int, height: int) -> bytes:
        buf = C.create_string_buffer(width * height * 4)
        self.gl("glBindFramebuffer", None, C.c_uint, C.c_uint)(0x8CA8, self.fbo)
        self.gl("glReadPixels", None, C.c_int, C.c_int, C.c_int, C.c_int, C.c_uint, C.c_uint, C.c_void_p)(0, 0, width, height, 0x1908, 0x1401, buf)
        return buf.raw


class YabaMachine(host.Machine):
    def __init__(self, so: str, system_dir: str):
        self._so = so
        self._screen = None
        self._context_reset = None
        self._symbols: Dict[str, int] = {}
        super().__init__(so, system_dir)
        self.options = {k: v.encode() for k, v in cores.CORES["yaba"].options.items()}

    def _env(self, cmd, data):
        if cmd & 0xFFFF == ENV_GET_LOG_INTERFACE:      # the pinned build calls its logger whether or not it was given one
            C.cast(data, C.POINTER(C.c_void_p))[0] = C.cast(_log, C.c_void_p).value
            return True
        if cmd & 0xFFFF != ENV_SET_HW_RENDER:
            return super()._env(cmd, data)
        hw = C.cast(data, C.POINTER(_HwRender))[0]
        try:
            self._screen = _Offscreen(hw.version_major, hw.version_minor)
        except host.HostError:
            return False
        self._fbo_cb = _FBO(lambda: self._screen.fbo)
        self._proc_cb = _PROC(lambda name: self._screen.proc(name))
        hw.get_current_framebuffer = C.cast(self._fbo_cb, C.c_void_p).value
        hw.get_proc_address = C.cast(self._proc_cb, C.c_void_p).value
        self._context_reset = _RESET(hw.context_reset)
        return True

    def load(self, path: str) -> None:
        try:
            super().load(path)
        except host.HostError:
            if self._screen is None:
                raise host.HostError("the second core got no OpenGL context")
            raise
        if self._screen is not None:
            self._context_reset()
        nm = subprocess.run(["nm", self._so], capture_output=True, text=True)
        self._symbols = parse_symbols(nm.stdout)
        if not {"HighWram", "LowWram", "retro_run"} <= set(self._symbols):
            raise host.HostError("the second core's build has no symbol table: its work RAM cannot be found")

    def _banks(self):
        loaded_at = C.cast(self.lib.retro_run, C.c_void_p).value - self._symbols["retro_run"]
        low, high = (C.c_void_p.from_address(loaded_at + self._symbols[n]).value for n in ("LowWram", "HighWram"))
        if not low or not high:
            raise host.HostError("the second core has no work RAM yet")
        return low, high

    def _pixels(self, width: int, height: int) -> bytes:
        return self._screen.pixels(width, height)

    def _video(self, data, width, height, pitch):
        if data is None:                                  # the core repeats the last picture
            self.hashes.append(self.hashes[-1] if self.hashes else 0)
            self.blank.append(self.blank[-1] if self.blank else True)
            return
        if self._screen is None:                          # software video: the frame is in the core's memory
            super()._video(data, width, height, pitch)
            return
        raw = self._pixels(width, height)
        self.hashes.append(zlib.crc32(raw))
        self.blank.append(raw == raw[:4] * (len(raw) // 4))
        if self.capture:
            self.shot = (width, height, gl_to_bgra(raw, width, height))
