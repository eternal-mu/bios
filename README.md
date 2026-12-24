<!-- SPDX-License-Identifier: MPL-2.0 -->
<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="branding/readme/header-dark.svg">
    <img alt="reliaBIOS" src="branding/readme/header-light.svg" width="600">
  </picture>
</p>

# reliaBIOS

[![CI](https://github.com/eternal-mu/bios/actions/workflows/ci.yml/badge.svg)](https://github.com/eternal-mu/bios/actions/workflows/ci.yml)

Open replacement BIOSes for retro consoles, licensed under MPL-2.0. They work with any emulator.

To contribute, see `CONTRIBUTING.md`.

## Supported systems

| BIOS | System | CPU | File name | Version | State |
|---|---|---|---|---|---|
| `neogeo/` | Neo Geo MVS and AES | 68000 | one per system and region | 1.0.12 | released |
| `a5200/` | Atari 5200 | 6502 | `5200.rom` | 1.0.6 | released |
| `lynx/` | Atari Lynx | 65C02 | `lynxboot.img` | 1.0.1 | released |
| `odyssey2/` | Odyssey² / Videopac G7000 | 8048 | `o2rom.bin` | 1.0.1 | released |
| `coleco/` | ColecoVision (OS-7) | Z80 | `colecovision.rom` | 1.0.6 | released |
| `a7800/` | Atari 7800 (NTSC and PAL) | 6502 | `7800 BIOS (U).rom`, `(E).rom` | 0.1.7 | in progress |
| `fds/` | Famicom Disk System | 6502 | `disksys.rom` | 0.1.16 | in progress |
| `intv/` | Intellivision (Executive ROM and GROM) | CP1610 | `exec.bin`, `grom.bin` | 0.1.13 | planned |
| PC Engine CD | System Card 3 | HuC6280 | | | planned |
| Sega CD | Mega-CD / Sega CD | 68000 | | | planned |
| `saturn/` | Sega Saturn | SH-2 x2 | `mpr-17933.bin`, `sega_101.bin`, `saturn_bios.bin` | 1.0.2 | released |
| `ps1/` | Sony PlayStation | MIPS R3000A | `scph5500.bin`, `scph5501.bin`, `scph5502.bin` | 1.0.0 | released |

**Released** is ready for everyday use. **In progress** works in part and may not start every game. **Planned** isn't usable yet.

## Use it

1. Take the image for your system from `<bios>/prebuilt/`.
2. Rename it to the file name in the table and put it in your emulator's BIOS or system folder.

Neo Geo emulators expect a zip with several files: see `neogeo/README.md`. Each system's own README has the details.

## Build it

`./check.sh <bios>` builds one system and compares the result with `prebuilt/`; `./check.sh` does them all. You need bash, make, Python 3.11 or later and the system's cross tools, and `build/toolchains.sh <arch>` says how to install those. The Saturn needs GCC 13, no other major; the PlayStation GCC 12, installed by `build/install-mipsel-gcc.sh`.

## Legal

reliaBIOS is an independent, clean-room project. Its code is written from functional descriptions of how each system behaves, not from original BIOS code, and it contains no copied BIOS code. Where a system or its software checks for a specific value, that value is included only for compatibility.

This project isn't affiliated with or endorsed by any console maker. Product names and trademarks belong to their owners and are used only to say what the software works with. The software is provided as is, under the terms in `LICENSE`.
