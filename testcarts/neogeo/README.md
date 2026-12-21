# reliabios-neogeo-card-test

A Neo Geo (MVS and AES) test cartridge for the BIOS call and hand-off checks (`tools/emuboot` boots it). MPL-2.0.
Written from the public Neo Geo development wiki alone (68k program header, vector table, BIOS calls, BIOS RAM
locations, USER subroutine). It contains no BIOS code, data, logo or text. The 122-byte block at `$182` is this cart's
own: a return-zero routine, a text tag and padding, built so its rotate-and-add sum is the value the reliaBIOS Neo Geo BIOS
checks (`HDR_SUM` in `neogeo/defs.inc`). The cart is made for the reliaBIOS BIOS and boots on it and in MAME
with it; other BIOSes are not a target.

## What it does

The BIOS hands control to the USER subroutine. On the first entry the cart records the handoff state (d0-d7, a0-a6, SR, SP)
in a result block in work RAM. When the USER request equals the case's `run_at_request` it runs one case from the case
block at `CASE` ($00F000 in the P ROM, patched into the P ROM by a host): it presets RAM, loads every register, calls a BIOS
address (from the main context, or from the vblank handler), stores the registers, SR and SP after the call, then
jumps to SYSTEM_RETURN like any game. The vblank handler is the usual one: BIOS SYSTEM_INT1 while the BIOS owns the
interrupt, the game path (ack, watchdog, SYSTEM_IO) once it is the game's.

Marker port: a write to `$CFFFFE` (inside the BIOS ROM window, so it changes nothing on real hardware) tells a host
`1` call starts, `2` call ends, `0x10` handoff reached.

## Case block (big endian, at CASE)

| Offset | Size | Field |
|---|---|---|
| 0 | 4 | `CASE` |
| 4 | 4 | address to call |
| 8 | 2 | context: 0 main, 1 from the vblank handler |
| 10 | 2 | run at USER request (2 = the first normal request after boot) |
| 12 | 60 | d0-d7, a0-a6 inputs |
| 72 | 4 | reserved |
| 76 | 2 | preset count |
| 78 | ... | per preset: address (4), length (2), bytes, pad to even |

## Result block (work RAM at $100000)

`+0` magic `NGRB`; `+4` phase (0 none, 1 started, 2 done); `+6` cases run; `+8` USER request history length;
`+$12` SR at first USER; `+$14` vblank count; `+$18` SP at first USER; `+$1E/+$20/+$22` COIN_SOUND, PLAYER_START,
DEMO_END call counts; `+$24` `RBOK` once the boot reached USER request 2 or later with the game's vblank handler running (the pass marker of the emulator boot checks, `tools/emuboot`); `+$40` registers at first USER; `+$80/+$84` SP before and after; `+$88` SR after;
`+$100` registers after the call; `+$200` request history, `+$240` vblank low words per history entry.

## Build

`./build.sh` needs an m68k binutils (`BINUTILS_PREFIX=m68k-linux-gnu-` by default). `prebuilt/reliabios-neogeo-card-test.neo` is the
packed result (`make_neo.py`: 4096-byte `.neo` header, P ROM word-swapped, padded to 64 KiB, small blank S/M/V/C ROMs).

## Emulator boot checks

`tools/emuboot` boots this cart on Geolith and MAME with every image and checks the hand-off (`NGRB` at `+0`), the vblank counter (`+$14`) and the pass marker (`+$24`); `golden/frames.json` holds the frame digests it compares. A copy with the header byte `$114` set to 0 (patched in memory, never committed) runs the system eye-catcher path.
