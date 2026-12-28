# SPDX-License-Identifier: MPL-2.0
"""The BIOS's own screen: with the lid open or a disc that cannot be read, and the disc put in afterwards. These start at power on."""
from __future__ import annotations

from emuboot import picture

from . import framework as fw
from .host import layout

CASES, case = fw.collector()

BOOT_FRAMES = 1800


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


def brand_picture(c):
    """With the lid open: the modern startup's finished picture and the line under it, as emuboot/picture.py places them."""
    c.m.run(picture.MODERN["ps1"].frame)
    seen = picture.check_modern(c.m.picture(), picture.MODERN["ps1"])
    c.note = seen.detail
    c.expect(seen.ok)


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

    case("nodisc", "%s: its own screen by frame 600" % what, boot=media)(shown)
    case("nodisc", "%s: the screen stays up" % what, boot=media)(stays)
    # nothing promises that the disc put in after an unreadable one boots, so only our own image is held to it
    case("nodisc", "%s: a disc put in later boots" % what, boot=media)(fw.ours_only(later) if media == "bad" else later)


_screen("tray")
_screen("bad")
case("nodisc", "lid open: the brand's picture and the line under it, nothing else", boot="tray")(fw.ours_only(brand_picture))
