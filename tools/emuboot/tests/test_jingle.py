# SPDX-License-Identifier: MPL-2.0
"""The notes each system's recording is checked for come from the score, both lines at least, and the recording checks sit in the matrix."""
import tempfile
import unittest
from unittest import mock

from emuboot import generic, jingle, runner, sound


class Notes(unittest.TestCase):
    def test_every_system_is_checked_for_both_lines_and_silence_at_hand_off(self):
        for bios in ("fds", "a7800", "ps1"):
            self.assertIn(bios, jingle.SYSTEMS)
        for bios in jingle.SYSTEMS:
            notes = jingle.expected(bios, 60.0)
            for voice, line in (("sq1", "B5 A5 F#5 E5 D5"), ("sq2", "E3 F#3 A3 B3 D4")):
                self.assertEqual([n[0] for n in notes if n[0].startswith(voice)], ["%s %s" % (voice, p) for p in line.split()], bios)
            self.assertAlmostEqual(dict((n[0], n[1]) for n in notes)["sq1 D5"], 36 / 60)
            self.assertGreater(jingle.quiet_from(bios, 60.0), max(n[1] for n in notes), bios)

    def test_the_fds_recording_check_is_in_its_matrix(self):
        items, _ = runner.generic_items(runner.root_dir(), "fds")
        self.assertEqual([i.emu for i in items if i.case == "jingle"], ["fceumm", "arq_nes"])

    def test_the_neo_geo_recording_check_is_in_its_matrix_on_the_mvs_image_alone(self):
        entries = [{"file": "%s.bin" % s, "system": s, "region": "eu"} for s in ("mvs", "aes")]
        inputs = (entries, {e["file"]: b"" for e in entries}, {}, True)
        with mock.patch.object(runner, "neogeo_inputs", return_value=inputs), tempfile.TemporaryDirectory() as tmp:
            items = runner.neogeo_items(runner.root_dir(), tmp)
        self.assertEqual([i.label for i in items if i.case == "jingle"], ["geolith mvs.bin jingle"])

    def test_the_playstation_recording_checks_are_in_their_matrix(self):
        items, notes = sound.items(runner.root_dir(), "ps1")
        self.assertEqual(([i.label for i in items], notes), (["beetle_psx ps1 jingle", "pcsx_rearmed ps1 jingle"], []))
        self.assertEqual(runner.EMUS_FOR["ps1"], ["beetle_psx", "pcsx_rearmed"])

    def test_a_check_that_cannot_run_is_a_failure_not_a_pass(self):
        def broken():
            raise SystemExit("beetle: no hand-off")

        self.assertEqual(sound.run("beetle_psx", broken).crashed, "beetle: no hand-off")
        self.assertEqual([(c.id, c.ok) for c in sound.run("beetle_psx", lambda: [("na level", False, "quiet")]).checks], [("na level", False)])

    def test_only_the_scanline_position_is_left_out_of_the_saturn_comparison(self):
        from saturnrun import run_jingle
        def block(tvstat):
            data = bytearray(run_jingle.TVSTAT + 8)
            data[run_jingle.TVSTAT:run_jingle.TVSTAT + 4] = tvstat.to_bytes(4, "big")
            return bytes(data)
        self.assertEqual(run_jingle.phase_free(block(6)), run_jingle.phase_free(block(2)))       # in H-blank, or not
        for other in (10, 0, 3):                                                                 # V-blank, the field and PAL still count
            self.assertNotEqual(run_jingle.phase_free(block(other)), run_jingle.phase_free(block(2)), other)
        self.assertEqual(run_jingle.phase_free(b"\x04" + block(6), 1)[1:], run_jingle.phase_free(block(2)))

    def test_saturn_cycle_position_is_left_out_only_a_few_cycles_from_the_muted_run(self):
        from saturnrun import run_jingle
        def state(stamp, pc=b"\x02", slot=b"\x01"):
            return {"SH2-M/timestamp": stamp.to_bytes(4, "little", signed=True), "SH2-M/PC": pc, "SCSP/slot": slot}
        self.assertEqual(run_jingle.differing(state(-7), state(-13, b"\x04")), [])
        self.assertEqual(run_jingle.differing(state(-7), state(-600, b"\x04")), ["SH2-M/PC", "SH2-M/timestamp"])     # not the same place
        self.assertEqual(run_jingle.differing(state(-7), state(-13, slot=b"\x02")), ["SCSP/slot"])                  # the sound chip is never phase

    def test_coleco_records_the_cart_that_shows_the_title_screen(self):
        g = runner.GENERIC["coleco"]
        plans, why = generic.plan_for(runner.root_dir(), "coleco", g["cart"], g["cores"])
        self.assertIsNone(why)
        self.assertEqual([p.cart.rsplit("/", 1)[1] for p in jingle.plans(plans, "coleco")], ["coleco-calltest-title.rom"])

    def test_a_block_that_reads_handed_off_at_power_on_is_noise_until_it_changes(self):
        class Noisy:        # RAM holds $07 from power-on; the cart writes $01 on frame 100
            def __init__(self, *a, **k):
                self.n = 0

            def load(self, cart):
                pass

            def av_info(self):
                return 60.0, 44100

            def run(self, frames):
                self.n += frames

            def memory(self, *a):
                return b"\x01" if self.n >= 100 else b"\x07"

            def close(self):
                pass

        plan = mock.Mock(sysdir_files={}, core="x", options={}, cart="c", offset=0)
        plan.probe.size = 1
        plan.probe.handed_off = lambda block: block[0] >= 1
        with mock.patch.object(jingle, "Core", Noisy), mock.patch.object(jingle.provision, "ensure_core"), tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(jingle.record(plan, tmp)[4], 100)


if __name__ == "__main__":
    unittest.main()
