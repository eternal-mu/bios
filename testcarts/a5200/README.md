<!-- SPDX-License-Identifier: MPL-2.0 -->
# 5200 test carts

Raw 16 KiB cart images (`.a52`, `$8000-$BFFF`, the core maps a 16 KiB image there) for the CI boot check (`tools/emuboot`). Built by `build.sh` with ca65 and ld65 (NMOS 6502) into `prebuilt/`. No BIOS, game or console maker's asset.

| File | What |
|---|---|
| `vectors.s` | one source, five variants: `vectors` (entry probe and vector exerciser), `vectors-nmi` (no IRQ source: the NMI side only), `vectors-sysvbl` (an immediate VBI handler chaining to SYSVBL), `diag` (`$BFFD` = `$FF`), `diag-minimal` (entry record only) |
| `probe.s` | one source, nine variants selected by `-D`: `vbi-shadow`, `vbi-attract`, `vbi-exits`, `dli-osdli`, `dli-custom`, `irq-timers`, `irq-other`, `keys`, `pots`. Each writes a stage byte at `$0400` (1 hand-off, `$FF` done, `$60+i` for the OSDLI start-value stages (eleven)) and a TLV log from `$0500` |
| `tags.inc` | the log's tag equates; a tag with bit 7 set carries an approximate value |
| `cart.cfg` | ld65 layout with the header bytes: PAL flag `$BFE7`, title `$BFE8` (20), year `$BFFC-$BFFD`, start `$BFFE` |
| `regs.inc` | the addresses the carts use, each from public documentation |
| `probe.toml` | the result block for `tools/emuboot` (state source) |

## Result block (RAM `$0400`)

| Offset | Meaning |
|---|---|
| 0 | stage: 1 hand-off reached, 2 DLI and VBI fired 5 times, 3 timer 1 fired 5 times too |
| 1-2 | frame counter (deferred VBI count, little endian) |
| 3-7 | A, X, Y, S (after the saving PHP, so entry S minus 1), P at the first instruction |
| 8, 9, 10, 11, 12 | DLI count, timer 1 count, keypad count, last keypad code, immediate VBI count (`vectors-sysvbl`) |
| `$10-$2B` | copy of `$0200-$021B` at entry |
| `$30-$48` | copy of `$00-$18` at entry |

The probe carts' log (`probe.s`): each entry is tag, length, bytes; the end is tag `$00`. Handler entry registers that depend on where the cart was interrupted are logged as zero.

Titles: `RELIABIOS PROBE`, year `73`. `build.sh` rebuilds everything; the first five carts are unchanged, byte for byte.

`check.sh` boots only `vectors.a52` (the `probe.toml` entry). The other carts in `prebuilt/` (the `vbi-`, `dli-` and `irq-` variants, `keys`, `pots`, `diag`, `diag-minimal`, `vectors-nmi`, `vectors-sysvbl`) are built here but not run by `check.sh`.
