<!-- SPDX-License-Identifier: MPL-2.0 -->
# Open Atari 5200 BIOS (6502)

An MPL-2.0-licensed 2 KiB replacement for `5200.rom`, the file the libretro a5200 core and Atari800 load from the system folder. It plays the reliaBIOS boot animation with the cart's own name and year
below it, starts the cart through `$BFFE`, and owns the NMI and IRQ vectors, the page-0 shadows, the 14 RAM vectors at `$0200` and the character set at `$F800`.
Status: the image is built and committed (`prebuilt/5200.bin`, 2048 bytes, 1008 of the monitor's 1018 bytes used).

**Boot length:** the boot animation at its full brand length (the last change on frame 59, 0.975 s, from `branding/options/src/brand_core.py`) plus a 30-frame (0.5 s) hold, then two more frames to write the hand-off colours: hand-off at frame 92 of the BIOS's own count, about 1.5 s.

**Space:** the monitor has 1018 bytes, 10 free. The character set is the whole shared font (`boot/charset_check.py` fails the build otherwise); the 1.0.3 list costs were paid by sharing one growth table between the two equal-width bars (within a pixel), dropping the table's repeated last entries, laying the word's rows one after another (one list address), and one copy loop for the final list's head and tail. The title is built from small tables: three row buffers of left-fill glyphs for the four bars (ANTIC mode 2, a glyph per pixel of growth), the brand's proportional wordmark as a 2-bit bitmap (mode D), and the cart's title and year in mode 7. The animation runs as the deferred VBI step (`$0204`) so it never tears, and the vector is put back to XITVBL before hand-off. The title uses RAM only inside `$3000-$31FF` plus the display list at `$2000`.

**Boot sound:** none. The smallest two-line player for the boot jingle (the falling and climbing lines at one volume, no fade, silence after, one call) assembles to 65 bytes and the monitor has 10 free: 55 bytes short.

**After hand-off (1.0.1):** the interrupt paths take fixed cycle counts (the default vertical blank 361 cycles from the NMI to the deferred vector, the DLI entry 23, the IRQ routes 41 to 81, BRK 84). The title list keeps one DLI line, switched on just before hand-off, so a cart that never replaces the list still gets the default DLI each frame (it steps PCOLR0 and COLPF0). Title RAM is rebuilt in these classes: `$1000-$1036` and `$1100-$1136` hold a fixed non-zero fill, the word's bitmap sits in `$391D-$39FF`, the cart's title and year in `$3C80-$3CA7`, so `$300D-$38B3` no longer varies by cart. Hand-off lands about 29 cycles later than 1.0.0 (38 for the longer vertical blank, 10 less in the tail).

**Hand-off:** our chosen hand-off state, not a claim that it matches any other BIOS: A = `$02`, X = `$FF`, Y = `$1B`, Z and C set, RTCLOK low `$FF`, colour shadows zero except COLOR1 `$0F` and PCOLR0 `$1D`, display list `$2000`, DMACTL `$22`, NMIEN `$C0`.


**Hand-off display list (1.0.3 to 1.0.5):** the animation runs on its own list at `$2000`; at the end of the title the BIOS writes over it the list ANTIC keeps at hand-off: 3 blank entries of 8 lines, one load-memory-scan mode D entry at `$3000`, one with the display-list interrupt flag, 78 plain mode D entries (80 lines, 40 bytes each, ending at the title text at `$3C80`), two plain 16-line text entries, and a jump-and-wait-for-vertical-blank back. No entry carries the vertical-scroll flag; the picture behind it is whatever the animation left (the BIOS's own, by design). The position of the DLI line and one `NOP` before the colour shadows were chosen so that a probe cart with DMA off sees the same hand-off state as on 1.0.2.

**Checks:** `./check.sh a5200` builds the image, compares it with `prebuilt/`, runs the pin check, the reproducibility check and the manifest check; `./check.sh --emu a5200` boots the test carts (`testcarts/a5200/`) on the pinned headless core.
