<!-- SPDX-License-Identifier: MPL-2.0 -->
# Boot jingle

The reliaBIOS boot jingle is `converge`, an original piece for the Grow boot animation. It has three voicings: two retro
(chip sounds real hardware can play) and one modern (a warm, soft synth). The score, the renderer, the rendered audio and
the preview page are MPL-2.0, like the rest of the repo. No samples or sound packs are used: every sound is synthesized by
`src/render.py`.

**Idea:** contrary motion. A high line falls B, A, F#, E while a low line climbs E, F#, A, B, one step per bar. Both lines
land on D, an octave apart, with the word, and an A sparkles in late.

**Timing:** the jingle starts on the animation's record 0 (the first bar starts growing), and its notes sit on the
animation's own beats: the bar starts and the word's fade steps.

**Originality:** it is not based on an existing startup sound. It avoids the familiar boot gestures: no major-triad
swell, no octave leap, no rising fourth, fifth or major sixth as a two-note signature, and no brand rhythm.

## Files

```
branding/jingles/
  converge.json        the score: note events per voice
  audio/converge-ym2610.ogg   retro, YM2610: SSG squares and noise, plus FM (Neo Geo)
  audio/converge-sn76489.ogg  retro, SN76489: the same score without the FM events (ColecoVision)
  audio/converge-modern.ogg   modern soft synth, -16 LUFS target, true peak at most -6.3 dBFS
  index.html           preview page: converge beside the retro and the modern Grow, a play button per voicing
  src/render.py        renderer: scores -> 48 kHz mono WAV + Ogg (libopus) (retro peak -3 dBFS; modern by loudness)
  src/measure.py       peak, true peak, BS.1770 loudness, end centroid, tail level of each modern render
  src/page.py          writes index.html
  src/video.py         MP4s: converge on each look (1280x896, 60 fps, H.264 + AAC)
  src/check_page.py    headless page check (serves branding/, runs check_page.cjs in muted Chromium)
  src/test_render.py   unit tests
```

The WAVs (`audio/*.wav`) and the videos are build outputs and are not committed. The repo guard rejects files over
64 KiB, and the WAVs are about 200 KiB each.

```
python3 branding/jingles/src/render.py                # all scores (or name them); needs numpy and ffmpeg with libopus
python3 branding/jingles/src/page.py
python3 -m unittest discover -s branding/jingles/src -p 'test_*.py'
PWC=<playwright-core dir> python3 branding/jingles/src/check_page.py
python3 branding/jingles/src/video.py <out dir>       # needs rsvg-convert, fontTools, the brand generator branding/src/make_brand.py
```

## Scores

Each `<name>.json` has a `title` and an `idea`, a `length` per look, and two event lists, `retro` and `modern`.
An event is `{"voice", "pitch", "start", "len", "level"}`. Optional keys: `decay`, the frames per 2 dB step of a
retro square's software envelope; `cents`, a detune; and the FM timbre keys `ratio`, `index` and `ring`.

`start` is in seconds, or a beat of the Grow animation with an optional offset (for example `"word+0.125"`):

| Beat | Retro (s) | Modern (s) |
|---|---|---|
| `bar0` to `bar3`, the bars start growing | 0, 0.08, 0.16, 0.24 | 0.1, 0.2, 0.3, 0.4 |
| `settle`, the bars are full | 0.54 | 0.95 |
| `word`, the word starts to appear | 0.6 | 0.85 |
| `word_end`, the word is fully shown | 0.975 | 1.35 |

The beats come from `branding/options/src/make_options.py`. A unit test fails if the animation's timings change.

**Retro voices:**
- `sq1`, `sq2`, `sq3` and `noise` play on both chips.
- `fm1` to `fm4` play on the YM2610 only.
- Each channel plays one note at a time.
- Pitches snap to the chip's divider: the SN76489's 10-bit N at 3.579545 MHz (lowest note about 109 Hz), the SSG's 12-bit TP at 8 MHz, and the FM's 11-bit F-number plus block.
- Levels snap to 4-bit attenuation in 2 dB steps.
- Square-wave volumes change once a frame (60 Hz), the way a sound driver's software envelope does.
- The noise is the chip's LFSR: 15 bits on the SN76489, 17 bits on the SSG.
- FM uses two operators of a channel, a modulator into a carrier. Ratios are whole numbers, as the chip's MUL setting is.

**Modern voices:**
- `pad`: a sine, a quieter one a few cents above it and a soft octave; slow raised-cosine attack.
- `bell`: a soft mallet: harmonic FM that settles to a sine, with one quick inharmonic shimmer.
- `pluck`: a sine with a short, quiet second harmonic.
- Optional keys: `attack` (s) and `ring`, the decay time constant (s).
- Every note ends with an exponential release (time constant 0.15 s) after its `len`, rendered out in full
  to below -60 dB. The file runs 0.6 s past the score's `length`, so every tail decays before it ends; the renderer
  refuses a score whose tail would be cut.
- A small, dark room (decaying low-passed noise, RT60 0.6 s) is mixed in, then a gentle low-pass that closes from
  9 kHz to 1.2 kHz from the word to the end of the file.
- Mastering is a plain gain: -16 LUFS integrated, lowered further when the true peak would pass -6.3 dBFS. No limiter.
  Soft chords have a crest factor near 10 dB, so the true-peak cap wins and the files land at about -19 to -18 LUFS.
- The final chords are voiced open: no seconds or ninths in the top octave (a unit test checks).

## Where it can play

A jingle plays only where our own code owns the sound chip during our boot screen. Per system:

### Neo Geo MVS: YM2610, driven by the Z80

- Our BIOS runs the MVS boot screen for 90 vertical blanks before the first USER call (`neogeo/README.md`), and a 1.8 s jingle is 107 frames, so a jingle for this screen is trimmed to 90 frames or less.
- While the boot screen runs, latch `$3A000B` selects the board's own ROMs, which on the public memory map includes the system Z80 ROM `sm1`. Our open `sm1` can carry a small driver and the YM2610 jingle.
- Once the cartridge side is selected (`$3A001B`), the Z80 belongs to the cartridge's own sound driver; our jingle is finished or stopped before that.
- **Export format:**
  - The YM2610 render becomes a register-write stream: `(frame delta, port, register, value)` bytes. Port A carries the SSG registers `$00`-`$0D`, FM channels 1 and 2, and the shared registers. Port B carries FM channels 3 and 4.
  - The `sm1` driver plays the stream from a YM2610 timer interrupt at the frame rate.
  - The SSG periods (TP), FM F-numbers and blocks, and attenuations are already the values `render.py` quantizes to. FM needs one 4-operator patch per timbre, with the two used operators set and the rest muted.
  - Size: about 300 to 600 bytes per jingle.

### Neo Geo AES

No jingle: our BIOS draws no boot screen on the AES.

### ColecoVision: SN76489, OS-7

- Our OS-7 plays the SN76489 render on its own title screen, with the Grow frames, and silences all four channels (attenuation 15) before it jumps to the game.
- **Export format:** use the open OS-7's own sound engine: the jingle is one more song in its note-list format, played by the same engine. A raw per-frame stream of SN76489 latch and data bytes (`1cc0nnnn` + `00nnnnnn` for a 10-bit period, `1cc1aaaa` for attenuation) is the fallback. The N values are those `render.py` uses at 3.579545 MHz.

### Atari Lynx: Mikey

No jingle: our Lynx boot code makes no sound.

## Videos

`src/video.py <out dir>` writes `reliabios-<name>-<retro|modern>.mp4`. Each is the jingle on one look: 1280x896 on the
P2 dark ground, 60 fps, H.264 and AAC. Animation time 0 is audio time 0. Retro videos carry the YM2610 voicing.

The frames come from the brand generator (`branding/src/make_brand.py`), the same way `branding/boot/` is made. The
retro frames come from `make_options.frame`. The modern frames come from the SMIL Grow SVG, frozen at each frame's time
and rasterized with `rsvg-convert`. The script needs `branding/src/make_brand.py` from the same checkout and stops with an
error without it.
