<!-- SPDX-License-Identifier: MPL-2.0 -->
# Lynx test carts

The signed test carts are committed in `prebuilt/` (`carts.json` says what each is for): use those, no key needed.
`build.sh [outdir]` builds them again into `out/` (git-ignored): needs python3, cc65 (`build/toolchains.sh 6502`) and a key file in `$LYNX_KEYS`. Nothing here holds a boot ROM, a game or a console maker's asset.

| Piece | What |
|---|---|
| `lynxcart.py` | the signer: plaintext in, a cart image out. Reads the key file `$LYNX_KEYS` names (C arrays `lynx_public_mod` and `lynx_private_exp`, most significant byte first) and fetches nothing: without it, it says the cart cannot be signed. Also the frame builder, the fuzz generator and a pure-Python decrypt for the tests. |
| `probes/` | ca65 sources of probe A (spin), B (cart pointer reads), C (hardware page copy), D (IRQ vector, timer 1), F (RAM scan: non-zero byte count of every eighth page, at `$1200 + page`), G (zero page and stack copy to `$1200`/`$1300`), H (the ROM's entry points `$FE00` and `$FE4A`: its own cart, `entry_cart` in `build_carts.py`, a second frame at page 2 and noise elsewhere; records at `$1200`, layout in the source). The frame and failure carts are built from the signer in `build_carts.py` |
| `cc65/mini.c` | a small C program built with `cl65 -t lynx` into the free real-shaped cart (`cc65.lnx`) |
| `build_carts.py` | assembles, signs and writes the carts and `carts.json` |

**A cart must end its load.** The boot ROM hands off only after a frame whose last plaintext byte is zero; any other last byte makes it start over from address 0 forever. `build_cart` refuses a cart
whose last frame does not end in zero or whose earlier frame does (`strict=False` builds the failure carts on purpose), and the probes pad with a zero final byte.

`test_carts.py` checks `prebuilt/` against the sources with the public modulus alone: a change to a probe or to `build_carts.py` needs the carts signed again
(`LYNX_KEYS=<file> python3 -I testcarts/lynx/build_carts.py testcarts/lynx/prebuilt "$(build/toolchains.sh 6502)"`). The cc65 program is built by
`build.sh` only and is not committed: its runtime is cc65's, not ours.
