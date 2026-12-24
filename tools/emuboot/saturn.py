# SPDX-License-Identifier: MPL-2.0
"""The Saturn boot check: the built image runs tools/saturnrun's suites on Beetle Saturn and on Yaba Sanshiro. `self-test` boots the test disc and no disc; `play` boots
discs that behave like a running program, one of which calls the BIOS's screen and is started again from it. The suites judge themselves (Trace.checks), so there is no result-block probe and no golden frame."""
from __future__ import annotations

import os
import tomllib
from typing import List, Tuple

from saturnrun import host, suites

from . import generic, provision
from .runner import Item
from .trace import Check, Trace

CORES = {"beetle_saturn": "beetle", "yabasanshiro": "yaba"}    # pin name: saturnrun's name
IMAGE = "saturn.bin"
SUITES = {"self-test": lambda bios, core: suites.self_test(bios, core=core), "play": lambda bios, core: suites.play_suite(bios, core)}


def _run(pin: str, bios: bytes, suite) -> Trace:
    try:
        return Trace(pin, checks=[Check(c.name, c.ok, c.detail, c.na) for c in suite(bios, CORES[pin])])
    except (host.HostError, provision.ProvisionError, OSError) as e:
        return Trace(pin, crashed=str(e).splitlines()[0][:200])


def items(root: str) -> Tuple[List[Item], List[str]]:
    if generic.is_planned(root, "saturn"):
        return [], ["SKIPPED: saturn is planned: no image yet"]
    with open(os.path.join(root, "saturn", "bios.toml"), "rb") as f:
        images = [i["file"] for i in tomllib.load(f).get("image", [])]
    path = os.path.join(root, "saturn", "prebuilt", IMAGE)
    if IMAGE not in images or not os.path.isfile(path):
        return [], ["SKIPPED: saturn has no %s in prebuilt/" % IMAGE]
    with open(path, "rb") as f:
        bios = f.read()
    return [Item("%s saturn %s" % (pin, case), pin, IMAGE, case, (lambda tmp, p=pin, s=suite: _run(p, bios, s)), None, 0, 0)
            for pin in CORES for case, suite in SUITES.items()], []
