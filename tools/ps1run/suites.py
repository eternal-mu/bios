# SPDX-License-Identifier: MPL-2.0
"""Every check, by suite. The lists are fixed: what a run reports on never depends on what the image under test does."""
from __future__ import annotations

from typing import List, Sequence

from . import cases_card, cases_card_events, cases_cd, cases_cd_events, cases_cd_files, cases_kernel, cases_libc, cases_nodisc, cases_pads, cases_pads_setup, cases_patches, cases_r4_boot, cases_r4_entries, cases_r4_exec, cases_r4_files, cases_r4_kernel, cases_r4_lid, cases_r4_strings, cases_r4_terminal, cases_r7, cases_state, cases_system

MODULES = (cases_state, cases_libc, cases_system, cases_kernel, cases_card, cases_card_events, cases_pads, cases_pads_setup, cases_cd, cases_cd_events, cases_cd_files, cases_nodisc, cases_r4_strings, cases_r4_terminal, cases_r4_files, cases_r4_kernel, cases_r4_lid, cases_r4_boot, cases_r4_exec, cases_r4_entries, cases_patches, cases_r7)
CASES = [c for m in MODULES for c in m.CASES]
SUITES = ("handoff", "state", "calls", "events", "threads", "card", "pads", "cdfiles", "exceptions", "nodisc", "patches")


def select(suites: Sequence[str] = SUITES, only: str = "") -> List:
    return [c for c in CASES if c.suite in suites and only.lower() in c.key.lower()]


def covered_calls():
    return {entry for c in CASES for entry in c.covers}
