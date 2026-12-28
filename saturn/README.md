<!-- SPDX-License-Identifier: MPL-2.0 -->
# Open Sega Saturn BIOS

An MPL-2.0-licensed replacement for the 512 KiB Sega Saturn BIOS. It starts discs, has its own boot screen with the reliaBIOS jingle, and has its own screen for when there is no disc.

## Use it

One image serves Japan, North America and Europe: the console's region comes from the emulator. Take the file your emulator asks for from `prebuilt/` and put it in the emulator's BIOS or system folder under this name.

| Emulator | File in `prebuilt/` | Name it |
|---|---|---|
| Beetle Saturn, Mednafen: North America and Europe | `saturn.bin` | `mpr-17933.bin` |
| Beetle Saturn, Mednafen: Japan | `saturn-jp.bin` | `sega_101.bin` |
| Yaba Sanshiro | `saturn-yaba.bin` | `saturn_bios.bin` |

The three files are the same bytes. In Yaba Sanshiro, turn the core's own stand-in BIOS option off.

## What works

- Starting a disc, with a boot screen of about 1.5 seconds and the reliaBIOS jingle. The sound leaves the sound chip and sound memory as it found them.
- Homebrew discs whose header departs from the format's advice in ways that do not stop them from starting.
- The system calls programs make: interrupts, the second CPU, semaphores, the clock change and backup memory.
- A screen for when there is no disc, and for programs that ask to return to it. Start starts the disc in the drive, A opens the settings, C opens the saved data.
- Settings: date, time, language and audio output.
- A manager for data saved to internal backup memory.
- An audio CD player: play, pause, stop, previous and next track, track and disc time. A or Start plays and pauses, C stops, left and right change track, B stops and goes back.

A button held when a screen opens does nothing until it is let go. A program that returns to the BIOS screen stays there until you press Start.

## Known limits

- Never run on a real console.
- Cartridges are not started, and backup memory cartridges are not used: saves go to internal memory.
- A disc for another region is not started. A disc of music followed by data is played, not started.
- The audio CD player has no repeat, no search by holding a button, and does not use X, Y, Z, L or R.
- Before 1.0.2, a second start from the BIOS screen after a soft reset could take about ten seconds longer in Yaba Sanshiro. The change made for it is not yet measured there with a retail disc.

## Build and test

```sh
saturn/build.sh              # build the image
./check.sh saturn            # built == prebuilt, pins, reproducible, manifest, version
./check.sh --emu saturn      # boots the test discs on both cores
```

You need the SH cross binutils and GCC 13 (on Debian or Ubuntu `binutils-sh4-linux-gnu` and `gcc-13-sh4-linux-gnu`): `build/toolchains.sh sh` finds them or says how to install them. The image is GCC 13's bytes, and GCC 15 emits an instruction the SH-2 lacks for this source, so the build stops on any other major. `./check.sh --tests-only` runs the unit tests, which also need `python3` and, for the second core, OpenGL through libEGL.

## Layout

| File | What |
|---|---|
| `bios.S`, `bios.c` and the `.h` files | the image: reset, vectors and the interrupt routine in assembly, the rest in C (compiled with `-m4-nofpu` and assembled for the SH-2, so an instruction the console lacks fails the build; no `.data` or `.bss`) |
| `bios.ld`, `pins.toml`, `bios.toml`, `build.sh` | one SH-2 link, one image, the fixed addresses, the manifest inputs |
| `gen_boot.py` | the boot picture's data, generated from `branding/` at build time |
| `jingle.h` | the boot sound's player; its data comes from `branding/jingles/` at build time |
| `test_*.py`, `tests/`, `emutest.py`, `screentext.py` | tests of the built image on both cores, and of the backup library and the sector read on the host |

The test discs are in `testcarts/saturn/`, their runner in `tools/saturnrun/`.
