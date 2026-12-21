<!-- SPDX-License-Identifier: MPL-2.0 -->
# Open ColecoVision BIOS (OS-7, Z80)

An MPL-2.0-licensed replacement for the 8 KiB ColecoVision BIOS ("OS-7") at `$0000`, which emulator cores such as Gearcoleco load as `colecovision.rom`.
This directory holds the image: boot, hand-off, VDP drivers and table manager, controllers, RAND_GEN, timers, the sound engine (sweeps, effects, `LEAVE_EFFECT`, `EFXOVER`), the 14 Pascal slots, ACTIVATE, PUTOBJ with its queue, WRITER, complex, semi-mobile and mobile objects, PM2, the sprite objects (PUT0SPRITE, PUT1SPRITE), the byte count at `$73FE`, the queue through HEAD_ADDRESS, the unclipped GET_BKGRND, helpers and the graphics primitives.
The boot screen is the reliaBIOS brand (the L2 bars grow, then the wordmark fades up), generated at build time from `branding/` by `gen_boot.py`; it plays at its full brand length (60 frames), then holds the finished picture until the hand-off reads at frame 770 on the headless core. The hold is set so a game's hand-off comes at frame 770.

## Checks

`./check.sh coleco` builds the image, compares it with `prebuilt/`, runs the pin check, the reproducibility check and the manifest check. `./check.sh --emu coleco` boots the test cartridge (`testcarts/coleco/`) on the pinned headless emulator.

## Known limits

The limits of this image:

- The boot screen: the brand wordmark and its timing, and the glyph pixels of `ASCII_TABLE` (the brand font). A game that copies glyph patterns straight out of the BIOS gets different pixels; a game that reads other BIOS bytes as data gets the open image's bytes.
- Per-routine cycle counts: each call has a fixed cost; the padding loops in `ctrl.S` and `vdp.S` set it. UPDATE_SPINNER, DECLSN, CALC_OFFSET and PX_TO_PTRN_POS have their own costs, and the sound, PUT_FRAME and GET_BKGRND calls are not padded.
- Inputs a game cannot reach: stack words, the BIOS ROM as a copy source, table codes above 4, a sound area or song table pointing at unmapped space (PLAY_IT), a timer table not built by `INIT_TIMER`.
- Not covered by a test of its own: the PM2 entry (shared draw with PUTOBJ), the bitmap-mode colour handling of the reflect and rotate routines, and a bitmap-mode element sum above 255.

## Layout

| File | What |
|---|---|
| `bios.S`, `bios.ld`, `boot.S`, `vdp.S`, `ctrl.S`, `timer.S`, `snd.S`, `gfx.S`, `util.S`, `obj.S`, `pascal.S`, `defs.inc` | the BIOS: vectors and fixed entries, boot screen and hand-off, VDP and table manager, controllers and RAND_GEN, timers, sound engine, graphics primitives, helpers, object routines, Pascal slots; layout `.vect $0000`, `.fx1`-`.fx10` at the fixed addresses, `.gap1` `$02F1` and `.gap2` `$08C3` (code in the space between them), `.text $0B00`, `.ctab $1F61` |
| `gen_boot.py`, `test_gen_boot.py` | build-time generator for the boot screen's brand data (`boot_data.inc`, never committed) and its tests |
| `build.sh` | builds `prebuilt/colecovision.bin` (8192 bytes) with GNU binutils for the Z80, through `build/z80.mk` and `build/toolchains.sh z80` |
| `pins.toml` | 53 jump-table slots (`jp nn`, three bytes) and 16 fixed-address `[[symbol]]` entries, checked by `tools/romfix` `pin-check` |
| `bios.toml` | manifest inputs and the `[[image]]` entry; the image is `prebuilt/colecovision.bin` |

Test cartridge: `testcarts/coleco/` (`calltest.S`, `build.sh`, `cases.toml`; patcher `tools/cvcase/`).

## Toolchain

GNU binutils for the Z80 (`z80-unknown-coff-as/ld/objcopy/nm`; Debian and Ubuntu package `binutils-z80`, upstream binutils 2.37 and later with `--target=z80-elf`). Picked over the alternatives because:
it is the same tool family as the other BIOSes here, so `build/image.mk`, `romfix pin-check` (via `nm`), reproducibility flags and the CI install line (`build/ci-deps.sh`) all work unchanged; it is GPL-3 tooling whose output carries no licence (SDCC's `sdasz80` and z88dk's `z80asm` would add
a second linker and a `.ihx`/`.o` conversion step, and z88dk would add a large install to CI); and it needs no root on a user install (`dpkg-deb -x binutils-z80_*.deb ~/.cache/reliabios/toolchains/z80`, which `build/toolchains.sh` searches).
Two limits to know: the COFF target allows 8-character section names (`.vect`, `.fx`, `.ctab`), and its linker has no `--build-id`. Gaps between sections come out as `$00`.

## Hand-off state

At hand-off the console RAM outside the init ranges is as at power-on, the VDP status has the frame flag set, the read-ahead buffer holds a title byte, and VRAM holds only the title rows, their colours and the patterns below code 144. The title path leaves its four title words at `$73AD`-`$73B4`. `$73B5`-`$73B8` hold return addresses of this image's own boot path (its call stack), not game data.
