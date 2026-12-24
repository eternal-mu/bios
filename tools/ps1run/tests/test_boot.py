# SPDX-License-Identifier: MPL-2.0
"""The committed ps1/prebuilt image reaches the disc's program, and without a disc it can read shows its no-disc screen and waits for one.
check.sh ps1 holds prebuilt/ to the source. Runs where the pinned core is already built; it never builds one."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "ps1"))
import gen_boot
from emuboot import provision
from ps1run import cases_card as card
from ps1run import framework as fw
from ps1run import host, ps1run, suites

IMAGE = os.path.join(os.path.dirname(__file__), "..", "..", "..", "ps1", "prebuilt", "ps1.bin")
HAS_IO = os.path.isdir(os.path.join(os.path.dirname(IMAGE), "..", "src", "io"))
NO_IO = "the pads and memory card code is not in this image"


def built(core):
    pin, variable, _ = host.CORES[core]
    entry = provision.pins()[pin]
    return bool(os.environ.get(variable)) or os.path.isfile(os.path.join(provision.core_dir(pin, entry), os.path.basename(entry["artifact"])))


def image(test, core):
    if not built(core):
        test.skipTest("the pinned %s core is not built here (tools/ps1run/ps1run.py builds it)" % core)
    with open(IMAGE, "rb") as f:
        return f.read()


def message_ink(picture):
    """Light pixels in the rows of the message line (gen_boot's layout); the ground and a core's black borders are dark."""
    width, height, px = picture
    lay = gen_boot.layout(240)
    top, end = (row * height // 240 for row in (lay["message_y"], lay["message_y"] + 8))
    return sum(px[4 * i + 1] > 0x60 for i in range(top * width, end * width))


class Boots(unittest.TestCase):
    def check(self, core):
        bios = image(self, core)
        report = fw.self_test(bios, ps1run.cells(core, "all"), suites.select(["handoff"], "program is running"))
        self.assertEqual((report.total, report.failed), (3, 0), fw.format_report(report))

    def test_beetle_reaches_the_program_in_every_region(self):
        self.check("beetle")

    def test_rearmed_reaches_the_program_in_every_region(self):
        self.check("rearmed")


class Calls(unittest.TestCase):
    """Calls the suites once showed wrong."""
    FIXED = (("calls", "A0:25 toupper"), ("calls", "A0:26 tolower"), ("calls", "A0:4A GPU_cwp"), ("calls", "A0:4C gpu_abort_dma"),
             ("card", "undelete brings it back"), ("cdfiles", "CdGetLbn"))

    def fixed(self, core):
        bios = image(self, core)
        for suite, name in self.FIXED:
            with self.subTest(check=name):
                if suite == "card" and not HAS_IO:
                    self.skipTest(NO_IO)
                report = fw.self_test(bios, ps1run.cells(core, "na"), suites.select([suite], name))
                self.assertEqual((report.total, report.failed), (1, 0), fw.format_report(report))

    def test_beetle(self):
        self.fixed("beetle")

    def test_rearmed(self):
        self.fixed("rearmed")


@unittest.skipUnless(HAS_IO, NO_IO)
class Pads(unittest.TestCase):
    def test_a_frame_boundary_inside_a_transfer_does_not_fail_the_pads(self):
        """On Beetle Europe the second pad is still being read when a frame ends."""
        bios = image(self, "beetle")
        report = fw.self_test(bios, ps1run.cells("beetle", "eu"), suites.select(["pads"], "StartPAD2 reads"))
        self.assertEqual((report.total, report.failed), (1, 0), fw.format_report(report))


@unittest.skipUnless(HAS_IO, NO_IO)
class UndeleteRefuses(unittest.TestCase):
    """undelete (B0:46) writes the card's directory: what it cannot restore whole it must leave alone."""
    def refused(self, prepare):
        def fn(c):
            card.start(c)
            name = card.file_name(c)
            self.assertNotEqual(card.create(c, name, 2), card.FAIL)
            self.assertEqual(card.call(c, 0xb0, 0x45, card.path(c, name)), 1)
            asked = prepare(c, name)
            before = c.m.card()
            got = card.call(c, 0xb0, 0x46, card.path(c, asked))
            c.expect(got == 0, got)
            c.expect(c.m.card() == before)

        for core in ("beetle", "rearmed"):
            with self.subTest(core=core):
                bios = image(self, core)
                report = fw.self_test(bios, ps1run.cells(core, "na"), [fw.Case("card", "undelete refuses", fn)])
                self.assertEqual((report.total, report.failed), (1, 0), fw.format_report(report))

    def test_no_such_file(self):
        self.refused(lambda c, name: b"BESLUS-NOTHING")

    def test_a_file_of_that_name_is_there_again(self):
        def again(c, name):
            self.assertNotEqual(card.create(c, name), card.FAIL)
            return name
        self.refused(again)

    def test_a_block_of_the_deleted_file_is_in_use(self):
        def reuse(c, name):
            image_of = bytearray(c.m.card())
            second = next(e[0] for e in card.entries(bytes(image_of)) if e[1] == 0xa3)
            at = second * card.FRAME
            image_of[at:at + 4] = (0x51).to_bytes(4, "little")
            image_of[at + 10:at + 17] = b"BESLUS\0"
            image_of[at + 127] = card.checksum(bytes(image_of[at:at + card.FRAME]))
            c.m.put_card(bytes(image_of))
            card.start(c)                                                  # _bu_init reads the directory again
            return name
        self.refused(reuse)


class NoDisc(unittest.TestCase):
    def message(self, core, media):
        def fn(c):
            c.m.run(600)
            ink = message_ink(c.m.picture())
            c.expect(ink > 100, ink)

        bios = image(self, core)
        report = fw.self_test(bios, ps1run.cells(core, "na"), [fw.Case("nodisc", "the message is shown", fn, boot=media)])
        self.assertEqual((report.total, report.failed), (1, 0), fw.format_report(report))

    def later(self, core):
        bios = image(self, core)
        report = fw.self_test(bios, ps1run.cells(core, "all"), suites.select(["nodisc"], "a disc put in later boots"))
        self.assertEqual((report.total, report.failed), (6, 0), fw.format_report(report))

    def test_beetle_says_so_with_the_lid_open(self):
        self.message("beetle", "tray")

    def test_beetle_says_so_for_an_unreadable_disc(self):
        self.message("beetle", "bad")

    def test_rearmed_says_so_with_the_lid_open(self):
        self.message("rearmed", "tray")

    def test_rearmed_says_so_for_an_unreadable_disc(self):
        self.message("rearmed", "bad")

    def test_beetle_boots_a_disc_put_in_later(self):
        self.later("beetle")

    def test_rearmed_boots_a_disc_put_in_later(self):
        self.later("rearmed")


if __name__ == "__main__":
    unittest.main()
