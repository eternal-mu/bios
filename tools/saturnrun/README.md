<!-- SPDX-License-Identifier: MPL-2.0 -->
# saturnrun: the Sega Saturn BIOS runner

Python 3.10+, standard library only. Drives the Beetle Saturn libretro core headlessly through `ctypes` (the host in `tools/emuboot/libretro.py`) and judges what a 512 KiB BIOS image does with the test disc in `testcarts/saturn/` and with no disc. Tests: `python3 -m unittest discover tools`.

## The two cores

Both are libretro cores used only as test tools, pinned in `tools/emuboot/pins.toml` and built from source on first use (`provision.ensure_core`). What differs between them is in `cores.py` and nowhere else.

| | Beetle Saturn (`beetle`) | Yaba Sanshiro (`yaba`) |
|---|---|---|
| pin, licence | `beetle_saturn`, GPL-2.0-or-later | `yabasanshiro`, GPL-2.0-or-later |
| BIOS file in the system folder | `mpr-17933.bin` (North America and Europe), `sega_101.bin` (Japan) | `saturn_bios.bin`, with the core's stand-in BIOS option off |
| video | software | pinned build: OpenGL only, an offscreen EGL context (`yaba.py`), software rendering is enough; patched build: software |
| work RAM | the libretro memory API | the symbols of the built library (`nm`), so a stripped build will not do |

`self-test` and `play` run both unless `--core beetle|yaba|<core.so>` or `SATURN_CORE` names one; with both, each check is prefixed with its core. `run` takes one core (Beetle unless said otherwise). `SATURN_YABA_CORE` names another build of Yaba Sanshiro. The cores' own logs are silenced (`SATURN_VERBOSE=1` shows them), and every boot is a forked child.

**The patched second core.** The pinned build keeps nothing written to backup memory, so saves are not judged on it. A build of the same commit with software video and the save memory exposed (what a player's front end runs) is used instead when `SATURN_YABA_CORE` names it or it sits at `yabasanshiro-patched/yabasanshiro_libretro.so` in the emulator cache (`~/.cache/reliabios/emu`, or `RELIABIOS_EMU_CACHE`); its symbols must be kept. Saves are judged on whatever build hands its backup memory to the host. The patches are not part of this repo, so a fresh machine and CI run the pinned build.

A check a core cannot judge (`cores.py`) reads `NOT JUDGED` with the reason, whatever it saw: it is never a pass and never a failure.

### Where the cores differ

| Behaviour | Beetle Saturn | Yaba Sanshiro | The hardware documents say |
|---|---|---|---|
| where the slave SH-2 starts after SSHON | the reset vector's PC | `0x20000200` | the reset vector (Beetle); the image branches to reset from `0x200` |
| CD file information transfer | any width the data port takes | 16-bit reads at `0x25898000` only | 16 or 32 bits (Beetle); the image reads it 16 bits at a time |
| a byte written to internal backup memory | reads back | pinned build: reads back as 0; patched build: kept | it is kept (Beetle); saves are not judged on the pinned build |
| disc change while running | tray control and playlists | none | not judged on this build |
| the console's area | from the disc, fixed for the session | from the disc | not a hardware matter |

## Commands

```
saturnrun.py self-test --bios <image> [--fuzz N --seed S --calls all|none|a,b]   the image alone against documented values
saturnrun.py play --bios <image>                                                  the play disc and the return disc
saturnrun.py run --bios <image> [--disc <cue>|none] [--frames N]                 one boot: hand-off frame and time, or the BIOS's own screen
```


## What each check covers

| Group | Checks | Judged against |
|---|---|---|
| handoff (5) | the initial program's entry runs (after the BIOS's security and region checks), the first-read program starts and the result block is ready, the first-read program was loaded whole (word sum), SP equals the header's Stack-M, VBR is the work-RAM vector table; the frame and time of the hand-off are in the note | the disc and the SH-2 conventions |
| state (12) | error vectors and vectors 0x40-0x7F point at code, every BIOS function slot (9) points at code, the SMPC command register is idle | the documented BIOS interface |
| calls (8) | per call (6 judged, then "every call returns" and the clock change), N generated inputs: a handler set reads back (a null handler resets to a default that is code), the stored SCU mask follows `set` and `(old & and) | or`, the clock change stores its mode, every call returns (a stuck call is named) | the documented meaning of each call |
| nodisc (3) | 900 frames without stopping, a picture by frame 600, the picture changes | the BIOS's own screen |

`self-test` is 28 checks, a fixed total: a BIOS that never hands off fails all of them. The priority-table call has no documented outcome to judge alone, so it is only recorded.

## `play`: a running program

Thirteen checks on the play disc (`testcarts/saturn/play.c`), one program over three boots, apart from the 28 of `self-test`: interrupts run its V-Blank function; disc reads under them return the disc's data; a file saved to backup memory reads back; the slave starts and runs beside them; its mask calls leave the stored mask, and the master's next change builds on its own value; the routines at the three fixed ROM longwords (`0x5E4`, `0x5E8`, `0x5EC`) come back with r8-r15 and PR kept; a soft reset (the SMPC's NMI request) starts the disc again with the power-on clear memory kept; after it the slave is off, interrupts are masked and work again, and the file is still there; the runner opens the lid and changes discs, first to the wrong one of the set, which the program refuses, then to the second, which it reads; a last reset starts the second disc.

## `play`: the way back into the disc

Six more checks, on the return disc (`testcarts/saturn/back.c`), part of `play`. The program leaves the machine busy (second CPU, DMA, sound, 352 dots, its own vector table) and calls the BIOS's own screen (`SYS_EXECDMP`) while the runner holds A, B, C and Start: for five seconds nothing may change, nor when they are let go. A fresh press of Start must then start the disc again, and the second start must give the program what the first did: registers at the entry; interrupt, on-chip, SCU, SMPC, CD and system-area state; video and sound (with the picture); work RAM. Interrupts, the second CPU and a disc read must work afterwards.

## The disc and the queue

The disc program (`testcarts/saturn/probe.c`) copies the register snapshot and the vector table into a result block in high work RAM, then waits on a command queue the runner fills (`layout.py` is the one definition of every address). Each entry is a call number and arguments; the disc performs it through the BIOS function slot and writes four result words back. One boot serves the whole fuzz, and a call that never returns is caught by a per-batch frame limit. The runner writes RAM behind the CPU's cache, so the disc reads the queue through the cache-through mirror.

## Disc licence area

A console BIOS checks the disc's licence area, which this repo does not hold: build a second disc with `testcarts/saturn/build.sh <dir> --security-blob <file>` and set `SATURN_DISC_DIR` to it.

## Limits

- The SCU interrupt mask register is write-only (it reads zero), so the mask checks read the BIOS's stored copy.
- The checks are what the free SDKs document; a field marked only "recorded" is not judged.
- Frame granularity: the hand-off frame is the first frame after which the entry had run, so entry and ready usually share a frame.
