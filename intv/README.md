<!-- SPDX-License-Identifier: MPL-2.0 -->
# Open Intellivision BIOS (Executive ROM and graphics ROM)

An MPL-2.0-licensed replacement for the Intellivision's two system ROMs: the 8 KiB Executive (`exec.bin`, `$1000-$1FFF`, CP1610) and the 2 KiB graphics ROM (`grom.bin`, `$3000-$37FF`, 256 8x8 cards) that emulator cores such as the FreeIntv libretro core load from the system folder.
**Status: planned.** This directory holds the build and the images: boot, cartridge header, title, hand-off (with the post-title stack contract), dispatcher, memory, print, `random` and arithmetic routines, the main loop with the object update, process table, controller scan and sound streams, the Executive's own effects, the boot animation and the graphics ROM.

## Layout

| File | What |
|---|---|
| `exec.s`, `exec_objects.s`, `exec_sound.s` | the Executive: vectors, dispatcher, boot, hook, controller scan, arithmetic, print, sound; the object update and graphics upload in `exec_objects.s` and the sound engine in `exec_sound.s` (included, kept apart for size). `razz`, `cheer`, `whistle` play scripts of their own; `read_number`'s keypad handler, collision entries, edge modes 1-2, polar motion and cartridge noise streams are not written |
| `build.sh` | builds `exec.bin` through `build/cp1610.mk` and `build/toolchains.sh cp1610`, and the stub `grom.bin` |
| `pins.toml` | 26 `[[symbol]]` pins (vectors and routine addresses) checked by `tools/romfix` `pin-check` against the assembler's label file |
| `bios.toml` | manifest inputs and the two `[[image]]` entries, each with its own root file name |
| `prebuilt/exec.bin`, `prebuilt/grom.bin`, `manifest.json` | the committed stub images and manifest (`check.sh` rebuilds and compares) |

Test carts: `testcarts/intv/`. Emulator pin: `[freeintv]` in `tools/emuboot/pins.toml`.

## Toolchain

The Macroassembler AS (`asl` and `p2bin`, pinned release 1.42 Bld 306): its `CP-1600` target. It is the assembler the Odyssey² already uses, so there is no new install: `build/cp1610.mk` shares `build/install-asl.sh` and the same `~/.cache/reliabios/toolchains/8048` directory. `p2bin -r 0x1000-0x1FFF` yields 8192 bytes of big-endian words. Flags: `-relaxed` (Intel-style hex, no `#` on immediates), NoICE labels (word addresses). Gotchas, all documented in `build/cp1610.mk`: `word` with a string or character constant emits nothing and raises no error, so `build.sh` checks that every word is at most `$3FF`. There is no linker script: `org` directives and the `p2bin` range are the layout. An Intellivision has no call table: a program executes `jsr r5,<address>`, so the pins are symbols at fixed addresses.

## Boot length

The Executive owns the boot screen, so the reliaBIOS boot animation plays at its full brand length (0.975 s of motion) plus a hold of about 0.5 s, built from `branding/` at build time (nothing generated is committed). Risks: a game that seeds a random number from the interrupt count at hand-off; a PAL console, where the frame-counted animation plays about 1.2 times longer (the Executive cannot detect the region). The animation is the brand Grow (60 frames) drawn with BACKTAB cards whose patterns are in our graphics ROM, then a 30-frame hold, built by `gen_boot.py` and `gen_grom.py` from `branding/` at every build.

## Drop-in

The FreeIntv core loads `exec.bin` **and** `grom.bin` from the system folder. `bios.toml` gives each its own root file name (`[bios] root_name = "exec.bin"` for the default image, `[[image]] root_name = "grom.bin"` for the graphics ROM), and `tools/release/release.py` puts both at the zip root; `tools/emuboot/generic.py` builds the system folder from the same list.

## Checks

`./check.sh intv` builds the images, compares them to `prebuilt/` and runs `pin-check`, the reproducibility check and the manifest check. `./check.sh --emu intv` boots the test carts on the pinned FreeIntv core through `tools/emuboot`.
