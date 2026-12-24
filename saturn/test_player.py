# SPDX-License-Identifier: MPL-2.0
"""The audio CD player on the emulated drive, heard through the core's audio output: the music discs are generated square tones. Pad buttons
are libretro's numbers. Skipped without the SH toolchain and a built Beetle Saturn core."""
import os
import struct
import unittest

import emutest
from emutest import DISC, L, build_disc, build_program, cores
from screentext import read_line

A, START, LEFT, RIGHT, B = 0, 3, 6, 7, 8
TONES = (220, 441, 882)           # one per track, in hertz
SECONDS = 8


def hear(m, frames=30):
    """(loudness, hertz) of the left channel over the next `frames` frames; 0, 0 for silence."""
    sound = m.listen(frames)
    left = struct.unpack("<%dh" % (len(sound) // 2), sound)[0::2]
    loud = max((abs(v) for v in left), default=0)
    if loud < 500:
        return 0, 0
    signs = [v > 0 for v in left if abs(v) > loud // 4]
    cycles = sum(1 for a, b in zip(signs, signs[1:]) if a != b) / 2
    return loud, round(cycles * 44100 / len(left))


class PlayerTest(emutest.Emulated):
    def music(self):
        return build_disc.audio_disc(self.tmp, "music", TONES, SECONDS)

    def assertTone(self, heard, hertz):
        self.assertGreater(heard[0], 500, "silence, %d Hz wanted" % hertz)
        self.assertLess(abs(heard[1] - hertz), hertz * 0.08, "%d Hz, not %d" % (heard[1], hertz))

    def test_a_music_disc_plays_pauses_skips_and_stops(self):
        def drive(m):
            heard = {}
            m.run(300)
            heard["screen"] = hear(m)
            m.press(START)
            heard["page"] = hear(m)
            m.press(A, 90)
            heard["play"] = hear(m)
            m.press(A)
            heard["pause"] = hear(m)
            m.press(A, 90)
            heard["resume"] = hear(m)
            m.press(RIGHT, 90)
            heard["next"] = hear(m)
            m.press(RIGHT, 90)
            heard["third"] = hear(m)
            m.press(LEFT, 90)
            heard["previous"] = hear(m)
            m.press(cores.CORES[self.core].pad_c)
            heard["stop"] = hear(m)
            m.press(A, 90)
            heard["again"] = hear(m)
            return heard

        h = self.session(drive, self.music())
        for silent in ("screen", "page", "pause", "stop"):
            self.assertEqual(h[silent], (0, 0), silent)
        for name, hertz in (("play", 220), ("resume", 220), ("next", 441), ("third", 882), ("previous", 441), ("again", 441)):
            with self.subTest(name):
                self.assertTone(h[name], hertz)

    def test_the_time_runs_while_it_plays_and_the_track_follows_the_disc(self):
        def lines(m):                       # the track and the time lines
            shot = m.picture()
            return read_line(shot, 64), read_line(shot, 80)

        def drive(m):
            m.run(300)
            m.press(START)
            m.press(A, 90)
            first = lines(m)
            m.run(150)
            later = lines(m)
            m.press(A)
            paused = lines(m)
            m.run(150)
            still = lines(m)
            m.press(A, 60)
            m.run(SECONDS * 60)             # over the end of the first track
            return first, later, paused, still, hear(m), lines(m)

        first, later, paused, still, heard, after = self.session(drive, self.music())
        self.assertEqual((first[0], later[0], after[0]), ("Track 01 of 03", "Track 01 of 03", "Track 02 of 03"))
        self.assertRegex(first[1], r"^00:0\d / 00:08$")
        self.assertGreater(later[1], first[1], "the time did not move")
        self.assertEqual(still, paused, "the time moved while paused")
        self.assertTone(heard, 441)

    def test_the_lines_stay_readable_while_the_disc_plays(self):
        """No frame shows a line half wiped or half drawn: the page does not flicker."""
        def drive(m):
            m.run(300)
            m.press(START)
            m.press(A, 90)
            shown = []
            for _ in range(90):                                   # over a change of the seconds
                shot = m.picture(1)
                shown.append((read_line(shot, 44), read_line(shot, 64), read_line(shot, 80), read_line(shot, 100)))
            return shown

        shown = self.session(drive, self.music())
        for frame, lines in enumerate(shown):
            disc, track, at, state = lines
            self.assertEqual((disc, track, state), ("Disc 00:24", "Track 01 of 03", "Playing"), "frame %d" % frame)
            self.assertRegex(at or "", r"^00:0\d / 00:08$", "frame %d" % frame)

    def test_the_page_shows_the_whole_discs_playing_time(self):
        def drive(m):
            m.run(300)
            m.press(START)
            return read_line(m.picture(), 44)

        self.assertEqual(self.session(drive, self.music()), "Disc 00:24")
        mixed = build_disc.audio_disc(self.tmp, "mixed", TONES[:1], SECONDS, data=DISC)     # the data track counts too
        self.assertRegex(self.session(drive, mixed), r"^Disc 00:(1[0-9]|2[0-9])$")

    def test_a_disc_of_music_then_data_is_played_and_not_started(self):
        cue = build_disc.audio_disc(self.tmp, "mixed", TONES[:1], SECONDS, data=DISC)

        def drive(m):
            m.run(400)
            stage = m.u32(L.RES + L.O_STAGE)
            m.press(START)
            m.press(A, 90)
            return stage, hear(m)

        stage, heard = self.session(drive, cue)
        self.assertEqual(stage, 0)
        self.assertTone(heard, 220)

    def test_a_game_disc_put_in_while_music_plays_starts_with_the_sound_off(self):
        self.needs_tray()
        playlist = self.playlist(self.music(), self.write_disc(self.disc, "game"))

        def drive(m):
            m.run(300)
            m.press(START)
            m.press(A, 90)
            before = hear(m)
            m.eject_disc(True)
            m.run(60)
            m.set_disc(1)
            m.eject_disc(False)
            m.run(600)
            snap = L.RES + L.O_SNAP + 4 * L.SNAP_INDEX["scsp_mvol"]
            return before, m.u32(L.RES + L.O_STAGE), m.u32(snap), hear(m)

        before, stage, mvol, after = self.session(drive, playlist)
        self.assertTone(before, 220)
        self.assertEqual((stage, mvol & 0x000F, after), (L.STAGE_READY, 0, (0, 0)))

    def test_a_program_that_calls_the_screen_leaves_no_sound_behind(self):
        self.needs_tray()
        cue = self.write_disc(build_program(self.tmp, self.disc, ["probe_start.S", "probe_sound.c"]), "tone")
        playlist = self.playlist(cue, self.music())

        def drive(m):
            m.run(250)
            program = hear(m)
            m.run(200)
            m.eject_disc(True)
            m.run(60)
            m.set_disc(1)
            m.eject_disc(False)
            m.run(300)
            m.press(START)
            m.press(A, 90)
            playing = hear(m)
            m.press(A)
            return program, playing, hear(m)

        program, playing, paused = self.session(drive, playlist)
        self.assertTone(program, 441)
        self.assertTone(playing, 220)
        self.assertEqual(paused, (0, 0))


class PlayerTestOnYaba(PlayerTest):
    core = "yaba"


if __name__ == "__main__":
    unittest.main()
