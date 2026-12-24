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
