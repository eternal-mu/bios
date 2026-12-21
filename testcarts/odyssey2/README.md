<!-- SPDX-License-Identifier: MPL-2.0 -->
# odyssey2-calltest

A 1 KiB Odyssey² / Videopac cartridge (loaded at `$400`) booted by tools/emuboot and CI. MPL-2.0. Written from the public vector and routine
documentation alone; it contains no BIOS code, data, logo or text and draws nothing on screen.

## What it does

Reset enters `$400`, which sets stage 0 and either calls `init` (direct build) or jumps to `selectgame` (select build, which needs a key). At the `$408` hook it records the key, loads one
case from the case block in `$7C0` (internal and external RAM presets, the timer, the interrupt enables, the flags, the eight registers of bank 1, then A), calls or jumps to one BIOS address, and parks while counting frames.
Stage cells in external RAM: `$10` stage (1 entered, 2 call started, 3 returned), `$11` frame ticks, `$12` the key at the hook, `$13` build. A case that never returns (`selectgame`, the bank routines) arrives
at the `$408` hook again with stage 2 recorded, and that counts as returned. The program runs in register bank 1, because the BIOS's interrupt code owns bank 0. Layouts: the header of `calltest.a48`.

## Files

| File | What |
|---|---|
| `calltest.a48` | the cartridge source (assembled with `build/8048.mk`; select build with `-D SELECT=1`) |
| `build.sh` | builds `prebuilt/odyssey2-calltest.bin` and `odyssey2-calltest-select.bin` |
| `cases.toml` | default cases: every callable pinned entry with the inputs the public documentation gives, and the list of pins that are not called |
| `probe.toml` | the result block for `tools/emuboot` (stage and ticks in system RAM) |
| `../../tools/o2case/` | patches the case block and the `call`/`jmp` at `$7F0`: `o2case.py ROM --call multiply --reg r2=12 --reg r3=13 -o out.bin`, or `--all cases.toml --outdir DIR` |

The cartridge offers three hook addresses: `entry` (`$400`), `start` (`$408`) and `case_return` (`$7F2`) addresses (label list: `KEEP_ELF=DIR build.sh`), where the whole 8048 state can be read; the cartridge does not copy registers out.
`tools/o2case/tests/test_cart_sim.py` runs it with the skeleton BIOS in `tools/mcs48sim`.
