<!-- SPDX-License-Identifier: MPL-2.0 -->
# Open Intellivision BIOS (Executive ROM and graphics ROM)

An MPL-2.0-licensed replacement for the Intellivision's two system ROMs: the 8 KiB Executive (`exec.bin`, `$1000-$1FFF`, CP1610) and the 2 KiB graphics ROM (`grom.bin`, `$3000-$37FF`, 256 8x8 cards) that emulator cores such as the FreeIntv libretro core load from the system folder.
**Status: planned.** Version 0.5.0: a program's card table is loaded into graphics RAM, at the start and at `$1F2F`/`$1F35` (the picture form), and the startup picture is a still one; the image has 79 free words, no run longer than 4. This directory holds the build and the images: boot, cartridge header, card table loader, title, hand-off (with the post-title stack contract), dispatcher, memory, print, `random` and arithmetic routines, the main loop with the object update, process table, controller scan and sound streams, the Executive's own effects, the startup picture and the graphics ROM.

## Layout

| File | What |
|---|---|
| `exec.s`, `exec_scan.s`, `exec_objects.s`, `exec_sound.s`, `exec_builtin.s`, `exec_entries.s`, `exec_cards.s`, `exec_title.s` | the Executive: vectors, dispatcher, boot, hook, controller scan, arithmetic, print, sound; the controller scan in `exec_scan.s`, the object update and graphics upload in `exec_objects.s` and the sound engine in `exec_sound.s` (included, kept apart for size). `razz`, `cheer`, `whistle` play scripts of their own (`exec_builtin.s`), the small entries are in `exec_entries.s`, the card table loader in `exec_cards.s` and the startup picture's code in `exec_title.s`; the card table's path, column and block forms, the key click, `read_number`'s keypad handler, the stock collision responses, polar motion (moving to a point) and cartridge noise streams are not written |
| `build.sh` | builds `exec.bin` through `build/cp1610.mk` and `build/toolchains.sh cp1610`, and the stub `grom.bin` |
| `pins.toml` | 61 `[[symbol]]` pins (vectors and routine addresses) checked by `tools/romfix` `pin-check` against the assembler's label file |
| `bios.toml` | manifest inputs and the two `[[image]]` entries, each with its own root file name |
| `prebuilt/exec.bin`, `prebuilt/grom.bin`, `manifest.json` | the committed stub images and manifest (`check.sh` rebuilds and compares) |

Test carts: `testcarts/intv/`. Emulator pin: `[freeintv]` in `tools/emuboot/pins.toml`.

## Cycle costs

Room comes first: the object update's cycle pads and those of the record loader (`$16B2`), the record clear (`$17B3`), the box test (`$16F7`) and the sign split (`$1757`) are gone, so those calls now take fewer cycles. A `divide` by 0 takes 18 cycles more than in 0.2.1, and the note player and the controller decode a few more or fewer: both lie in pieces around fixed addresses. The object update takes about 93 more cycles for each active object, and about 250 more for each collision bit set, for the entry scan.

## Collision entries

They run after an object's first and second handlers (`col_h` in `exec_objects.s`, chained over the free runs). An entry naming an address at `$12xx` (a stock response, not written) is skipped, so it does nothing instead of landing in other code. A program that calls `$12AE`, `$12BC`, `$12CA` or `$12E2` itself still lands in other code.

## Space

The image is 4096 words; 0.5.0 has 79 free (words no source line writes), no run longer than 4.

**Fixed addresses** (programs name them, so only a jump may move): `$1000`, `$1004`, `$1014`; the return points `$106C`, `$108F`, `$10A6`, `$155E`, `$158E`, `$17FA`; the post-title pair `$1E87`/`$1E8A`; the pinned routines of `pins.toml`; and the entries programs call that are not pinned: `$1041`/`$103D` (leftovers), `$1126`/`$111A`, `$11FA` (object update, at `$1F20` here), `$14F1`, `$167D`, `$1670`, `$16B2`/`$16B4`, `$16CF`-`$16E9`, `$16F7`, `$1730`-`$1766`, `$176C`-`$178C`, `$17AE`-`$17D5`, `$181E`, `$1831`-`$1844`, `$1853`, `$1871`, `$189E`, `$1AAD`, `$1ABD`, `$1BBB`, `$1E23`, and the newer ones `$10A0`, `$10A9`, `$10AB`, `$1523`, `$152A`, `$1607`, `$160A`, `$1669`, `$166A`, `$17FE`, `$1936`, `$1A5E`, `$1F2F`, `$1F35`. Not yet known: `$114E`, `$12AE`, `$12BC`, `$12CA`, `$12E2`, `$141C`, `$1477`, `$170F`, `$17A3`, `$186C`, `$18FF`, `$194C`, `$1951`, `$19A1`-`$19BB`, `$1A2F`, `$1C46`. Everything else sits where we put it.

**What is not written** (estimates, words, with their jumps at the fixed addresses)

| Piece | Words | Use by programs |
|---|---|---|
| card table's path, column and block forms (a blank card each) | 170 | unknown |
| key click (`$160A`/`$1607` return silently; the scan makes none) | 85 | many |
| stock collision responses | 85 | common, with collision entries |
| `$114E`, `$1477`, `$170F`, `$17A3`, `$186C` | 70 | unknown |
| move to a point (`$19A8` only returns) and `$1A2F` | 210 | rare |
| `read_number` | 100 | some |
| noise engine (`$1C46`, razz, cheer and whistle as streams) | 400 | rare |
| total | 1120 | |

The table a program starts with is ten empty entries at `$1906`, so input calls nothing and only updates the scan's cells.

A card table (`exec_cards.s`) is loaded from the header before the title, and by `$1F2F` (the header's again) and `$1F35` (the caller's): every picture, with its repeat, from the program's pictures, the graphics ROM or the graphics RAM, mirrored, upside down, inverted and turned. Cards of the path, column and block forms are left blank. Two behaviours are assumed, and marked in the source: a count above 64 stops at 64, and the screen's cells stay as they are while a table loads (the display is off). The key click does not fit in what is left. The four words before the ten empty entries, the head of the table `$18FF` supplies, are zero: its keypad entry (`$194C`) is not built yet.

The three built-in sounds are one compact script player; rewriting them as noise streams frees room only once the noise engine itself is in.

## Toolchain

The Macroassembler AS (`asl` and `p2bin`, pinned release 1.42 Bld 306): its `CP-1600` target. It is the assembler the Odyssey² already uses, so there is no new install: `build/cp1610.mk` shares `build/install-asl.sh` and the same `~/.cache/reliabios/toolchains/8048` directory. `p2bin -r 0x1000-0x1FFF` yields 8192 bytes of big-endian words. Flags: `-relaxed` (Intel-style hex, no `#` on immediates), NoICE labels (word addresses). Gotchas, all documented in `build/cp1610.mk`: `word` with a string or character constant emits nothing and raises no error, so `build.sh` checks that every word is at most `$3FF`. There is no linker script: `org` directives and the `p2bin` range are the layout. An Intellivision has no call table: a program executes `jsr r5,<address>`, so the pins are symbols at fixed addresses.

## Boot length

The Executive owns the boot screen. It shows the reliaBIOS mark and wordmark as the last frame of the brand Grow has them, still, for as long as the animation and its hold took (88 frames, about 1.5 s), so a program without a card table is entered on the same frame as when it moved. The animation itself is not played: its room went to the card table loader. A program with a card table adds its load: 8 frames for 64 plain cards, 18 for 64 turned ones.

The picture is built from `branding/` by `gen_boot.py` and `gen_grom.py` at every build; nothing generated is committed. Its cards and the bytes that lay them out are in our graphics ROM (the bytes in cards 248 to 255): with another graphics ROM the picture is wrong, but the code writes nothing off the screen. Risks: a game that seeds a random number from the interrupt count at hand-off; a PAL console, where the frame-counted picture stays about 1.2 times longer (the Executive cannot detect the region).

## Boot sound

None: the startup is silent. The smallest two-line player assembled for it (falling and climbing line on PSG channels A and B through the envelope, a restore of the 14 PSG registers, five notes of table) is 51 words of code and 15 of data, plus a 3-word call: 69 words. The image has 79 free, but in runs of 4 or fewer, too short for a player's pieces. No BIOS function is dropped to make room. It needs the room the noise-engine rewrite under "Space" would free.

## Drop-in

The FreeIntv core loads `exec.bin` **and** `grom.bin` from the system folder. `bios.toml` gives each its own root file name (`[bios] root_name = "exec.bin"` for the default image, `[[image]] root_name = "grom.bin"` for the graphics ROM), and `tools/release/release.py` puts both at the zip root; `tools/emuboot/generic.py` builds the system folder from the same list.

## Checks

`./check.sh intv` builds the images, compares them to `prebuilt/` and runs `pin-check`, the reproducibility check and the manifest check. `./check.sh --emu intv` boots the test carts on the pinned FreeIntv core through `tools/emuboot`.

`intv/test_calls.py`, `test_objects.py`, `test_scan.py` and `test_cards.py` run the committed `exec.bin` on `intv/cp1610.py`, a small CP1610 interpreter that counts cycles as the pinned core does.
