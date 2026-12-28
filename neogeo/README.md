<!-- SPDX-License-Identifier: MPL-2.0 -->
# Open Neo Geo BIOS (68000 side)

An MPL-2.0-licensed 68000 BIOS for the Neo Geo MVS and AES. Written from the public Neo Geo development wiki (hardware
pages). No vendor BIOS code, data,
logo, font, text or jingle is in it, apart from the constants and strings the cartridges check for, for compatibility (the `NEO-GEO` header magic and checksum constant, the `BACKUP RAM OK !` marker); the start screen is the reliaBIOS eye-catcher, drawn from this source and from the open fix ROM in `sfix/`.

## Layout

| File | What |
|---|---|
| `bios.S` | vector table, region word and the 6-byte `jmp abs.l` call table at `$C00400`, includes |
| `boot.S` | reset, start screen, cart check, DIP copy, MVS backup RAM, the USER hand-off, SYSTEM_RETURN |
| `calls.S` | FIX_CLEAR, LSP_1st, MESS_OUT, CREDIT_CHECK, CREDIT_DOWN, READ_CALENDAR, SETUP_CALENDAR, CARD stubs |
| `sysio.S` | SYSTEM_IO (pads, start, MVS coins), SYSTEM_INT1, SYSTEM_INT2 |
| `jingle.S` | MVS: the command that has `sm1` play the boot jingle during the start-up's eye-catcher |
| `eyecatch.S` | the text screens' palette and the eye-catcher (the modern startup: the mark's bars grow in, the wordmark fades up), header flag 0 only |
| `sfix/gen_sfix.py` | generates `prebuilt/sfix.bin` and, at every build, `eyecatch_data.inc` (the startup's colours and, per frame, the fix map cells that change; temp dir, never committed) from `branding/options/src/modern_boot.py` and `brand_core.py`; `sfix/test_gen_sfix.py` its tests |
| `defs.inc` | register, latch, header and BIOS-RAM names |
| `bios.ld` | linker script: vectors at `$C00000`, call table at `$C00400`, code from `$C00500`, 128 KiB, `$FF` fill |
| `build.sh` | builds `prebuilt/{mvs,aes}[-us\|-jp\|-as].bin` (GNU binutils m68k; `binutils-m68k-linux-gnu`) |
| `prebuilt/` | the 128 KiB images. `mvs.bin` and `aes.bin` are the Europe images. `sfix.bin` is the open fix ROM (below). `sm1.bin` is the open Z80 system BIOS (MVS only; emulators load it as `sm1.sm1`) |
| `sm1/` | the Z80 system BIOS (`sm1.sm1`): the image source (`sm1/sm1.S`, built by `sm1/build.sh` and published as `prebuilt/sm1.bin`), a bench model and its tests (`sm1/bench.py`, `sm1/test_sm1.py`) |
| `zoom/` | the zoom table generator: `gen.py` and `build.sh` write `000-lo.lo`, `test_gen.py` tests it |

MVS and AES come from one source: `--defsym MVS=1` selects MVS. The region is a separate image per region (`REGION` = country
code, `REGION_<eu|us|jp|as>`), not a patched byte.

## The open fix ROM (`prebuilt/sfix.bin`)

128 KiB, 4096 tiles of 8x8 pixels, 4 bits per pixel (the public "Fix graphics format"), generated from original art, never from a
vendor fix ROM. Both systems draw the BIOS's own screens from it. Tile numbers:

| Tiles | What |
|---|---|
| `$20`-`$7E` | the brand's pixel font (Press Start 2P, OFL, `branding/fonts/`, read at build time) in 8x8 cells at 1:1, indexed by ASCII: all printable ASCII with true lower case |
| `$FF` | blank (the cell FIX_CLEAR writes; also `$00`-`$1F`, `$7F`-`$FE` otherwise) |
| `$100`-`$4B5` | the startup's picture: ground, every state of the growing bars and their glow, and the wordmark at its four rise steps, deduplicated |
| the rest | blank |

Text screens use palette 0: colour 1 text (the card warning alternates it with the mark's green), backdrop the P2 dark ground. The startup
loads its own sixteen colours into palette 0 and the backdrop, and zeroes them again before the cartridge runs.

## Build and check

```sh
neogeo/build.sh                       # all images, sm1.bin and sfix.bin
./check.sh neogeo                     # build, compare with prebuilt/, pin check, reproducibility, manifest
./check.sh --emu neogeo               # boot the test cart on Geolith and MAME (tools/emuboot/README.md)
```

## Contracts implemented

- Start screen (the repo's boot-length rule): on MVS with header byte `$114` = 0 the BIOS owns the screen, so the reliaBIOS eye-catcher
  (`eyecatch.S`, tiles from `prebuilt/sfix.bin`) plays the modern startup (`branding/README.md`, "Retro or modern"; 320 x 224, one 16 colour palette, ordered-dithered, nothing dropped) at its full brand length, 60 records at 60 fps with the word's
  last step on frame 59 (0.975 s), then holds the finished picture 30 vertical blanks: 90 in all, 1.5 s (1.52 s at the console's 59.18 Hz).
  The frame data is generated from the brand source and timings, not typed; a frame writes only the fix map cells that changed. With `$114` = 1 or 2, and on AES, the BIOS does not own the screen
  (the game draws its own, or none), so the screen stays blank for the retry pacing (below): 232 vertical blanks on MVS (taken through the cartridge's own level-1 vector, before its first entry), 3 on AES. A cartridge that runs off its ROM and is reset by the watchdog then comes back every 13 frames (AES) or about 242 (MVS).
  Afterwards the fix and sprite layers are clear and the palette entries used are zero again. No `$02` is sent.
- Cart check: the cartridge is entered only when `NEO-GEO` is at `$100`, the long at `$182` is even and non-zero, and the 122 bytes at that address sum to `HDR_SUM` in `defs.inc` (the sum the header check expects; the image holds the constant, no header routine). The test cartridge carries its own 122-byte block with the same sum. Nothing else is checked: no size or vector table. A rejected cartridge gets a static "NO CARTRIDGE" screen, no entry, no retry, the watchdog kicked.
- Registers at the USER entry: D0 the request, D1 `$80 | mode` (`$FF00` above it from request 2), D7, D4-D6 and A0-A5 as the table gives (MVS entry 1: A0 = the region's DIP-table pointer + `$22`, A6 `$800000`; MVS entry 2: D5 `$FF` for header byte `$114` 1 or 2, D4 8 for 2; AES: the fixed values set just before the jump in `boot.S`). A2, A3, A6 on MVS entry 2 and A6 on AES entry 2 are what the BIOS leaves. Work RAM: `$10FD94` = 4 at the first MVS entry (its neighbours at 8 are left alone), the AES game-start palette is zero. Open: the fixed bytes of `$10FDBF` and up, and the MVS `$400002` colour (not set here).
- Boot: hand-off to the cart's USER subroutine on MVS and AES for every region. The jump waits for scanline 254 (MVS) or 252 (AES) and acknowledges the vertical blank first: under one frame, phase and not delay.
- No call saves a register on the cartridge's stack: the deepest write below the caller's stack pointer is 12 bytes (SYSTEM_IO, whose callbacks are entered with A7 = entry - 12), 8 for MESS_OUT, CARD and READ_CALENDAR, 4 for the rest; READ_CALENDAR, SETUP_CALENDAR and CARD keep their registers in BIOS RAM at `$10F400`.
- FIX_CLEAR (30 lines): 32x`$20`, 1216x`$FF`, 32x`$20`, then modulo 1 at `$7000`. LSP_1st (about 37 lines): three 512-word runs at `$8000` and sprite 0's 32 even SCB1 words (`$00FF`, no odd-word writes), ending with modulo 2. With header flag `$114` = 0 the eye-catcher set-up (AES: the return from request 0) also writes SCB1 words 8-63 of sprites 1-36 as (`$00FF`, `$0000`).
- MESS_OUT (kept short enough that a call from the vertical-blank handler ends inside the frame): the command stream at `BIOS_MESS_POINT` as a VRAM replay. Code 8 does not rewrite the VRAM address before its first row; code 9 is code 8 with the character remap; codes 12 and 13 read one word, count 0 as 256, and 13 adds to the low byte only.
- Start (SYSTEM_IO), by `BIOS_USER_MODE` (`$10FDAF`): mode 0 none. MVS: mode 1 one PLAYER_START per press that the credits cover (Player 1 needs one credit, Player 2 two, whatever the cost bytes say, the Start spends exactly that); modes 2 and 3 one at the first press only, later presses ignored until the mode is back at 0 or 1. AES: modes 1 to 3 a PLAYER_START on every press. A press sets `$10FDB4`, sets `$10FD81` = 3 (MVS only; on AES a press never writes it) and returns into the cartridge; it never enters USER again by itself.
- Launch after a return (MVS): request 3 when the credit word at `$D00034` is non-zero and `$D00043` is 0, else request 2, tested at the launch; the AES always asks for 2. Every SYSTEM_RETURN handler writes 2 into `$10FD81` first (AES: from the first request 2 on).
- Function codes (MVS): code 1 reloads the cartridge's backup block and does not save; codes 0 and 2 to 6 save it; the AES never writes it. Code 2 sets the current slot byte `$D00108` (slot 0, the only populated slot), sends Z80 `$03`, and writes `$10FD81` = 1 when `$D00108` equals `$D00058`, the first slot whose header flag is 0 (`$FF` when none, fresh backup RAM also holds `$D00047` = 2 and `$D0005E` = `$FF`). The game directory is at `$D00200` and the blocks start at `$D00320` so `$D00108` is free.
- The BIOS-run eye-catcher (MVS, header flag 0) plays after the cartridge's request 0 (before the first request 2 when there is none) and again after every code-2 return that lands on the first eye-catcher slot. It runs with the cartridge's vector table in force and `$10FD80` = 1, and takes the fix layer from the board's fix ROM. Its length is the brand's 90 vertical blanks (the boot-length rule). The start-up's eye-catcher (not the attract cycle's) plays the boot jingle: one command to `sm1` (`jingle.S`, `sm1/README.md`); hand-off frame and state are those of the boot without it (`tools/emuboot/jingle.py`). The AES is silent: its Z80 only ever runs the cartridge's sound program.
- Memory-card warning (MVS): after a return with function code 3 and a card inserted, a plain text screen of this BIOS's own ("MEMORY CARD / PLEASE WAIT", flashing colour 1) for 258 frames from the return, Z80 `$01`, then `$03` `$03` one frame later and the launch one frame after that.
- SETUP_CALENDAR (MVS). CARD with a card: latch order and the card-bus writes for commands 0, 3 and 6 on a fresh card (command 3 re-issues the unlock pair before its last stretch), no writes for 1, 2, 4, 5 and 7; command 7 copies the 16-byte string `reliaBIOS card 1` (the text is unspecified). CREDIT_DOWN: the sixth counter is entry 0 of the hour ring at `$D0A1A0` (the play clock that picks the hour is not built, the compare folds the ring).
- CREDIT_CHECK (MVS): player 1 decrement zeroed if more than the credits, player 2 unless less, players 3 and 4 cleared;
  d0 = credits left (BCD); mode 1 with player 1's decrement 0 doubles player 2's in a register only. AES: no change, zero flag set.
- CREDIT_DOWN (MVS): unlock, per non-zero player credits -= decrement (BCD, floor 0) and the six counters +1, lock; AES: no-op.
- READ_CALENDAR (MVS): uPD4990 time read, month hex to BCD. AES: no-op.

## The drop-in set

Emulators load a zip, not a bare 68000 image: `neogeo.zip` (MVS) holds the 68000 BIOS, the Z80 BIOS `sm1.sm1`, the fix-layer tiles `sfix.sfix` and the zoom table
`000-lo.lo`; `aes.zip` (Geolith, MAME) holds only the 68000 BIOS and `000-lo.lo`. Names, sizes and what each emulator does with an unknown CRC:
`tools/release/README.md`. The members:

| Member | Where | What it needs |
|---|---|---|
| fix tiles `sfix.sfix` (131072 bytes) | `sfix/` and `prebuilt/` | the file name, size and a manifest entry |
| Z80 BIOS `sm1.sm1` (131072 bytes) | `sm1/` | built and gated by `check.sh`; the minimal image handles `$01`, `$03` and `$02` (no-op); the defaults are listed in `sm1/README.md` |
| zoom table `000-lo.lo` (131072 bytes) | `zoom/` | `zoom/gen.py` and `zoom/build.sh` generate it from a rule, tested by `zoom/test_gen.py`; its companion entry stays `released = false` until the generated file is checked. The table is identical to the hardware's. |
| drop-in packaging | `tools/release/` | `root_layout` in `release.py` builds the containers (members, `swap16`, companions); a container ships only when every member is released |

The companions are declared in `neogeo/bios.toml`; the Z80 and zoom members do not depend on each other.
