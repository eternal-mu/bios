<!-- SPDX-License-Identifier: MPL-2.0 -->
# Open PlayStation BIOS

An MPL-2.0-licensed replacement for the 512 KiB PlayStation BIOS. It starts discs, has its own boot screen, and serves the system calls programs make.

## Use it

One image serves Japan, North America and Europe. Copy `prebuilt/ps1.bin` into your emulator's BIOS or system folder under these names.

| Emulator | Name it |
|---|---|
| Beetle PSX, North American discs | `scph5501.bin` |
| Beetle PSX, Japanese discs | `scph5500.bin` |
| Beetle PSX, European discs | `scph5502.bin` |
| PCSX-ReARMed | `scph5501.bin` |

The three names take the same file: copy it once for each region you play.

## What works

- A boot screen with rounded bars and a gradient, and the reliaBIOS jingle.
- Starting a disc, in NTSC or PAL after the drive's region, or after the console's own video clock where the drive names no European region. The boot screen lasts 1.5 seconds: 90 frames at 60 Hz, 75 at 50 Hz.
- The system calls programs make: files on disc and memory card, loading further programs, events, threads, timers and the C library.
- Controllers and memory cards.
- The system's Japanese text routine, with glyphs from GNU Unifont.
- With no disc, an open lid or a disc that cannot be read, a screen of its own. A disc put in then is started.

## Known limits

- Beetle PSX's European picture has one field black on a few rows across the middle of the boot and no-disc screens.
- Never run on a real console.
- There is no memory card manager and no audio CD player.

## Licence

The code is MPL-2.0. The image also holds Japanese glyphs from GNU Unifont under the SIL Open Font License 1.1 (`fonts/README.md`).

## Boot sound

The reliaBIOS jingle (`branding/jingles/`) in its modern voicing, from the animation's first record, on the brand Grow's beats (the modern video's later beats
belong to the modern animation). It is one 1.32 s mono ADPCM sample at 22.05 kHz, synthesized and encoded at build time (`branding/jingles/src/synth.py`,
`encode.py`; the notes are `render.py`'s, without its room) and played on SPU voice 0 by `src/boot/jingle.c`, which the vertical blank element calls once a
frame. Eight frames before the picture ends the voice is keyed off, its registers are put back and its sound RAM is cleared, so a program finds the SPU as
without the sound; `python3 -I tools/ps1run/run_jingle.py` checks that on both cores (registers, leftover sample, hand-off frame, the recorded notes). A
program's own restart shows no picture and makes no sound. The hand-off is on the same frame; the player's few microseconds in each vertical blank are
not measured to the cycle, since the drive's timing decides where the hand-off falls inside the frame.
