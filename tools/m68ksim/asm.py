# SPDX-License-Identifier: MPL-2.0
"""Assemble a test's routines with the m68k binutils of build/toolchains.sh: the flat bytes and the symbols."""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from typing import Dict, Sequence, Tuple

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def available() -> bool:
    return bool(shutil.which("m68k-linux-gnu-as") or shutil.which("m68k-elf-as"))


def assemble(source: str, at: int, include: Sequence[str] = (), defs: Sequence[str] = ()) -> Tuple[bytes, Dict[str, int]]:
    prefix = subprocess.run([os.path.join(ROOT, "build", "toolchains.sh"), "m68k"], check=True, capture_output=True,
                            text=True).stdout.strip()
    with tempfile.TemporaryDirectory(prefix="m68ksim-") as tmp:
        src, obj, elf, raw = (os.path.join(tmp, n) for n in ("t.S", "t.o", "t.elf", "t.bin"))
        with open(src, "w") as f:
            f.write(source)
        cmd = [prefix + "as", "-m68000", "--register-prefix-optional", "-o", obj, src]
        for path in include:
            cmd += ["-I", path]
        for name in defs:
            cmd += ["--defsym", name]
        subprocess.run(cmd, check=True)
        subprocess.run([prefix + "ld", "-Ttext=0x%X" % at, "-e", "0x%X" % at, "-o", elf, obj], check=True)
        subprocess.run([prefix + "objcopy", "-O", "binary", "-j", ".text", elf, raw], check=True)
        names = subprocess.run([prefix + "nm", elf], check=True, capture_output=True, text=True).stdout
        with open(raw, "rb") as f:
            code = f.read()
    symbols = {line.split()[2]: int(line.split()[0], 16) for line in names.splitlines() if len(line.split()) == 3}
    return code, symbols
