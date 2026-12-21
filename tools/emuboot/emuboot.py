#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
import os
import sys

_tools = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_self = os.path.dirname(os.path.abspath(__file__))
sys.path[:] = [_tools] + [p for p in sys.path if os.path.abspath(p or ".") not in (_self, _tools)]

from emuboot.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
