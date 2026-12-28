#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
"""converge.json in, one chip's data out, at build time (the result is never committed, like the boot pictures).

  python3 -I branding/jingles/src/export.py <fds|a7800|ps1|saturn|ym2610|coleco> <out include>

Times are frames of 1/60 s from the animation's first record. A startup passes `end`, the frame its picture hands off on: a line's last note holds until
then and fades inside it. Pitches and levels are quantized to what each chip can do (`tones`); render.py's rules are reused through score.py.

Chips with a hardware envelope (2A03) get small note tables. Chips without one (TIA) get the shared write stream, which an 8-bit player
of a few dozen bytes walks once a frame: `$80|frame`, then (register, value) pairs for that frame, the next frame marker, ..., `$FF`.
"""
import math, os, sys
from collections import namedtuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from score import SN_CLK, at, fm_fnum, hz, load, sn_period, ssg_period, YM_CLK  # noqa: E402

RATE = 60                       # frames a second of the retro animation
CPU_2A03 = 1789772.5            # NTSC Famicom: pulse f = clk / (16 (t+1))
TIA_CLK = 3579545 / 114         # NTSC: f = clk / ((AUDF+1) * divider of AUDC)
TIA_TONES = {4: 2, 12: 6, 6: 31}  # AUDC: the two pure square tones and the /31 one

Note = namedtuple("Note", "voice pitch frame frames level decay")
Tone = namedtuple("Tone", "voice pitch frame frames level decay hz regs")

# The lines of the score each chip keeps, the falling (sq1) and the climbing (sq2) always. What is left out: on the 2A03 the noise and the late A (no room in
# the FDS image once every path of the player costs what the frame wait needs); the TIA has two channels.
VOICES = {"2a03": ("sq1", "sq2"), "tia": ("sq1", "sq2"), "ym2610": ("sq1", "sq2", "sq3", "fm1", "fm2"),
          "sn76489": ("sq1", "sq2", "sq3")}
SN_CHANNELS = ("sq1", "sq2", "sq3")


def notes(score, voices, end):
    """The retro events of these voices as frames: a note ends at its length, the voice's next note or `end`, whichever comes first."""
    out = []
    for v in voices:
        line = sorted((round(at(e["start"], "retro") * RATE), e) for e in score["retro"] if e["voice"] == v)
        for i, (frame, e) in enumerate(line):
            stop = min(frame + round(e["len"] * RATE), line[i + 1][0] if i + 1 < len(line) else end, end)
            if stop > frame:
                out.append(Note(v, e["pitch"], frame, stop - frame, e["level"], e.get("decay", 4)))
    return out


def cents(actual, want):
    return 1200 * math.log2(actual / want)


def _quantize(chip, voice, f):
    """(the frequency the chip plays for f, the register values that play it)."""
    if chip == "2a03":
        t = round(CPU_2A03 / (16 * f)) - 1
        if not 8 <= t <= 0x7FF:
            raise ValueError("%.1f Hz is outside the 2A03 range" % f)
        return CPU_2A03 / (16 * (t + 1)), {"period": t}
    if chip == "tia":
        got = min(((abs(cents(TIA_CLK / ((a + 1) * d), f)), c, a) for c, d in TIA_TONES.items() for a in range(32)), key=lambda x: x[0])
        return TIA_CLK / ((got[2] + 1) * TIA_TONES[got[1]]), {"audc": got[1], "audf": got[2]}
    if chip == "ym2610":
        if voice.startswith("fm"):
            fnum, block = fm_fnum(f)
            return fnum * 2 ** (block - 1) * YM_CLK / 144 / 2 ** 20, {"fnum": fnum, "block": block}
        tp = ssg_period(f)
        return YM_CLK / (64 * tp), {"period": tp}
    if chip == "sn76489":
        n = sn_period(f)
        return SN_CLK / (32 * n), {"period": n}
    raise ValueError("unknown chip %r" % chip)


def tones(chip, score, end):
    """The notes `chip` plays, each with the frequency it really gets and its register values (noise: none)."""
    out = []
    for n in notes(score, VOICES[chip], end):
        f, regs = (None, {}) if n.voice == "noise" else _quantize(chip, n.voice, hz(n.pitch))
        out.append(Tone(*n, hz=f, regs=regs))
    return out


# --- the shared write stream -------------------------------------------------------------------------------------

def stream(writes):
    out, last = bytearray(), -1
    for frame, reg, value in writes:
        if not (last <= frame <= 126 and 0 <= reg <= 127 and 0 <= value <= 255):
            raise ValueError("the player cannot read the write (%d, %d, %d)" % (frame, reg, value))
        if frame != last:
            out.append(0x80 | frame)
            last = frame
        out += bytes((reg, value))
    return bytes(out) + b"\xff"


def unstream(data):
    out, i, frame = [], 0, None
    while data[i] != 0xFF:
        if data[i] & 0x80:
            frame, i = data[i] & 0x7F, i + 1
        else:
            out.append((frame, data[i], data[i + 1]))
            i += 2
    return out


def decayed(t, frame, end, peak, fade=8):
    """A software envelope's volume at `frame`: 2 dB down every `decay` frames, and to 0 over the last `fade` frames before `end`."""
    v = peak * t.level * 10 ** (-2 * ((frame - t.frame) // t.decay) / 20)
    return round(v * min(1.0, (end - 1 - frame) / fade))


# --- TIA (Atari 7800) --------------------------------------------------------------------------------------------

TIA_PEAK = 6                    # of 15, per channel: two channels add up, about as loud as the other systems
TIA_REGS = {"sq1": (0x15, 0x17, 0x19), "sq2": (0x16, 0x18, 0x1A)}      # AUDC, AUDF, AUDV


def tia_writes(score, end):
    lines = tones("tia", score, end)
    writes, held = [], {}
    for frame in range(end):
        for t in lines:
            if not t.frame <= frame < t.frame + t.frames:
                continue
            audc, audf, audv = TIA_REGS[t.voice]
            for reg, value in ((audc, t.regs["audc"]), (audf, t.regs["audf"]), (audv, decayed(t, frame, end, TIA_PEAK))):
                if held.get(reg) != value:
                    held[reg] = value
                    writes.append((frame, reg, value))
    # the last frame: every register back at zero, which is how the BIOS's clear left them before the picture
    writes += [(end - 1, reg, 0) for regs in TIA_REGS.values() for reg in regs if held.get(reg)]
    return writes


# --- the includes ------------------------------------------------------------------------------------------------

HEADER_ASM = "; SPDX-License-Identifier: MPL-2.0\n; Generated from branding/jingles/converge.json by branding/jingles/src/export.py: do not commit.\n"


def _bytes(values):
    return ", ".join("$%02X" % v for v in values)


def _pairs(lines):
    """The falling and the climbing line, which strike together: [(frame, falling tone, climbing tone)]."""
    a, b = ([t for t in lines if t.voice == v] for v in ("sq1", "sq2"))
    if [t.frame for t in a] != [t.frame for t in b]:
        raise ValueError("the two lines no longer strike on the same frames: the player's table assumes they do")
    return [(x.frame, x, y) for x, y in zip(a, b)]


FDS_END = 85                    # make_options BOOT_FRAMES + the 30-frame hold of fds/boot (test_jingle checks it)
FDS_ENV = 0x80 | 12             # duty 50 %, hardware decay, 13 quarter frames a step: 0.81 s from full to silent


def fds_include():
    pairs = _pairs(tones("2a03", load("converge"), FDS_END))
    p1 = [a.regs["period"] for _, a, _ in pairs]
    p2 = [b.regs["period"] for _, _, b in pairs]
    if max(p1) > 0xFF:
        raise ValueError("the FDS player's tables no longer fit the score")
    out = [HEADER_ASM,
           "JT_NOTES   = %d" % len(pairs),
           "JT_ENV     = $%02X" % FDS_ENV,
           ".define JT_FRAMES %s" % _bytes(f for f, _, _ in pairs),
           ".define JT_P1     %s" % _bytes(p1),
           ".define JT_P2LO   %s" % _bytes(p & 0xFF for p in p2),
           ".define JT_P2HI   %s" % _bytes((p >> 8) | 0x08 for p in p2)]    # $08: length counter index 1 (254), longer than the title
    return "\n".join(out) + "\n"


A7800_END = 90                  # make_options BOOT_FRAMES of the animation and its hold (test_jingle checks it)


def a7800_include():
    data = stream(tia_writes(load("converge"), A7800_END))
    if len(data) > 256:
        raise ValueError("the stream no longer fits the player's page: %d bytes" % len(data))
    rows = ["        .byte " + _bytes(data[i:i + 16]) for i in range(0, len(data), 16)]
    return HEADER_ASM + "        .align 256\nJingleData:\n" + "\n".join(rows) + "\n"


SAMPLE_RATE = 22050             # for the chips that play samples: half the SPU's and the SCSP's own rate
SAMPLE_SECONDS = 1.32           # ends before the players stop, a few frames before the picture hands off


def ps1_include():
    """The modern voicing as SPU ADPCM, a C header for ps1/src/boot/jingle.c."""
    import encode, synth  # noqa: E401: only the sampled chips need them
    data = encode.spu_adpcm(synth.modern(SAMPLE_RATE, SAMPLE_SECONDS))
    return HEADER + c_array("JINGLE_HALFWORDS", "uint16_t jingle_adpcm", ["0x%04x" % (data[i] | data[i + 1] << 8) for i in range(0, len(data), 2)])


WAVE = 128                      # samples in the SCSP's one cycle
ATTENUATION_STEP = 0.375        # dB: one step of the SCSP's total level register
SCSP_TRIM = 5                   # steps off every level: the notes' sines peak together more than the sample's do


def scsp_pitch(f):
    """OCT and FNS as the slot's pitch register: a WAVE-sample loop at 44100 * 2^OCT * (1024 + FNS) / 1024 samples a second."""
    ratio = f * WAVE / 44100
    octave = math.floor(math.log2(ratio))
    fns = round((ratio / 2 ** octave - 1) * 1024)
    if fns == 1024:
        octave, fns = octave + 1, 0
    return (octave & 15) << 11 | fns


def saturn_include():
    """The modern voicing for saturn/jingle.h: one cycle of a sine with a quiet octave, each note's pitch and start, and its level at every frame."""
    import synth  # noqa: E401: only the sampled chips need it
    wave = [math.sin(2 * math.pi * i / WAVE) + 0.1 * math.sin(4 * math.pi * i / WAVE) for i in range(WAVE)]
    top = max(map(abs, wave))
    wave = [int(round(v * 32767 / top)) for v in wave]
    out, notes = [], None
    for tag, fps in (("ntsc", 60), ("pal", 50)):
        notes = synth.envelopes(fps, SAMPLE_SECONDS)
        frames = len(notes[0][2])
        levels = [255 if v <= 0 else min(255, max(0, SCSP_TRIM + round(-20 * math.log10(v) / ATTENUATION_STEP))) for f in range(frames) for v in (line[f] for _, _, line in notes)]
        out += [c_array("JINGLE_FRAMES_%s" % tag.upper(), "unsigned char jingle_tl_" + tag, [str(v) for v in levels], count=frames, size=len(levels)),
                c_array(None, "unsigned char jingle_start_" + tag, [str(start) for _, start, _ in notes])]
    out += [c_array("JINGLE_NOTES", "unsigned short jingle_pitch", ["0x%04x" % scsp_pitch(hz(e["pitch"], e.get("cents", 0))) for e, _, _ in notes]),
            c_array("JINGLE_WAVE", "short jingle_wave", [str(v) for v in wave + wave[:1]], count=WAVE, size=WAVE + 1)]
    return HEADER + "".join(out)


# --- YM2610 (Neo Geo, played by neogeo/sm1) ----------------------------------------------------------------------

NEO_END = 84                    # frames: the sound ends inside the eye-catcher's hold, and sm1 has restored the chip before the hand-off
TL_STEP = 0.75                  # dB: one step of an FM operator's total level register
SSG_DB = 3.0                    # dB: one step of the SSG's 4-bit volume
SSG_TRIM = 3                    # steps off every SSG volume
FM_TRIM = 0                     # steps on every FM carrier level (negative: louder)
NOISE_PERIOD = 4                # render.py's "hi" noise
MOD_BRIGHT = 0.18               # s: render.py's decay of the modulation index
RING = 0.45                     # s: render.py's default carrier decay


def _fade(frame, end, over=8):
    return min(1.0, max(0.0, (end - 1 - frame) / over))


def _tl(amplitude):
    """An amplitude of full scale as a total level (TL): 0.75 dB a step, 127 silent."""
    return 127 if amplitude <= 0 else min(127, max(0, round(-20 * math.log10(amplitude) / TL_STEP)))


def ym2610_frames(score, end):
    """[[(register, value)] a frame] for the chip's first port: `end` frames of the retro score, then one that puts every register it wrote back to
    where sm1's silence leaves it. FM channels 1 and 2 (algorithm 4: operator 1 modulates operator 2, the other pair silent) carry fm1 and fm2."""
    lines = tones("ym2610", score, end)
    noise = [(round(at(e["start"], "retro") * RATE), round(e["len"] * RATE), e) for e in score["retro"] if e["voice"] == "noise"]
    events = {e["voice"]: e for e in score["retro"] if e["voice"].startswith("fm")}
    frames, held, rest = [], {}, {}

    def put(writes, reg, value, resting=0, always=False):
        rest[reg] = resting
        if always or held.get(reg) != value:
            held[reg] = value
            writes.append((reg, value))

    for f in range(end):
        w = []
        noisy = any(start <= f < min(start + length, end) for start, length, _ in noise)
        if f == 0:
            for ch in (1, 2):
                e = events.get("fm%d" % ch, {})
                for slot, mul in ((0, int(e.get("ratio", 2))), (4, 1), (8, 1), (12, 1)):
                    put(w, 0x30 + slot + ch, mul)
                    put(w, 0x40 + slot + ch, 127, 127)
                    put(w, 0x50 + slot + ch, 0x1F)
                    put(w, 0x60 + slot + ch, 0)
                    put(w, 0x70 + slot + ch, 0)
                    put(w, 0x80 + slot + ch, 0x0F, 0xFF)
                    put(w, 0x90 + slot + ch, 0)
                put(w, 0xB0 + ch, 0x04)
                put(w, 0xB4 + ch, 0xC0, 0xC0)
            put(w, 0x06, NOISE_PERIOD)
        third = any(t.voice == "sq3" and t.frame <= f for t in lines)
        put(w, 0x07, 0x1C if noisy and not third else 0x38, 0x3F)
        for c, voice in enumerate(("sq1", "sq2", "sq3")):
            t = next((t for t in lines if t.voice == voice and t.frame <= f < t.frame + t.frames), None)
            level = 0
            if t:
                period = ssg_period(t.hz)
                put(w, 2 * c, period & 0xFF)
                put(w, 2 * c + 1, period >> 8)
                db = -20 * math.log10(t.level * _fade(f, end) or 1e-9) + 2 * ((f - t.frame) // t.decay)
                level = max(0, 15 - SSG_TRIM - round(db / SSG_DB))
            elif voice == "sq3" and noisy and not third:
                start, _, e = noise[0]
                db = -20 * math.log10(e["level"]) + 2 * ((f - start) // e.get("decay", 4))
                level = max(0, 15 - SSG_TRIM - round(db / SSG_DB))
            put(w, 8 + c, level)
        for ch in (1, 2):
            t = next((t for t in lines if t.voice == "fm%d" % ch and t.frame <= f), None)
            carrier, modulator = 127, 127
            if t and f < t.frame + t.frames:
                e, age = events[t.voice], (f - t.frame) / RATE
                carrier = _tl(t.level * math.exp(-age / e.get("ring", RING)) * _fade(f, end))
                carrier = min(127, max(0, carrier + FM_TRIM)) if carrier < 127 else 127
                modulator = _tl(e.get("index", 2.5) * math.exp(-age / e.get("bright", MOD_BRIGHT)) / (8 * math.pi))
            if t and f == t.frame:
                fnum, block = fm_fnum(hz(t.pitch))
                put(w, 0xA4 + ch, block << 3 | fnum >> 8)
                put(w, 0xA0 + ch, fnum & 0xFF)
            put(w, 0x40 + ch, modulator, 127)
            put(w, 0x48 + ch, carrier, 127)
            if t and f == t.frame:
                put(w, 0x28, 0xF0 | ch, ch, always=True)
        frames.append(w)
    close = [(0x28, 1), (0x28, 2)] + [(reg, value) for reg, value in sorted(rest.items(), key=lambda r: (r[0] & 0xF0 == 0xA0, r[0] & 3, -r[0]) if r[0] & 0xF0 == 0xA0 else (False, 0, r[0]))     # each $A4+ch, then its $A0+ch
                                        if reg != 0x28 and held.get(reg) != value]
    return frames + [close + [(0x27, 0x30)]]


def ym2610_include():
    """The stream sm1 walks a frame a timer tick: (register, value) pairs, $FF ends a frame, $FE the stream."""
    data = []
    for frame in ym2610_frames(load("converge"), NEO_END):
        data += [v for pair in frame for v in pair] + [0xFF]
    data.append(0xFE)
    rows = ["        .byte " + ", ".join("0x%02x" % v for v in data[i:i + 16]) for i in range(0, len(data), 16)]
    return HEADER + "jingle_stream:\n" + "\n".join(rows) + "\n"


# --- SN76489 (ColecoVision, written from coleco/boot.S's two frame waits) ----------------------------------------

COLECO_END = 84                 # frames: inside the title screen's hold
SN_TRIM = 1                     # attenuation steps (2 dB) on every voice
SN_LIFT = {"sq3": 1}            # steps given back to the late A: the D4 square under it has a third harmonic on the same pitch, which can cancel part of it


def sn_stream(voices, end):
    """The chip's bytes for these voices: tone latch and data, attenuations (bytes under $40 or from $80), $40+n to wait n frames, $40 at the end.
    A voice's level steps down 2 dB every `decay` frames and fades out over its last 8; frame `end`-1 leaves every voice off."""
    lines = tones("sn76489", load("converge"), end)
    out, last, held = [], 0, {v: 15 for v in voices}
    for f in range(end):
        now = []
        for v in voices:
            ch = SN_CHANNELS.index(v)
            t = next((t for t in lines if t.voice == v and t.frame <= f < t.frame + t.frames), None)
            att = 15
            if t:
                if f == t.frame:
                    n = t.regs["period"]
                    now += [0x80 | ch << 5 | n & 15, n >> 4]
                att = SN_TRIM - SN_LIFT.get(v, 0) + round(-20 * math.log10(t.level) / 2) + (f - t.frame) // t.decay + max(0, 9 - (end - 1 - f)) // 2 * 2    # 2 dB a frame, written every other frame: fewer bytes
                att = 15 if f == end - 1 else min(15, att)
            if att != held[v]:
                held[v] = att
                now.append(0x90 | ch << 5 | att)
        if now:
            while f > last:
                step = min(63, f - last)
                out.append(0x40 + step)
                last += step
            out += now
    return out + [0x40]


def coleco_include():
    """Two macros of .byte rows, so that the BIOS can lay them into two of its gaps: the two lines, and the late A."""
    text = HEADER
    for name, voices in (("sn_lines", ("sq1", "sq2")), ("sn_late", ("sq3",))):
        data = sn_stream(voices, COLECO_END)
        rows = ["        .byte " + ", ".join("0x%02x" % v for v in data[i:i + 16]) for i in range(0, len(data), 16)]
        text += "        .macro %s\n%s\n        .endm\n" % (name, "\n".join(rows))
    return text


HEADER = ("/* SPDX-License-Identifier: MPL-2.0 */\n"
          "/* Generated from branding/jingles/converge.json by branding/jingles/src/export.py: do not commit. */\n")


def c_array(macro, declaration, values, count=None, size=None):
    """One generated C array and, with `macro`, its length (or `count`, where the array holds more) as a define."""
    size = len(values) if size is None else size
    rows = ["    " + " ".join(v + "," for v in values[i:i + 12]) for i in range(0, len(values), 12)]
    define = ["#define %s %du" % (macro, len(values) if count is None else count)] if macro else []
    return "\n".join(define + ["static const %s[%d] = {" % (declaration, size)] + rows + ["};"]) + "\n"


INCLUDES = {"fds": fds_include, "a7800": a7800_include, "ps1": ps1_include, "saturn": saturn_include, "ym2610": ym2610_include, "coleco": coleco_include}


def main(argv):
    if len(argv) != 3 or argv[1] not in INCLUDES:
        print(__doc__, file=sys.stderr)
        return 2
    with open(argv[2], "w", encoding="utf-8") as f:
        f.write(INCLUDES[argv[1]]())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
