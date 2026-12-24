# SPDX-License-Identifier: MPL-2.0
"""The BIOS's own screen: with the lid open or a disc that cannot be read, and the disc put in afterwards. These start at power on."""
from __future__ import annotations

from . import framework as fw
from .host import layout

CASES, case = fw.collector()

BOOT_FRAMES = 1800
NO_SCREEN = (("beetle", "eu"),)     # the known fault in ps1/README.md: the screen is not judged here


def pictured(c) -> bool:
    """The last frame is not one flat colour."""
    _, _, px = c.m.picture()
    return len(px) >= 8 and px != px[:4] * (len(px) // 4)


def started(c) -> bool:
    return c.m.u32(layout.RESULT) == layout.MAGIC


def boots(c) -> bool:
    for _ in range(BOOT_FRAMES):
        c.m.run(1)
        if started(c):
            return True
    return False


def _screen(media):
    what = "lid open" if media == "tray" else "unreadable disc"

    def shown(c):
        c.m.run(600)
        c.expect(pictured(c))
        c.expect(not started(c))

    def stays(c):
        c.m.run(900)
        c.expect(pictured(c))
        c.expect(not started(c))

    def later(c):
        c.m.run(600)
        c.expect(not started(c))
        if media == "bad":                                                  # with "tray" the lid has been open all along
            c.m.set_tray(True)
            c.m.run(30)
            c.m.select_disc(0)
        c.m.set_tray(False)
        c.expect(boots(c))

    case("nodisc", "%s: its own screen by frame 600" % what, boot=media, not_in=NO_SCREEN)(shown)
    case("nodisc", "%s: the screen stays up" % what, boot=media, not_in=NO_SCREEN)(stays)
    # nothing promises that the disc put in after an unreadable one boots, so only our own image is held to it
    case("nodisc", "%s: a disc put in later boots" % what, boot=media)(fw.ours_only(later) if media == "bad" else later)


_screen("tray")
_screen("bad")
