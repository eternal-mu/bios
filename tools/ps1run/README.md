<!-- SPDX-License-Identifier: MPL-2.0 -->
# ps1run: the PlayStation BIOS runner

Python 3.10+, standard library only. Drives the Beetle PSX and PCSX-ReARMed libretro cores headlessly through `ctypes` (the host in `tools/emuboot/libretro.py`) and judges what a 512 KiB BIOS image does with the test disc of `testcarts/ps1/`, with the lid open and with an unreadable disc. Both cores are pinned in `tools/emuboot/pins.toml`, built from source on first use and only ever test tools. A third, `rearmed-drc`, is PCSX-ReARMed with its recompiler, at a commit of its own: only the checks marked `drc` run on it. `PS1RUN_BEETLE`, `PS1RUN_REARMED` and `PS1RUN_REARMED_DRC` override them. Tests: `python3 -m unittest discover tools`.

## Boot sound

`run_jingle.py` records the boot jingle on each core and compares the hand-off with the same image muted (`ps1/README.md`, "Boot sound").

## Commands

```
ps1run.py self-test --bios <image> [choice]                           the image alone, against what the documents promise
ps1run.py run --bios <image> [--core C --region R] [--disc none]      one boot: hand-off frame and time, or the BIOS's own screen
choice: --core beetle|rearmed|rearmed-drc|all  --region na|eu|jp|all  --suite a,b|all  --only <part of a check name>  --seed S  --fuzz N  --jobs N
```

A cell is a core and a region. The total is checks times cells, whatever the image does: a check that hangs, an image that never hands off and a core that crashes are all failures. Output is a verdict: the check's name, then per failing cell how many inputs were wrong (or differ) and their numbers. No value, address or error text read from an image is printed. Exit 0 only if nothing failed.

## Suites

| Suite | What it checks |
|---|---|
| handoff | the disc's program runs, loaded whole, with the stack and global pointer its files ask for |
| state | what the program finds: RAM size, vectors, kernel tables, devices; the register snapshot is recorded only |
| calls | every documented A0h, B0h and C0h entry, with seeded inputs (`calls.py` is the list and says how each is judged) |
| events | open, enable, deliver, test, wait, close; callbacks; timer and card sources |
| threads | open, change, close, the register file of each |
| card | files on the memory card (checked against the card's own bytes), sectors, completion events |
| pads | the buffers, both pads every vertical blank, the halfword forms |
| cdfiles | open, read, seek, directory, sector reads, loading and running a program |
| exceptions | syscalls, break, overflow, interrupt handlers |
| nodisc | lid open and unreadable disc: a screen, that stays, and a disc put in later boots |

Every check after hand-off starts with the default interrupt exit hook put back (`ResetEntryInt`, `B0:18h`), as a program does. Some checks judge
no image, because the call they make never returns where programs run (`GetSysSp`, a second `_96_init`): they are listed as `SKIP ... not judging`, neither run nor counted.

Only what psx-spx promises is judged. Where the documents are silent or contradict each other, the answer is recorded and not judged. A value that is the image's own (a handler's address, where a table is) is checked for what it does.

## How it runs

The test program (`testcarts/ps1/probe.c`) copies the machine's state into a result block and then performs the calls queued by the runner (`testcarts/ps1/ps1layout.py` is the one definition of every address). One boot per cell is saved at hand-off and restored before every check, so no check sees another's leftovers; the checks that start at power on get their own process. Some of those use a disc that differs in what starts it (`ps1mkdisc.variants`), swapped in after the test disc so the core loads it; a check only one core can run names it. Cells run in parallel.

## Limits

- Calls run one per frame at least, so anything an image clears at the next vertical blank (the low level card events) is checked with a callback.
- Frame granularity: the hand-off frame is the first frame after which the program had written its result block.
- The emulators are not the console: a check that depends on a core's accuracy says so in its source.
