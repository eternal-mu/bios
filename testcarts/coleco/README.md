<!-- SPDX-License-Identifier: MPL-2.0 -->
# coleco-calltest

A ColecoVision cartridge booted by tools/emuboot and CI. MPL-2.0. Written from the public header, RAM-map and jump-table pages alone;
it contains no BIOS code, data, logo or text. Its title lines are its own.

## What it does

At START_GAME it records the hand-off state in a result block in RAM (SP, AF, BC, DE, HL, IX, IY, I, R, IFF2), then runs the case block at `$9F00`: presets RAM, loads every register (the primed set too), calls one address,
stores the registers and SP after the call, and parks. With the case's context set to 1 the call runs inside the NMI handler instead. The default case calls RAND_GEN.
Markers: an OUT to port `$20` (`MARKER_PORT`, a build define): `$10` hand-off recorded, `$01` call starts, `$02` call returned. Layouts: the header comment of `calltest.S`.

## Files

| File | What |
|---|---|
| `calltest.S`, `cart.ld` | the cartridge source and linker script (8 KiB at `$8000`; header, code, case block at `$9F00`) |
| `build.sh` | builds `prebuilt/coleco-calltest.rom` (header `55 AA`: the BIOS starts the game at once) and `coleco-calltest-title.rom` (`AA 55`: the BIOS shows its title screen first) |
| `cases.toml` | 61 default cases: every jump-table slot and eight fixed-address entries, with the inputs the public documentation gives |
| `../../tools/cvcase/` | patches the case block: `cvcase.py ROM --call NAME --reg hl=0x7040 --preset 0x7040=35 -o out.rom`, or `--all cases.toml --outdir DIR` |
