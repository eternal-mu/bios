<!-- SPDX-License-Identifier: MPL-2.0 -->
# Open Atari Lynx boot ROM (65C02)

An MPL-2.0-licensed 512-byte replacement for `lynxboot.img`, the file the Beetle Lynx core needs before it starts any cart. Its whole job: read the cart's
encrypted loader, decrypt it, store it at `$0200`, jump there. No game-callable services, no boot screen, so no boot delay (the repo's boot-length rule, `CONTRIBUTING.md`).
No boot sound either: the jingle goes with a startup picture, and there is none (`branding/jingles/README.md`).

| File | What |
|---|---|
| `../testcarts/lynx/` | the signed probe carts |
| `boot.s`, `prebuilt/lynxboot.bin` | the ROM (ca65, 65C02) and its 512-byte image, installed as `lynxboot.img` |
| `bios.toml`, `build.sh`, `lynx.cfg` | manifest inputs, build (`build/6502.mk`: ca65 + ld65), linker layout: 504 bytes of code and data, 6 vector bytes, `$FF` fill |

Toolchain: cc65 (`ca65`, `ld65`), zlib licence. `build/toolchains.sh 6502` finds it (`sudo apt-get install cc65`, `brew install cc65`, or a user-level `.deb` extract).
There is no `pins.toml`: the fixed addresses are the vectors and the two entry points at image offsets `$00` and `$4A`.

## The ROM

503 of the 504 bytes are used (code 452 plus the 51-byte public modulus, `$FF` fill after). No path runs through filler (`test_filler.py`): the one gap the code falls through, before the frame loader, is a `NOP`. The modulus is the Lynx's public cartridge-signature key, a published interoperability constant kept for compatibility, not vendor code (the open Lynx encryption tools and emulator sources carry it); without it no cart decrypts. The matching private key is not in this repo and nothing here fetches it: `testcarts/lynx/lynxcart.py` signs only with the key file `$LYNX_KEYS` names, and the signed test carts are committed. The ROM draws no boot screen (the boot-length rule does not apply); its only waits are the pacing that keeps the hand-off at a fixed tick, the wait for a place in the video frame before a loader's later frame, and the idle after a bad count byte.

- **Reset:** timers 0 and 2 as the line and frame timers, display on at `$2000`, palette, IODIR 3; then RAM `$0000-$FFFF` is cleared with Mikey and Suzy unmapped (the last write, to MAPCTL, maps them back); on power-on the clear runs first and the timers and display are set up after it; then it seeks cart address 0 and reads one frame to `$0200`. The clear, the reads and the decrypt (a trial subtraction costs the same whether it borrows or not) are paced to fixed tick counts.
- **Decrypt:** `block^3 mod N` as two bit-serial modular multiplies (double, reduce, add, reduce, most significant bit first), all in the zero page. No Suzy math, so the math registers keep their power-on values. A block at or above N, a count byte outside 1 to 5 and a last plaintext byte that is not zero all start the boot again from cart address 0.
- **Hand-off:** `JMP $0200` with A=0, X=0, Y=2, C and Z set, V clear, IODAT 2, S=3 on the first boot, and the first 26 bytes of the last block's cart data left at `$DC` downwards. The boot's own frame (its pointer ends in page 2) is handed off at once, at a fixed tick; a frame a loader reads through `$FE4A` waits until 45 lines of a video frame are left (Mikey timer 2 counts the lines left), so a second-stage rewrite is done by the frame end. The wait ends after about a frame if the loader has stopped the timer.
- **Entry points:** `$FE00` seek (A = page; uses A, X and one stack byte; returns A=0, X=2, Z and C set, IODAT 0) and `$FE4A` frame loader (reads one frame to `$05/$06`, then `JMP $0200` or restarts).
- **IRQ, BRK and NMI**: the 3-byte return frame is dropped (four pulls) so S ends one above its value before the interrupt and is never reset; X is kept, A is 0, I and C set, D and V clear; RAM is cleared with Mikey and Suzy unmapped, then the cart is read again; the hardware stays as the cart left it. The power-on clear runs with S 3, X 0, C clear.
- **Failures**: a count byte outside 1 to 5, a block at or above N and a last plaintext byte that is not zero draw one plain picture of the ROM's own (three pages of `$77` at `$2B00`, inside the footprint `$2920-$36BA`) into screen RAM, on every pass, and start again from cart address 0 with S unchanged. A bad count byte then idles about 7,900 frames before the retry. Nothing else is written. The CPU draws it (no Suzy sprites).

## Checks

`./check.sh lynx` builds the image, compares it with `prebuilt/`, runs the pin check, the reproducibility check and the manifest check; the signed test carts are committed in `testcarts/lynx/prebuilt/`.
