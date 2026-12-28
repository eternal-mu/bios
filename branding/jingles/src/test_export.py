# SPDX-License-Identifier: MPL-2.0
"""The chip exporter: every note's pitch error in cents (worked out here from each chip's own formula), order and length, and the shared write stream.

  python3 -m unittest discover -s branding/jingles/src -p 'test_export.py'"""
import math, os, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import export
import synth  # noqa: E402
import score  # noqa: E402

LIMIT = 30                                                              # cents
FALLING, CLIMBING = ["B5", "A5", "F#5", "E5", "D5"], ["E3", "F#3", "A3", "B3", "D4"]
CPU_2A03, TIA_CLK = 1789772.5, 3579545 / 114
TIA_DIV = {4: 2, 12: 6, 6: 31}


def hz_of(chip, tone):
    """The frequency a tone's register values give, from the chip's formula."""
    r = tone.regs
    if chip == "2a03":
        return CPU_2A03 / (16 * (r["period"] + 1))
    return TIA_CLK / ((r["audf"] + 1) * TIA_DIV[r["audc"]])


ENDS = {"2a03": 85, "tia": 90}
VOICES = {"2a03": ("sq1", "sq2"), "tia": ("sq1", "sq2")}


def err(a, b):
    return abs(1200 * math.log2(a / b))


class Tones(unittest.TestCase):
    def setUp(self):
        self.score = score.load("converge")

    def each(self):
        for chip in ENDS:
            yield chip, export.tones(chip, self.score, ENDS[chip])

    def test_every_note_is_in_tune(self):
        for chip, tones in self.each():
            self.assertGreaterEqual(len(tones), 10, chip)
            self.assertEqual({t.voice for t in tones}, set(VOICES[chip]), chip)
            for t in tones:
                if t.voice == "noise":
                    continue
                self.assertLess(err(hz_of(chip, t), score.hz(t.pitch)), LIMIT, "%s %s %s" % (chip, t.voice, t.pitch))
                self.assertLess(err(t.hz, score.hz(t.pitch)), LIMIT)

    def test_lines_are_kept_in_order_on_the_animation_beats(self):
        for chip, tones in self.each():
            by = {v: [t for t in tones if t.voice == v] for v in VOICES[chip]}
            self.assertEqual([t.pitch for t in by["sq1"]], FALLING, chip)
            self.assertEqual([t.pitch for t in by["sq2"]], CLIMBING, chip)
            for v in ("sq1", "sq2"):
                self.assertEqual([t.frame for t in by[v]], [0, 5, 10, 14, 36], chip)

    def test_a_note_ends_before_the_next_and_none_after_the_end(self):
        for chip, tones in self.each():
            for v in VOICES[chip]:
                line = [t for t in tones if t.voice == v]
                for a, b in zip(line, line[1:]):
                    self.assertLessEqual(a.frame + a.frames, b.frame, chip)
                self.assertTrue(all(t.frames > 0 and t.frame + t.frames <= ENDS[chip] for t in line), chip)
            last = [t for t in tones if t.voice == "sq1"][-1]
            self.assertEqual(last.frame + last.frames, ENDS[chip], "%s: the last note holds to the hand-off and fades inside it" % chip)


class Stream(unittest.TestCase):
    def test_round_trip(self):
        writes = [(0, 0x15, 4), (0, 0x19, 9), (5, 0x17, 3), (36, 0x1A, 0)]
        data = export.stream(writes)
        self.assertEqual(data, bytes((0x80, 0x15, 4, 0x19, 9, 0x85, 0x17, 3, 0xA4, 0x1A, 0, 0xFF)))
        self.assertEqual(export.unstream(data), writes)

    def test_rejects_what_the_player_cannot_read(self):
        for bad in ([(127, 1, 1)], [(0, 0x80, 1)], [(3, 1, 1), (2, 1, 1)]):
            with self.assertRaises(ValueError):
                export.stream(bad)


class Tia(unittest.TestCase):
    def setUp(self):
        self.writes = export.tia_writes(score.load("converge"), 90)

    def test_the_last_frame_leaves_every_sound_register_zero(self):
        last = dict((r, v) for _, r, v in self.writes)
        self.assertEqual(last, {r: 0 for r in range(0x15, 0x1B)})
        self.assertEqual(max(f for f, _, _ in self.writes), 89)

    def test_fits_one_page(self):
        self.assertTrue(8 < len(export.stream(self.writes)) <= 256)

    def test_volume_decays_and_ends_silent_inside_the_hold(self):
        for reg in (0x19, 0x1A):
            vols = [(f, v) for f, r, v in self.writes if r == reg]
            self.assertEqual(vols[0][0], 0)
            self.assertEqual(vols[-1][1], 0)
            self.assertLess(vols[-1][0], 90)
            self.assertTrue(all(0 <= v <= 15 for _, v in vols))
            tail = [v for f, v in vols if f >= 36]
            self.assertEqual(tail, sorted(tail, reverse=True))


class Cli(unittest.TestCase):
    def test_runs_isolated_and_without_numpy(self):
        code = "import sys; sys.path.insert(0, sys.argv[1]); import export; sys.exit('numpy' in sys.modules or not export.tones('tia', export.load('converge'), 90))"
        self.assertEqual(subprocess.run([sys.executable, "-I", "-c", code, HERE]).returncode, 0)

    def test_writes_each_include(self):
        for kind, word in (("fds", "JT_FRAMES"), ("a7800", "JingleData")):
            with tempfile.TemporaryDirectory() as d:
                out = os.path.join(d, "jingle_data.inc")
                subprocess.run([sys.executable, "-I", os.path.join(HERE, "export.py"), kind, out], check=True)
                with open(out) as f:
                    self.assertIn(word, f.read())

def c_values(text, name):
    body = text.split(" %s[" % name)[1].split("= {")[1].split("};")[0]
    return [int(v, 0) for v in body.replace("\n", " ").split(",") if v.strip()]


class Saturn(unittest.TestCase):
    """The SCSP plays the modern score on one short wave a note, the envelopes as a level a frame."""

    @classmethod
    def setUpClass(cls):
        cls.text = export.INCLUDES["saturn"]()
        cls.notes = [e for e in export.load("converge")["modern"]]

    def define(self, name):
        return int(self.text.split("#define %s " % name)[1].split("\n")[0].rstrip("u"))

    def test_every_note_is_in_tune_and_starts_on_its_beat(self):
        n = self.define("JINGLE_WAVE")
        regs = c_values(self.text, "jingle_pitch")
        self.assertEqual(len(regs), len(self.notes))
        for look, fps in (("ntsc", 60), ("pal", 50)):
            starts = c_values(self.text, "jingle_start_" + look)
            for e, reg, start in zip(self.notes, regs, starts):
                octave = reg >> 11 & 15
                f = 44100 * 2 ** (octave - 16 if octave > 7 else octave) * (1024 + (reg & 1023)) / 1024 / n
                self.assertLess(abs(1200 * math.log2(f / score.hz(e["pitch"], e.get("cents", 0)))), 2, e["pitch"])
                self.assertLessEqual(abs(start / fps - score.at(e["start"], synth.BEATS)), 0.5 / fps + 1e-9)

    def test_levels_rise_from_silence_and_end_in_it(self):
        for look, fps in (("ntsc", 60), ("pal", 50)):
            frames = self.define("JINGLE_FRAMES_" + look.upper())
            table = c_values(self.text, "jingle_tl_" + look)
            self.assertEqual(frames, round(export.SAMPLE_SECONDS * fps))
            self.assertEqual(len(table), frames * len(self.notes))
            for i, start in enumerate(c_values(self.text, "jingle_start_" + look)):
                line = table[i::len(self.notes)]        # attenuation: 0.375 dB a step, 255 silent
                self.assertEqual(set(line[:start]) - {255}, set())
                self.assertLess(min(line[start:]), 100)
                self.assertGreater(line[-1], 100)

    def test_the_wave_loops(self):
        wave = c_values(self.text, "jingle_wave")
        self.assertEqual(len(wave), self.define("JINGLE_WAVE") + 1)
        self.assertEqual((wave[0], wave[-1]), (0, 0))
        self.assertGreater(max(wave), 25000)
        self.assertLessEqual(max(map(abs, wave)), 32767)


class Includes(unittest.TestCase):
    def test_every_include_opens_in_its_own_assembler_or_compiler_comment_syntax(self):
        want = {"fds": ";", "a7800": ";", "ps1": "/*", "saturn": "/*", "ym2610": "/*", "coleco": "/*"}
        self.assertEqual(set(want), set(export.INCLUDES))
        for chip, mark in want.items():
            lines = export.INCLUDES[chip]().split("\n")[:2]
            self.assertTrue(all(line.startswith(mark) for line in lines), "%s: %r" % (chip, lines))


class Coleco(unittest.TestCase):
    """The SN76489 plays the two lines and the late A, written straight to the chip: a stream of its own bytes, with waits between them."""

    END = export.COLECO_END

    @classmethod
    def setUpClass(cls):
        cls.text = export.INCLUDES["coleco"]()
        cls.streams = {}
        for name in ("sn_lines", "sn_late"):
            body = cls.text.split(".macro %s\n" % name)[1].split(".endm")[0]
            cls.streams[name] = [int(v, 16) for row in body.split("\n") if ".byte" in row for v in row.split(".byte")[1].split(",")]

    @staticmethod
    def writes(data):
        """[(frame, byte)]: a byte under $40 or from $80 up is the chip's; $40+n waits n frames, $40 alone ends."""
        out, frame = [], 0
        for i, b in enumerate(data):
            if b == 0x40:
                assert i == len(data) - 1, "bytes after the end"
                return out
            if 0x40 < b < 0x80:
                frame += b - 0x40
            else:
                out.append((frame, b))
        raise AssertionError("no end")

    def states(self, data):
        """(periods, attenuations) of the three tone channels after each frame."""
        periods, atts, latched = [None] * 3, [15] * 3, None
        by_frame = {}
        for frame, b in self.writes(data):
            by_frame.setdefault(frame, []).append(b)
        for frame in range(128):
            for b in by_frame.get(frame, []):
                if b >= 0x80:
                    ch, latched = b >> 5 & 3, None
                    if b & 0x10:
                        atts[ch] = b & 15
                    else:
                        latched = ch
                        periods[ch] = b & 15
                else:
                    self.assertIsNotNone(latched, "a data byte with no tone latched")
                    periods[latched] = periods[latched] & 15 | b << 4
            yield list(periods), list(atts)

    def test_it_fits_the_gaps_of_the_bios(self):
        self.assertLessEqual(len(self.streams["sn_lines"]), 76)
        self.assertLessEqual(len(self.streams["sn_late"]), 29)

    def test_every_note_sounds_in_tune_from_its_beat_and_all_end_silent(self):
        states = {name: list(self.states(data)) for name, data in self.streams.items()}
        tones = export.tones("sn76489", export.load("converge"), self.END)
        self.assertEqual(sorted({t.voice for t in tones}), ["sq1", "sq2", "sq3"])
        for t in tones:
            periods, atts = states["sn_late" if t.voice == "sq3" else "sn_lines"][t.frame]
            ch = ("sq1", "sq2", "sq3").index(t.voice)
            self.assertLess(abs(1200 * math.log2(3579545 / (32 * periods[ch]) / score.hz(t.pitch))), 14, t.pitch)
            self.assertLess(atts[ch], 15, t.pitch)
        for name, frames in states.items():
            self.assertEqual(frames[self.END - 1][1], [15, 15, 15], name)
        self.assertLess(max(f for data in self.streams.values() for f, _ in self.writes(data)), self.END)


class NeoGeo(unittest.TestCase):
    """The YM2610 plays the retro score through sm1: the squares (and the noise) on the SSG, the two FM events on two FM channels, as a stream of
    register writes a frame of the chip's first port."""

    END = export.NEO_END

    @classmethod
    def setUpClass(cls):
        cls.text = export.INCLUDES["ym2610"]()
        data = [int(v, 16) for row in cls.text.split("\njingle_stream:\n")[1].split("\n") if ".byte" in row for v in row.split(".byte")[1].split(",")]
        cls.data, cls.frames, frame, i = data, [], [], 0
        while data[i] != 0xFE:
            if data[i] == 0xFF:
                cls.frames.append(frame)
                frame, i = [], i + 1
            else:
                frame.append((data[i], data[i + 1]))
                i += 2
        cls.length = i + 1

    def registers(self):
        """The chip's registers after each frame."""
        regs = {}
        for frame in self.frames:
            keys = []
            for reg, value in frame:
                regs[reg] = value
                if reg == 0x28:
                    keys.append(value)
            yield dict(regs), keys

    def test_the_stream_is_one_block_of_a_frame_a_tick_then_the_restore(self):
        self.assertEqual(self.length, len(self.data))
        self.assertEqual(len(self.frames), self.END + 1)
        self.assertLess(len(self.data), 2048)
        self.assertTrue(all(reg < 0xFE for frame in self.frames for reg, _ in frame))

    def test_every_note_sounds_in_tune_from_its_beat(self):
        states = list(self.registers())
        tones = export.tones("ym2610", export.load("converge"), self.END)
        self.assertEqual(sorted({t.voice for t in tones if t.voice != "noise"}), ["fm1", "fm2", "sq1", "sq2", "sq3"])
        for t in tones:
            if t.voice == "noise":
                continue
            regs, keys = states[t.frame]
            want = score.hz(t.pitch)
            if t.voice.startswith("sq"):
                c = ("sq1", "sq2", "sq3").index(t.voice)
                got = 8000000 / (64 * (regs[2 * c] | regs[2 * c + 1] << 8))
                self.assertGreater(regs[8 + c], 0, t.pitch)
                self.assertFalse(regs[7] >> c & 1, "tone off under %s" % t.pitch)
            else:
                ch = 1 + ("fm1", "fm2").index(t.voice)
                word = regs[0xA4 + ch] << 8 | regs[0xA0 + ch]
                got = (word & 0x7FF) * 2 ** ((word >> 11) - 1) * 8000000 / 144 / 2 ** 20
                self.assertIn(0xF0 | ch, keys, t.pitch)
                self.assertLess(regs[0x48 + ch], 80, "carrier silent as %s strikes" % t.pitch)
            self.assertLess(abs(1200 * math.log2(got / want)), 12, "%s %s" % (t.voice, t.pitch))

    def test_the_noise_shares_the_third_square_and_leaves_before_its_note(self):
        states = [regs for regs, _ in self.registers()]
        noise = [f for f, regs in enumerate(states[:self.END]) if not regs.get(7, 0x3F) >> 5 & 1]
        self.assertEqual(noise[0], 0)
        third = next(t for t in export.tones("ym2610", export.load("converge"), self.END) if t.voice == "sq3")
        self.assertLess(noise[-1], third.frame)

    def test_the_restore_writes_each_frequency_high_byte_right_before_its_low_byte(self):
        """The chip takes the pair when the low byte is written, and only with a high byte latched since the last pair."""
        order = [reg for reg, _ in self.frames[-1]]
        for ch in (1, 2):
            self.assertEqual(order.index(0xA0 + ch), order.index(0xA4 + ch) + 1)

    def test_it_ends_silent_and_puts_the_registers_back(self):
        states = [regs for regs, _ in self.registers()]
        last, after = states[self.END - 1], states[self.END]
        self.assertEqual([last.get(8 + c, 0) for c in range(3)], [0, 0, 0])
        self.assertEqual((last.get(0x49), last.get(0x4A)), (127, 127))
        for reg, value in after.items():
            want = {0x07: 0x3F, 0x27: 0x30, 0x28: value if value < 7 else None, 0xB5: 0xC0, 0xB6: 0xC0}.get(reg)
            if reg in (0x41, 0x42, 0x45, 0x46, 0x49, 0x4A, 0x4D, 0x4E):
                want = 127
            if reg in (0x81, 0x82, 0x85, 0x86, 0x89, 0x8A, 0x8D, 0x8E):
                want = 0xFF
            self.assertEqual(value, 0 if want is None else want, hex(reg))


if __name__ == "__main__":
    unittest.main()
