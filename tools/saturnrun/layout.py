# SPDX-License-Identifier: MPL-2.0
"""The test disc's layout module (testcarts/saturn/layout.py), loaded by path so the runner and the disc program share one definition."""
from __future__ import annotations

import importlib.util
import os

HERE = os.path.dirname(os.path.abspath(__file__))
CARTS = os.path.normpath(os.path.join(HERE, "..", "..", "testcarts", "saturn"))
_spec = importlib.util.spec_from_file_location("saturn_disc_layout", os.path.join(CARTS, "layout.py"))
L = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(L)


def disc_dir() -> str:
    """Where the built test disc is: $SATURN_DISC_DIR, else testcarts/saturn/prebuilt (build.sh)."""
    return os.environ.get("SATURN_DISC_DIR") or os.path.join(CARTS, "prebuilt")
