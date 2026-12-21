<!-- SPDX-License-Identifier: MPL-2.0 -->
# Lynx test carts

`build.sh [outdir]` builds every Lynx test cart into `out/` (git-ignored): needs python3 and cc65 (`build/toolchains.sh 6502`). Nothing here holds a boot ROM, a game or a console maker's asset.

| Piece | What |
|---|---|
| `lynxcart.py` | the signer: plaintext in, a cart image out. Uses the public modulus and private exponent published with `lynx-encryption-tools` (`keys.h`, fetched once at a pinned commit into `~/.cache/reliabios/lynx/`, or `LYNX_KEYS`). Also the frame builder, the fuzz generator and a pure-Python decrypt for the tests. |
| `probes/` | ca65 sources of probe A (spin), B (cart pointer reads), C (hardware page copy), D (IRQ vector, timer 1), F (RAM scan: non-zero byte count of every eighth page, at `$1200 + page`), G (zero page and stack copy to `$1200`/`$1300`), H (the ROM's entry points `$FE00` and `$FE4A`: its own cart, `entry_cart` in `build_carts.py`, a second frame at page 2 and noise elsewhere; records at `$1200`, layout in the source). The frame and failure carts are built from the signer in `build_carts.py` |
| `cc65/mini.c` | a small C program built with `cl65 -t lynx` into the free real-shaped cart (`cc65.lnx`) |
| `build_carts.py` | assembles, signs and writes the carts and `carts.json` |

**A cart must end its load.** The boot ROM hands off only after a frame whose last plaintext byte is zero; any other last byte makes it start over from address 0 forever. `build_cart` refuses a cart
whose last frame does not end in zero or whose earlier frame does (`strict=False` builds the failure carts on purpose), and the probes pad with a zero final byte.

`keys.h` lists the modulus most significant byte first.

`check.sh` runs none of these carts, and there is no `probe.toml` yet, so `emuboot matrix lynx` is skipped: the carts are signed at build time with keys fetched from upstream and are not committed.
