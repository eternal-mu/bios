<!-- SPDX-License-Identifier: MPL-2.0 -->
# Open Neo Geo Z80 system BIOS (`sm1`)

The Z80 program ROM that MVS boards carry so the self-test and the no-cartridge screens can talk to the sound CPU. Emulators load it as `sm1.sm1` (131072 bytes) from `neogeo.zip`; AES does not use it.
`../build.sh` builds it and publishes `../prebuilt/sm1.bin`, a 128 KiB image listed in `../bios.toml` (`system = "mvs"`); `./check.sh` builds it, compares it with the committed copy, rebuilds it for reproducibility and checks the manifest. See "The drop-in set" in `../README.md` for how it joins the zip.

| File | What |
|---|---|
| `sm1.S`, `sm1.ld`, `build.sh` | the image: reset to idle, NMI dispatch, `$01`, `$02` (reply only), `$03`, `$07` (the boot jingle), YM2610 silencing; vectors at `$0000`, `$0038`, `$0066`; builds `sm1.sm1` (padded to 131072 bytes with `$FF`) with GNU binutils for the Z80 (`z80-unknown-coff`, `build/z80.mk`, `build/toolchains.sh z80`) |
| `bench.py`, `test_sm1.py` | tests: a model of the sound board (command latch and NMI, reply latch, work RAM, a YM2610 that tracks what is audible and whether the busy flag was respected) around the Z80 core in `tools/z80sim/`; `check.sh` runs them |

```sh
neogeo/sm1/build.sh /tmp/out        # /tmp/out/sm1.sm1, 131072 bytes
```

## Defaults the image takes


| Item | Default in the image |
|---|---|
| 1 other commands | every byte but `$00`, `$01`, `$03`, `$07` and `$10` gets the single reply `$80`, no chip write; `$00` and `$10` get no reply and leave the latch as it was |
| 2 reply values | `$01` answers every `$01`, including a repeat: the latch is written `$00`, then `$01`; `$02` and the other commands reply `$80`; after `$03` the latch reads `$00` |
| 3 reply after reset | `$00` after power-on and after `$03` (written by the start code) |
| 4 NMI at start-up | enabled by the image after the chip is silent, not polled |
| 5 silence sequence | SSG mixer and volumes, FM release rate and level at their extremes then key-off on all four channels, ADPCM-A dump, level and pan, ADPCM-B reset, output and volume, timers stopped; the FM release and level writes go beyond the documented list. Checked by the bench's final chip state, not by the write list |
| 6 second 64 KiB | `$FF` |
| 7 self-test tone (open) | none |
| 8 reply timing | the `$01` reply is written about 2.7 ms (10,800 T-states on the bench) after the command; the `$03` path is back at idle in about the same time |
| 9 loop address | a `jp` to itself at `$FFFD` |

`$02` replies `$80` and plays nothing: on a cartridge's own program it asks for the game's music.

## `$07`: the boot jingle

The 68000 BIOS sends it as the MVS eye-catcher starts (`../jingle.S`). The stream is exported from `branding/jingles/` when `build.sh` runs, and played a frame a tick of timer A (16.9 ms) inside the NMI handler, with no reply.

- The player uses the shadow registers and no stack of its own, so sound RAM reads afterwards as it did before.
- A loop it interrupted in RAM (a sound program parked by `$01`) is returned to. Code it interrupted in ROM is not: the ROM under it has been switched, so the CPU halts until the launch's `$03`.
- `$01` and `$03` stop it at once.

```sh
python3 -W ignore::ResourceWarning -m unittest discover -s neogeo/sm1 -p 'test_*.py'
```
