# SPDX-License-Identifier: MPL-2.0
"""Compiles the hardware-free C of the PlayStation BIOS into a host library for its unit tests."""
import ctypes
import os
import shutil
import subprocess
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
CC = shutil.which("cc") or shutil.which("gcc")


def load(source, include=()):
    """A ctypes library built from ps1/<source>; `include` adds directories of generated headers."""
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, "lib.so")
        subprocess.run([CC, "-shared", "-fPIC", "-std=c11", "-Wall", "-Werror", "-I", os.path.join(HERE, "include"),
                        *("-I" + d for d in include), "-o", out, os.path.join(HERE, source)], check=True)
        return ctypes.CDLL(out)
