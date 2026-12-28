<!-- SPDX-License-Identifier: MPL-2.0 -->
# Open ColecoVision BIOS (OS-7, Z80)

An MPL-2.0-licensed replacement for the 8 KiB ColecoVision BIOS ("OS-7") at `$0000`, which emulator cores such as Gearcoleco load as `colecovision.rom`.
This directory holds the image: boot, hand-off, VDP drivers and table manager, controllers, RAND_GEN, timers, the sound engine (sweeps, effects, `LEAVE_EFFECT`, `EFXOVER`), the 14 Pascal slots, ACTIVATE, PUTOBJ with its queue, WRITER, complex, semi-mobile and mobile objects, PM2, the sprite objects (PUT0SPRITE, PUT1SPRITE), the byte count at `$73FE`, the queue through HEAD_ADDRESS, the unclipped GET_BKGRND, helpers and the graphics primitives.
The boot screen is the reliaBIOS brand (the L2 bars grow, then the wordmark fades up), generated at build time from `branding/` by `gen_boot.py`; it plays at its full brand length (60 frames), then holds the finished picture until the hand-off reads at frame 770 on the headless core, so a game's hand-off comes at the point in time it expects.
**Boot sound:** the jingle (`branding/jingles/`, retro SN76489 voicing) on the title screen: the falling and climbing lines and the late A, on the animation's beats, faded out 1.4 s in. The third (FM) line and the noise are left out: the streams and the player fill the image's gaps (`jingle.S`). A `55 AA` cartridge skips the screen and gets no sound. Hand-off is on the same cycle with the same registers, RAM, VRAM and R as in an image built without the player (`test_jingle.py`), and the last frame leaves the three tones off.

## Known gaps

- The boot screen is reliaBIOS's own, and so are the glyph pixels of `ASCII_TABLE` (the brand font). A program that copies glyph patterns out of the BIOS gets those pixels; one that reads other BIOS bytes as data gets this image's bytes.
- UPDATE_SPINNER, DECLSN, CALC_OFFSET and PX_TO_PTRN_POS differ from the required cycle counts; the sound, PUT_FRAME and GET_BKGRND calls are not measured (`cvmeasure.py`, `test_cycles.py`).
- Not handled: stack words, the BIOS ROM as a copy source, table codes above 4, a sound area or song table pointing at unmapped space (PLAY_IT), a timer table not built by `INIT_TIMER`.
- Not covered by a test of their own: the PM2 entry (shared draw with PUTOBJ), the bitmap-mode colour handling of the reflect and rotate routines, and a bitmap-mode element sum above 255.

## Build and test

```sh
coleco/build.sh            # build the image
./check.sh coleco          # built == prebuilt, pins, reproducible, manifest
./check.sh --emu coleco    # boots the test cartridge on the pinned core
python3 -m unittest discover -s coleco -p 'test_*.py'
```

## Layout

| File | What |
|---|---|
| `bios.S`, `bios.ld`, `boot.S`, `vdp.S`, `ctrl.S`, `timer.S`, `snd.S`, `gfx.S`, `util.S`, `obj.S`, `pascal.S`, `defs.inc` | the BIOS: vectors and fixed entries, boot screen and hand-off, VDP and table manager, controllers and RAND_GEN, timers, sound engine, graphics primitives, helpers, object routines, Pascal slots; layout `.vect $0000`, `.fx1`-`.fx10` at the fixed addresses, `.gap1` `$02F1` and `.gap2` `$08C3` (code in the space between them), the text segments `.tA`-`.tN` from `$0B00` (split around the direct-entry stubs; each source block names its segment), `.ctab $1F61` |
| `jingle.S`, `test_jingle.py` | the title screen's sound player and its check; `jingle.inc` is exported from `branding/jingles/` at build time |
| `gen_boot.py`, `test_gen_boot.py` | build-time generator for the boot screen's brand data (`boot_data.inc`, never committed) and its tests |
| `build.sh` | builds `prebuilt/colecovision.bin` (8192 bytes) with GNU binutils for the Z80, through `build/z80.mk` and `build/toolchains.sh z80` |
| `pins.toml` | 53 jump-table slots (`jp nn`, three bytes) and the fixed-address `[[symbol]]` entries (the sound, math and mobile entries plus the direct entries below), checked by `tools/romfix` `pin-check` |
| `bios.toml` | manifest inputs and the `[[image]]` entry; the image is `prebuilt/colecovision.bin` |

Test cartridge: `testcarts/coleco/` (`calltest.S`, `build.sh`, `cases.toml`; patcher `tools/cvcase/`).

## Toolchain

GNU binutils for the Z80 (`z80-unknown-coff-as/ld/objcopy/nm`; Debian and Ubuntu package `binutils-z80`, upstream binutils 2.37 and later with `--target=z80-elf`). Picked over the alternatives because:
it is the same tool family as the other BIOSes here, so `build/image.mk`, `romfix pin-check` (via `nm`), reproducibility flags and the CI install line (`build/ci-deps.sh`) all work unchanged; it is GPL-3 tooling whose output carries no licence (SDCC's `sdasz80` and z88dk's `z80asm` would add
a second linker and a `.ihx`/`.o` conversion step, and z88dk would add a large install to CI); and it needs no root on a user install (`dpkg-deb -x binutils-z80_*.deb ~/.cache/reliabios/toolchains/z80`, which `build/toolchains.sh` searches).
Two limits to know: the COFF target allows 8-character section names (`.vect`, `.fx`, `.ctab`), and its linker has no `--build-id`. Gaps between sections come out as `$00`.

## Direct entries

Some programs call, jump or return into a routine's own fixed address instead of its jump-table slot. Each of these addresses (`pins.toml`) holds the routine or a jump to it with the slot's register contract: RAND_GEN itself at `$003B`, the others a three-byte `jp` (sound init and sound off in the gap between the pinned entries, the VDP and controller calls and their helper entries in the text segments); `$0100` is a bare `ret` and `$1AE1` writes the option digit through PUT_VRAM. `bios.ld` places the stubs and the segments around them; `test_entries.py` calls every entry. `$196B` is the busy-wait (HL units of 7,686 T-states, HL = 0 is 65,536; out HL = DE = A = 0, F = `$44`) and `$1968` loads HL = `$1700` and falls into it; its loop sits at `$196E`.

## Hand-off state

At hand-off the console RAM outside the init ranges is as at power-on, the VDP status has the frame flag set, the read-ahead buffer holds a title byte, and VRAM holds only the title rows, their colours and the patterns below code 144. The title path leaves its four title words at `$73AD`-`$73B4`. `$73B5`-`$73B8` hold this image's own return addresses.
