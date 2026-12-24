<!-- SPDX-License-Identifier: MPL-2.0 -->
# PlayStation BIOS: design

Source: public documentation (psx-spx).

## Images and links

- One 512 KiB image. `_reset` at `BFC00000h`; date at `+100h`, maker string at `+108h`.
- **ROM part** (reset, boot sequence, boot picture, pads and memory cards, tables to copy, fonts): linked at `9FC0xxxxh`, runs cached from
  ROM. `src/io/` is there because RAM below the stacks has no room for it; its variables are in `.bss` like the rest, and it has no
  initialised writable data.
- **Resident part** (everything a program can call): linked at `80000500h`, copied from ROM at reset.
- Calls between the two cross a 256 MiB segment, so the whole image is built with `-mlong-calls`.

## RAM (first 64 KiB)

| Address | Holds |
|---|---|
| `00h` | copy of the exception vector (for code that follows a null pointer) |
| `60h` | RAM size in MiB |
| `80h`, `A0h`, `B0h`, `C0h` | four-instruction jumps into the resident part |
| `100h`-`157h` | table of tables |
| `180h` | SYSTEM.CNF argument text |
| `200h`-`4FFh` | A0h table (C0h words) |
| `500h`-`BFFFh` | resident code, data, B0h and C0h tables, FCBs, DCBs (link fails past `C000h`) |
| `C000h`-`CFFFh` | boot stack |
| `D000h`-`DEFFh` | exception stack |
| `E000h`-`FFFFh` | kernel memory (`B0:00`): ExCB, PCB, TCB, EvCB |

## Kernel tables

- A, B and C tables are RAM words; a call vector jumps to `table[t1]`. Past the end jumps to 0.
- Every slot starts as a stub that records `(table, number)` and returns 0. Documented halts stay halts.
- Each part fills its own slots from its own `...Install()` function.
- Exceptions save the full register file into the current TCB (`PCB -> TCB`), run the four chains on the exception stack,
  then the exit hook, then restore from whichever TCB is current. A thread switch only changes the PCB.
- Syscalls are a chain element at priority 0, so programs may patch around it.
- Programs also write into the kernel's code. The places they write are at fixed offsets: the exception entry
  (`vectors.s`, offsets from the exception handler), the block behind `ChangeClearPAD` (`patch.s`, placed by `bios.ld`, other
  resident code between the pieces) and the first two loads of `GetConf`. `bios.ld` fails the link if one moves.
- The kernel never uses `gp`. Its exception entry clears it, so callbacks run from an interrupt do not see the program's; a program's own
  `DeliverEvent` leaves it alone.

## Which file holds what

| Part | Files |
|---|---|
| Kernel | `src/reset.s`, `src/kernel/`, `include/kernel.h`, `include/hw.h`, `bios.ld`, `build.sh` |
| CD and boot | `src/cd/` (driver, ISO 9660, files and devices), `src/boot/`, `gen_boot.py`, `gen_kanji.py`, `include/cd.h`, `fonts/` |
| Pads and memory cards | `src/io/` (pads, card sectors, `bu:` device), `include/io.h` |

- `build.sh` compiles every `.c` and `.s` under `src/`, so a new file needs no edit there; `bios.toml` `sources` lists
  them all and `test_sources.py` fails on a missing one.
- Interfaces: a device is a documented DCB added with `AddDrv` (`B0:47`); card and CD completion go out as events
  (`DeliverEvent`); interrupt work is a chain element (`SysEnqIntRP`).
- Hooks the pads and cards code fills: `io_install` (slots and state at boot) and
  `card_add_device` (the `bu:` device). Both are weak and empty until then.
- The kernel's vertical blank element sits at priority 1 and acknowledges the interrupt unless `ChangeClearRCnt(3, 0)` says not to; the pads
  and cards element sits at priority 2, and `ChangeClearPAD` says whether it acknowledges.
- The drive (`src/cd/cdrom.c`): a command the caller waits for is polled with the drive's lines masked; `CdAsyncSeekL` and
  `CdAsyncReadSector` leave a request that the priority-0 element finishes (`cd_service`), and a polled command waits for it first. The
  element acknowledges any drive interrupt, asked for or not. The second element is only the DMA's place: the transfer is polled.
- While a request is under way `CdGetStatus` and the file calls wait for it; the `CdAsync` calls return 0.
- A device driver returns 0 for success from `open`, `close`, `erase`, `undelete`, `rename`, `format`, `cd` and `testdevice`; the `B0` call
  turns that into the program's answer. The built-in `cdrom` and `bu` devices follow the same convention.
- SYSTEM.CNF, ISO 9660, the frame maths and the glyphs are tested on the host (`ps1/test_*.py`). The C library and heap
  have no host tests yet: `tools/ps1run` judges them, as it does all behaviour.

## Boot order

reset (cache, memory control, RAM clear) → copy resident part, vectors, tables → devices → drive region (the video clock's
where the drive names no Europe) → video mode →
animation (drawn from a vertical blank chain element), and behind it the drive's start → read `SYSTEM.CNF` → `SetConf` →
load the program → wait for the picture to finish → hand-off state → `Exec`.

`_boot` comes back in at `warm_entry` (`reset.s`): the same order, with a blank screen, and the boot file name, arguments and
SetConf values it holds instead of `SYSTEM.CNF`'s.
