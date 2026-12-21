<!-- SPDX-License-Identifier: MPL-2.0 -->
# Intellivision test carts

Written from public documentation only. None of them uses anything specific to our Executive.

| Source | Builds | What it does |
|---|---|---|
| `calltest.s` | `calltest.rom` (the template), `intv-calltest.rom` (patched to call `psg_silence`) | one Executive call per build: `tools/intvcase` patches the case block (address, call or jump, R0-R4, status flags, interrupt state, presets, inline data, frames) into the ROM; the cart stores the registers, stack and RAM snapshots before and after the call into the result block |
| `boot.s` | `boot-title-post`, `boot-title`, `boot-bypass4800`, `boot-bypass7000` | the four hand-off paths: a header with and without post-title code, a program at `$4800`, one at `$7000`; each snapshots the machine at its entry |
| `hook.s` | `hook-0`, `hook-1`, `hook-2` | the interrupt hook at `$0100/$0101`: returns through R5, jumps to `$1014`, or never returns; records R5, the registers and the stack depth on entry |
| `gromtest.s` | `gromtest.rom` | copies the graphics ROM into RAM, 16 words per frame from the hook |
| `defhook.s` | `defhook-0`, `defhook-1`, `defhook-2` | a header cart that keeps the Executive's own hook: zero header colours, set header colours, and a variant that returns to the idle loop so the main-loop work runs |
| `ctl.s` | `ctl.rom` | installs its own hand-controller dispatch table of logging stubs at `$035D` and returns to the idle loop; it records which handler entries were called with which arguments |

`layout.inc` is the one place the cart's addresses live; `tools/intvcase` reads it. `header.inc` is the 20-word cartridge header and `common.inc` the shared macros. `cases.toml` holds one case per callable pinned routine, with inputs the public documentation gives. `probe.toml` describes the result block for `tools/emuboot/generic.py` (offset 5120 = `$0500` x 4 as the core exposes system memory; stage 3 = the call returned).

Stage values in the first result word: 1 = the cart was entered, 2 = about to call, 3 = the call returned or the hand-off was reached. A cart is 10-bit clean: every word is at most `$3FF` (`build.sh` checks it); a constant above that goes through `sdbd` and the `ldi` macro. Not proven yet: what the empty graphics lists in the header must hold, the form of a viable early-boot ROM, the segment CRC, and the status flags as inputs.

`check.sh` boots only `intv-calltest.rom` (`probe.toml`). The other carts in `prebuilt/` (`boot-*`, `hook-*`, `defhook-*`, `ctl`, `gromtest`, `calltest`) are built here but not run by `check.sh`.
