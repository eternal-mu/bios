<!-- SPDX-License-Identifier: MPL-2.0 -->
# 7800 test carts

`.a78` files (a 128-byte version-3 header, then the ROM) for the CI boot check (`tools/emuboot`). Built by `build.sh` with ca65 and ld65 (NMOS 6502) into `prebuilt/`.
No BIOS, game or console maker's asset. None carries a digital signature: the signed range is `$FF` filler, so the open BIOS, which tests the footer and not the signature, starts them in 7800 mode.

CI (`tools/emuboot`) boots two of them: `handoff` (NTSC header, the NTSC image) and `handoff-pal` (PAL header, the `(E)` image), and checks the result block below. The others are not run in CI: `phase` and `phase-pal` (results at `$1820-$182F`), `fallback2600` (results in RIOT RAM) and the two empty carts are inputs for running by hand in an emulator or for a host that reads those results; their checks need more than the generic stage and frame-count probe the CI uses.

| File | What |
|---|---|
| `handoff.s` | the entry probe: records A, X, Y, S, P and every readable register at its first instruction, runs a cart's own startup, builds a display list list of 15 zones (the first raises the NMI), counts NMIs and vertical-blank edges, writes stage 2 after five of each. Variants: `handoff` (NTSC header) and `handoff-pal` (`-D PAL=1`: TV type PAL, so the ProSystem core asks for the `(E)` BIOS) |
| `phase.s` | the PAL hand-off phase probe: counts passes of a 19-cycle read loop up to each of the first eight vertical-blank edges and stores them (low bytes `$1820-$1827`, high bytes `$1828-$182F`). Variants: `phase` (NTSC header) and `phase-pal` (`-D PAL=1`). |
| `fallback2600.s` | a 4 KiB 2600-style program whose `$FFF8-$FFF9` are program bytes: it must be started in 2600 mode. Records a marker and what it can read into RIOT RAM at `$0480` |
| `cart.cfg`, `cart2600.cfg` | ld65 layouts: header, ROM to `$FF7F`, signature filler `$FF80-$FFF7`, footer `$FFF8-$FFF9`, vectors |
| `sign.sh` | signs copies of `handoff` with your `sign7800` binary into a directory outside the repo (see Signing) |
| `a7800cart.py` | pure builders (standard library): the a78 header, the two empty carts, a raw `.bin` wrapped for the a78 slot, and the seeded footer cases patched into a copy of `handoff` (nothing per case is committed) |
| `empty-ff.a78`, `empty-00.a78` | no program: 4 KiB of one value; built by `a7800cart.py build`, called from `build.sh` |
| `header.inc` | the a78 header (`ROMSIZE` and `PAL` are set by the including source) |
| `regs.inc` | the addresses the carts use, each from public documentation |
| `probe.toml` | the result block for `tools/emuboot` |

## Result block (RAM `$1800`, 32 bytes)

| Offset | Meaning |
|---|---|
| 0 | stage: 1 hand-off reached, 2 five NMIs and five vertical-blank edges seen |
| 1-2 | vertical-blank edges counted by the cart, little endian (the frame counter) |
| 3-7 | A, X, Y, S (after the saving PHP, so entry S minus 1), P at the first instruction |
| 8 | MSTAT at the first instructions |
| 9-14 | INPT0 to INPT5 |
| 15-20 | SWCHA, SWCHB, CTLSWA, CTLSWB, INTIM, the timer status |
| 21 | NMI count |
| 22-25 | the tag `RBP1`, written after the samples and before stage 1: a host takes the block as the cart's only when it is there (a BIOS may leave its own data at `$1800`) |

`fallback2600` writes its record to RIOT RAM instead: `$0480` marker `$26`, then SWCHB, SWCHA, INTIM, the timer status, INPT0 to INPT5, and `$A5` at `$048B` when it has finished.

## Signing

The readme states no licence, so the tool is **not vendored, built or run in this repo**: whoever needs signed copies builds it from the Aminet source, and `sign.sh <sign7800> <outdir>` writes `handoff-signed.a78` to a directory outside the repo (`sign7800 -w`, then `-t` to verify; the 128-byte `.a78` header is allowed). The repo holds the unsigned carts only. Only the tool is used: no key material, BIOS image or dump is read, copied or written down.
