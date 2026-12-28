<!-- SPDX-License-Identifier: MPL-2.0 -->
# Open Odyssey² / Videopac BIOS (Intel 8048 internal ROM)

An MPL-2.0-licensed replacement for the 1 KiB BIOS of the Magnavox Odyssey² and Philips Videopac G7000: the internal ROM of the console's Intel 8048, which emulator cores such as the libretro O2EM core load as `o2rom.bin`.

No boot sound: the BIOS shows no startup picture of ours (its `selectgame` screen draws no mark), and the jingle goes with one (`branding/jingles/README.md`).

## Layout

| File | What |
|---|---|
| `bios.a48` | the BIOS: vectors and interrupt path, keyboard scan, init and VDC, register-copy tables, characters, sound player and tunes, clock, bit fields, `random`, joystick, arithmetic, `selectgame` and the bank routines |
| `build.sh` | builds `prebuilt/o2rom.bin` (1024 bytes) with the Macroassembler AS, through `build/8048.mk` and `build/toolchains.sh 8048` |
| `pins.toml` | 43 `[[symbol]]` pins (vectors and entry points) checked by `tools/romfix` `pin-check` against the assembler's label file |
| `bios.toml` | manifest inputs and the one `[[image]]` (`o2rom.bin`) |
| `prebuilt/o2rom.bin`, `manifest.json` | the committed image and its manifest (`check.sh` rebuilds and compares) |

Test cartridge: `testcarts/odyssey2/` (`calltest.a48`, `build.sh`, `cases.toml`, `probe.toml`; patcher `tools/o2case/`). Simulator for our image: `tools/mcs48sim/`.

## Toolchain

The Macroassembler AS (`asl` and `p2bin`, GPL-2.0-or-later, pinned release 1.42 Bld 306 from https://github.com/Macroassembler-AS/asl-releases). Picked because it is the one maintained assembler with an `8048` target, a `p2bin` that cuts an exact address range, a NoICE label file
that `pin-check` reads (there is no ELF for this arch), and bit-identical output between runs (checked). Ubuntu 24.04 has no package, so `build/install-asl.sh` builds the pinned commit into `~/.cache/reliabios/toolchains/8048` (about 20 s, gcc and make only); `build/toolchains.sh 8048` finds it or says how to install it.
Its licence does not touch the images: an assembler's output carries no licence. An 8048 has no call table: a program executes `call <address>`, so the pins are symbols at fixed addresses, not table slots.

## Checks

`./check.sh odyssey2` builds the image, compares it with `prebuilt/`, runs the pin check, the reproducibility check and the manifest check. `./check.sh --emu odyssey2` boots the call-test cartridge (`testcarts/odyssey2/`) on the pinned headless emulator.

Out of contract: `nibblemixer` with R5 of 16 or more.

## Boot screen

`selectgame` draws no mark. A program depends only on the hand-off state: the registers, the stack's first slot and the VDC image, which the code sets as fixed constants. It clears the screen, starts tune `$4A`, waits for a key and plays the click. 1024 of 1024 bytes are in the image; 58 bytes read `$FF` (some are operands), so there is little room for a mark.

## Sound player

Tunes are events of command and parameter in page 3. Bit 7 starts a tone (three shift-register bytes and the control byte from the tone table, wait in bits 0-6), bit 6 writes the control byte (wait in bits 0-5), bit 5 silences and ends the tune (the stop event follows one frame later), bit 4 jumps, anything else stops. Only the control byte is heard (class silent, tone or noise), so the tone table holds two tones and its first byte is the stop event a program reaches by playing pointer `$00`. Event timings and cycle costs are fixed: tone 131, control 91, silence 96, stop 92.
