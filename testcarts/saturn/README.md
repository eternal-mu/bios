<!-- SPDX-License-Identifier: MPL-2.0 -->
# Saturn test disc

`build.sh [outdir] [--security-blob FILE]` builds `saturn-test.iso`, `saturn-play.iso` and `saturn-back.iso`, each with its cue (default `prebuilt/`, committed). Needs the SH cross toolchain (`build/toolchains.sh sh`: `binutils-sh4-linux-gnu` and `gcc-sh4-linux-gnu`, or the user-level extract in `~/.cache/reliabios/toolchains/sh`) and python3. Everything is assembled for the SH-2 (`-isa=sh2`), so an instruction the console lacks fails the build. Nothing here holds a BIOS, a game or console-maker code.

| Piece | What |
|---|---|
| `layout.py` | the one definition shared with `tools/saturnrun`: addresses, the result block, the register snapshot list, the BIOS function slots and call numbers. Generates the C header, the gas constants and the ld constants |
| `ip.S` | the initial program: the system-ID header, an empty licence area, the four per-region entry stubs (plain branches, so every register arrives untouched) and the common entry that records r0-r15, SR, GBR, VBR and PR |
| `start.S`, `probe.c` | the first-read program: word-sum self-check, register snapshot, vector table, then the call queue loop (no variable shifts or divisions: the SH-2 has no `shad`/`shld`) |
| `play.c` | the play disc's program (`saturn-play.iso`): what a running program does, in three boots with a soft reset between; its results are the play block (`layout.py`, `PLAY_WORDS`). The runner makes disc 2 of the set from disc 1: its own device field and data file |
| `back.c` | the return disc's program (`saturn-back.iso`): it records the hand-off state, leaves the machine busy, calls the BIOS's own screen, and on its second start records the state again (`layout.py`, `BACK_WORDS`, `BACK_STATE`) |
| `disc_lib.h` | what `play.c` and `back.c` share: register names, frame waits, SMPC and CD block commands |
| `build_disc.py`, `iso9660.py` | patches the first-read length and sum, writes a deterministic ISO 9660 image with the 16-sector system area, and the cue |

The program is written for this project (assembly and C, MPL-2.0). The disc's header names the project, not a console maker. The licence area (`0x100`-`0xDFF`) is zero: a console BIOS that checks it needs your own blob (`--security-blob`), which is never stored in the repo.

`prebuilt/` must equal a fresh build (`tools/saturnrun/tests/test_disc.py` rebuilds it when the toolchain is present and fails if it differs).
