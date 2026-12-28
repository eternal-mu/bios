<!-- SPDX-License-Identifier: MPL-2.0 -->
# Open Atari 7800 BIOS (6502)

An MPL-2.0-licensed replacement for the 7800's boot ROM: `7800 BIOS (U).rom` (NTSC, 4096 bytes at `$F000`) and `7800 BIOS (E).rom` (PAL), the file names the libretro ProSystem core reads from the system folder.
The NTSC image plays the reliaBIOS boot animation on MARIA; the PAL image does not (it hands off after 3 frames). Both test the cartridge footer, and start the cart in 7800 mode (or 2600 mode when the footer fails) through the cart's own reset vector. It does not verify the NTSC digital signature: it has no key, and the PAL BIOS has none either.

`bios.s` is the BIOS (about 1160 of 4090 bytes used on NTSC); `boot/gen_boot.py` writes the animation data at build time from `branding/`. The MARIA colours in the animation come from the generator's own colour-wheel model, an approximation.

| Path | What |
|---|---|
| `bios.toml`, `pins.toml`, `a7800.cfg`, `build.sh`, `bios.s`, `jingle.s`, `boot/` | manifest inputs, pinned symbols, ld65 layout, build, the BIOS, the animation generator and its tests |
| `../testcarts/a7800/` | the test carts (`.a78`) CI boots, and `a7800cart.py` (the data carts and the footer cases) |

**Boot length:** NTSC plays the animation at its full brand length (0.975 s, 90 frames) plus the hold, hand-off at frame 92. PAL plays no animation and hands off after three rising edges of the vertical-blank flag, about 3 frames, with the control write 29 cycles after the last poll.

**Boot sound:** NTSC plays the reliaBIOS jingle (`branding/jingles/converge.json`) on the two TIA channels, started on the animation's first record and faded out inside the hold; all six TIA sound registers are zero again before the hand-off. The data is written at build time (`branding/jingles/src/export.py`), the player is `jingle.s`. The falling line is channel 0, the climbing line channel 1; the late note, the third voice and the noise are left out (two channels). The TIA's pitches are coarse: the worst note is 18 cents off by the chip's formula (20 on the emulator's recording), without transposing. PAL shows no picture and stays silent. `vwait` polls in 6-cycle loops, so every path of the player costs a multiple of 6 cycles and the hand-off stays on the same cycle; `boot/test_jingle.py` measures that and compares the whole state with a run that never enters the player.

**2600 start:** the routine at `$0480` clears A, copies it to X, stores to the control register at `$0483`, then makes 42 stores through `$03+X`, with a fixed hand-off cycle count. The PAL carry at the hand-off is the carry of a compare of `$FFFA-$FFFF` with `$DFFA-$DFFF` (last byte first) made by the footer loader with the cart mapped and kept in `$78` across the wait, and `$0078` = `$43` and `$01F8` = `$FF` are left at the hand-off. The footer loader starts at `$2307`; the seven bytes before it at `$2300` load `$13`, store it to the control register and jump to `$FFC8`.

**Build:** `a7800/build.sh [outdir]` writes `a7800-ntsc.bin` (4096 bytes) and `a7800-pal.bin` (16384 bytes). `KEEP_ELF=<dir>` keeps the label files for `tools/romfix pin-check`.


## Checks

`./check.sh a7800` builds both images, compares them to `prebuilt/` and runs the pin, reproducibility and manifest checks; `./check.sh --emu a7800` boots the test carts on the pinned core (`tools/emuboot/README.md`).

Unit tests for the generator and the boot sound: `python3 -m unittest discover -s a7800/boot -p 'test_*.py'` (run by `check.sh`).

