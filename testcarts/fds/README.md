<!-- SPDX-License-Identifier: MPL-2.0 -->
# FDS test disks

Disk images (`.fds`: 16-byte header, then 65,500 bytes per side, no gaps or CRCs) for the CI boot check (`tools/emuboot`). Built by `build.sh` with ca65 and ld65 (6502, the RP2A03) into `prebuilt/`. No BIOS, game or console maker's asset, and **no licence message**: every disk uses the public licence-screen bypass.

| File | What |
|---|---|
| `fdsdisk.py` | the disk builder (tested): info block, file amount block, file blocks, a side, an image; knobs for the file count, the error-path faults (`nodata`, `swap`, truncation), `sides_of`, `file_offset` and `patch_file` (the boot check sets a fuzz disk's PARAMS with it) |
| `cases.py` | the case tables the data-driven disks carry: calls (load, info, write, errors), helper recipes (seeded fuzz), pad script, and the data files of each disk; one place for the names the checks print |
| `records.py` | the registry of disks and the layout of the result records; decodes a block into named fields; writes `tags.inc` for the 6502 sources |
| `probe.s`, `probe.cfg` | the `handoff` disk and its variants (`-D SOFT=1`: a second pass through the BIOS reset; `-D FILL=$A5`: RAM, PRG-RAM and VRAM filled first) |
| `common.inc`, `boot.inc`, `disk.cfg` | shared routines of the data-driven disks (records, sums), the bypass stub and the vectors, the linker layout |
| `calls.s` | interpreter of a CASES table: one disk call per case, A X Y P S, a region sum and the first bytes recorded (`calls-load`, `calls-info`, `calls-write`, `errors-*`) |
| `helpers.s` | seeded fuzz of the non-disk routines: a recipe per routine, Fletcher digests of registers, `$00-$0F`, `$F1-$FF`, RAM and VRAM over N cases |
| `save.s` | the `save` disk: writes one file and appends another; booted again from the disk it wrote, it loads both back (`tools/emuboot/fdssave.py` compares every byte) |
| `stack.s` | the `stack` disk: makes one disk call, or one run of a program's own load loop, with the parameters the runner asks for (`tools/emuboot/fdsstack.py` puts them at each place in the stack page and checks the result, the caller's bytes and every block of the disk) |
| `pads.s` | every pad read routine under scripted input, one digest per routine |
| `vectors.s` | the six `$0100` and eight `$0101` selector values, the watchdog service, and the cycle probes (the byte-transfer selector `$40` included) (a binary search over the one-shot timer reload) |
| `mkdisks.py`, `build.sh` | `gen` writes `tags.inc` and the variant list, build.sh assembles each variant, `build` puts the linked files on the disks |
| `test_*.py` | unit tests of the builder, the tables, the records and the disk structures (`check.sh` runs them) |
| `probe.toml` | the result block for `tools/emuboot` (system RAM `$0400`) |

## Disks

`save` and `stack` are not in the registry of compared disks (`records.py`): they judge themselves on each core in `./check.sh --emu fds`.

| Disk | Program | What |
|---|---|---|
| `handoff` | `probe.s` | the entry state, sums of RAM and PPU, five NMIs through selector `$C0`, three timer IRQs through `$0101 = $C0` |
| `fill-a5`, `fill-5a` | `probe.s -D FILL` | the dirty-state run: fill everything, reset through the BIOS, record the state |
| `reset-53`, `reset-ac`, `reset-bad-flag`, `reset-bad-type`, `reset-no-flag` | `probe.s -D SOFT` | a game-requested soft reset with `$0102` and `$0103` set, the state recorded at the second entry |
| `calls-load`, `calls-info`, `calls-write` | `calls.s` | LoadFiles list shapes, file types and load windows; GetDiskInfo, CheckDiskHeader and the count routines; AppendFile and WriteFile with read-back |
| `errors-{ok,order-swapped,missing-data,truncated,count-too-high,count-low}` | `calls.s` | the same load cases against a disk with one faulted file or file count |
| `boot-{wrong-side,no-disk,damaged-info}` | `probe.s` | two-side images (side A cannot boot) or an ejected drive: the emulator ejects, changes side and inserts by the frame |
| `helpers` | `helpers.s` | `PARAMS` (seed, cases, call mask) is a boot file patched per run |
| `pads` | `pads.s` | one window of 16 frames per routine; the script is `cases.PAD_SCRIPT` |
| `vectors` | `vectors.s` | selectors, watchdog, cycle probes |

The data-driven disks put their program at `$6000`, their table at `$7000` (`PARAMS` at `$7800`), the vectors at `$DFF6` and the PPUCTRL file last, then a stall file (ID `$30`) the BIOS reads past, then the data files with IDs from 5 that the cases load.

## How `handoff` boots
The disk's info block says boot read file code 2: the files with IDs 0, 1, 2 load, in that order: the probe into PRG-RAM, the vectors (`$DFF6-$DFFF`: NMI 1, NMI 2, NMI 3 = the bypass stub, RESET = the probe, IRQ), and a one-byte file loaded **to PPUCTRL**, which enables NMIs. A fourth file (ID `$30`, not a boot file) is only read past, so the BIOS is still loading when the NMI arrives; selector `$C0` sends it to the stub, which puts the cart's NMI handler in the vector, sets `$0102 = $35` and `$0103 = $AC`, and jumps through `$FFFC`: the BIOS reset sees the flags and jumps through `$DFFC` to the probe.

## Result block (system RAM `$0400`)

Every disk: byte 0 stage (1 started, 3 finished), 1-2 NMI count, 3 records written, 4 the tag of the case in progress (names a hang). Then `$0410`+: records of 16 bytes (a tag, 15 fields; `records.py` `RECORD_FIELDS`), at most 54, so `$0780-$07FF` stay free for the load-window cases.

The `handoff` disk uses its own layout:

| Offset | Meaning |
|---|---|
| 0 | stage: 1 the entry state is recorded, 2 five NMIs counted, 3 three timer IRQs counted too |
| 1-2 | NMI count (little endian, wraps) |
| 4-8 | A, X, Y, P, S at the first instruction of the game's reset vector (S before the saving `PHP`) |
| 9, 10, 11 | NMI count (saturating), timer IRQ count (saturating), NMI 1 or NMI 2 taken (not expected) |
| 12 | the pass of a `SOFT` run (1, then 2) |
| `$10-$10F` | copy of `$00-$FF` at entry |
| `$110-$20F` | copy of `$0100-$01FF` at entry |
| `$210-$22F` | Fletcher-16 sums: OAM; CHR-RAM in eight 1 KiB parts; the four nametables; `$0200-$02FF`; `$0300-$03FF`; PRG-RAM `$6400-$DFFF` |
| `$23A-$259` | palette, `$3F00-$3F1F`, raw |
| `$25C-` | the soft-reset record (`SOFT` disks): A X Y P S, `$0100-$0103`, a copy of `$00-$FF`, sums of the stack above S, `$0200`, `$0300` |

The programs read only state a program can read; none reads `$E000-$FFFF`. Their IRQ handlers call the BIOS's Delay131 (`$E149`) when the DRAM refresh watchdog fires, as the public programming guide does.

**Design notes.** CI (`tools/emuboot`) boots `handoff.fds` on FCEUmm and checks its result block; the other disks are inputs for running by hand or with a host that reads their records. On FCEUmm and Mesen each runs to its last stage when run that way. Choices in these sources:
- The disks' NMI selector is `$80` (not `$C0`): `$00` is valid only inside VINTWait, and the BIOS's wait handler corrupts the stack elsewhere. The vectors disk tests selector `$00` through VINTWait.
- The low-level disk routines need `$04` (the stack pointer saved at the entry of a public call) set before a direct call: `calls.s` writes `$FB` there before each case.
- FetchDirectPtr reads the pointer from its caller's caller, so its helper case goes through a wrapper trampoline (`tramp2`, inline value 2); the shape check does not expect inline bytes at its call site.
- CounterLogic runs with A and Y above X (A/Y in `$12-$13`, X = `$10`), so the loop never wraps over page zero. The Random probe uses X = `$70`. The probe's record pointer is `$2E-$2F` (`$10-$13` are fuzzed by Random and CounterLogic, `$22-$29` belong to `calls.s`; a test checks that no probe variable overlaps it).
- The IRQ selector tests: `$40` is driven through a waiting routine; selectors below `$40` run with a one-shot timer and `$0100` = `$80`, so the NMI handler (which acknowledges `$4030`) ends the interrupt storm.
- Dropped: the size-0 file case and four low-level info cases (they read past the block or do not return a stable record).
- Mesen's strict drive stalls `errors-truncated` and `errors-count-too-high`: `DiskSpec.skip_cores` skips them on Mesen, with the reason noted. Mesen has no pure eject: its switch-side action (R) ejects, then inserts the other side after 120 frames; the no-disk, wrong-side and damaged-info disks are driven that way. Each boot uses a unique disk file name, because Mesen keys saved disk edits by file name.
- **Missing records.** A record the disk never wrote is a failed check: nine helper checks had passed vacuously because their records went to a clobbered pointer. The interpreter gained `vsync` (rendering off, two vblanks), `sumbytes` (digest the first N bytes at an address), `regmask` and `zpclear` (scratch the routine documents: masked, not compared). The VRAM helper recipes prefill the nametable or pattern range they digest and sync to vblank before the call, so the boot screen's leftovers and the PPU read buffer are not digested. `UploadObject` is now driven with draw, hide and early-out structures.
- Frame budgets are per suite in `records.py` (calls 16000, write and errors and helpers 4000, vectors 1500).

Not covered: the write-protect tab (a `$4032` bit the cores do not let a script set).
