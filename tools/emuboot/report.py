# SPDX-License-Identifier: MPL-2.0
"""The report shape the BIOS runners share: one PASS/FAIL line per check, `differs:` lines naming what differs."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List


@dataclass
class Check:
    name: str
    ok: bool
    detail: str = ""
    differs: List[str] = field(default_factory=list)


def format_results(checks: List[Check], values: bool = False) -> str:
    """The runners' text shape: PASS/FAIL per check, `differs:` lines naming what differs, a `note:` for the detail, then the totals."""
    lines = []
    for c in checks:
        lines.append("%s %s" % ("PASS" if c.ok else "FAIL", c.name))
        if c.detail:
            lines.append("    note: " + c.detail)
        for d in c.differs:
            lines.append("    differs: " + d)
    lines.append("%d checks, %d failed" % (len(checks), sum(1 for c in checks if not c.ok)))
    return "\n".join(lines)
