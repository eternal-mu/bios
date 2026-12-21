<!-- SPDX-License-Identifier: MPL-2.0 -->
# Open Famicom Disk System BIOS (6502)

An MPL-2.0 8 KiB replacement for `disksys.rom`, the file FCEUmm, FCEUX and Mesen load from the system folder. It plays the reliaBIOS boot animation, reads the disk's boot files into RAM and VRAM,
hands off to the game's reset vector at `$DFFC`, and owns the NMI, IRQ and reset vectors, the zero-page mirrors, the `$0100-$0103` vector controls and the 48 routines disk programs call at fixed addresses (`$E149-$EC22`).
The image builds to 8192 bytes, plays the boot animation, loads the boot files and hands off, and serves the disk routines and helpers.

| File | What |
|---|---|
| `bios.toml`, `build.sh`, `fds.cfg`, `gen_layout.py`, `pins.toml` | manifest inputs; build through `build/6502.mk` with `CPU=6502`; the linker template and its generator (one fixed-address segment per `pins.toml` entry); the fixed addresses checked against the ld65 label file |
| `bios.s`, `regs.inc`, `core.s`, `helpers.s`, `disk.s`, `boot.s`, `boot/gen_boot.py` | the BIOS: reset and interrupt entries, delays and rendering switches (`core.s`); VRAM, OAM, pad, keyboard, random, counter, fill and tileset helpers (`helpers.s`); the drive engine and the disk calls (`disk.s`); the boot animation and the prompts (`boot.s`, its tables generated into the build's temp dir by `gen_boot.py` from `branding/`, never committed); the register names and temporaries |
| `prebuilt/disksys.bin` | the committed image (8192 bytes), checked against a fresh build by `check.sh` |
| `../testcarts/fds/` | the test disks (`.fds`), their builder and the result block read by `tools/emuboot` |

Toolchain: cc65 (`ca65`, `ld65`), zlib licence. `build/toolchains.sh 6502` finds it (`sudo apt-get install cc65`, `brew install cc65`, or a user-level `.deb` extract).
`fds/build.sh <outdir>` builds the image (8192 bytes); `KEEP_ELF=<dir> fds/build.sh <outdir>` also keeps `disksys.lbl` for `python3 tools/romfix/romfix.py pin-check --pins fds/pins.toml --elf <dir>/disksys.lbl --image <outdir>/disksys.bin`.

**Boot length:** the boot animation at its full brand length (0.975 s, `branding/options/src/make_options.py`; 85 frames with the hold) plus a 0.42 s hold (25 frames, so the hand-off lands on a fixed frame), played before the drive is touched, with NMIs off so no game vector is reached early; the disk load follows, then the first boot idles 323 frames (5.38 s, display on, driven by two counters through the counter helper) before the hand-off. The hand-off of a soft reset has no wait. Nothing of the protocol, its request sequence or the watchdog is cut, so the animation is not compressed.

**Boot screen:** the reliaBIOS mark (the brand's eight bars growing, 1 unit = 1 pixel) and wordmark in Press Start 2P, palette P2 mapped by `gen_boot.py` to the nearest console colours (ground, mark, accent and word colour, the word stepping through four ramp colours); prompts are five 16-tile lines in the same font. No console maker's logo, font, text or jingle on screen; the `*NINTENDO-HVC*` disk-info string is an interop constant the BIOS compares for compatibility, never shown.

**Drive notes:** every block is read through the byte-transfer IRQ (selector `$0101` = `$40`); the gate comes down at the start of the next block, so a byte-timed drive (Mesen) sees it for over one byte time. A write waits in the gap, flag by flag, lays the mark where the old one was and lets the drive write the CRC; a block-stepping drive (FCEUmm) gives no flags in the gap, and each wait ends at its first time-out. The reset path reads `$4030` once after its `$4025` write that stops the motor: a load cut short by a bypass NMI leaves the byte-transfer flag set on Mesen's drive, and the read clears it for good.

## Checks

`./check.sh fds` builds the image, compares it with `prebuilt/`, runs the pin-check, the reproducibility check and the manifest check. `./check.sh --emu fds` boots the test disks (`testcarts/fds/`) on the pinned FCEUmm and Mesen through `tools/emuboot`. Unit tests for the generators: `python3 -m unittest discover -s fds -p 'test_*.py'`.
