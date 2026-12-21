<!-- SPDX-License-Identifier: MPL-2.0 -->
<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="branding/readme/header-dark.svg">
    <img alt="reliaBIOS" src="branding/readme/header-light.svg" width="600">
  </picture>
</p>

# reliaBIOS

[![CI](https://github.com/eternal-mu/bios/actions/workflows/ci.yml/badge.svg)](https://github.com/eternal-mu/bios/actions/workflows/ci.yml)

MPL-2.0-licensed open replacements for console BIOSes. The images work with any emulator. No real BIOS, dump or dump hash is in this repo (the Neo Geo drop-in containers add a zoom table generated from a rule, `neogeo/zoom/`, and identical to the hardware's table). No vendor code is in the images. They carry a few constants and strings the cartridges and disks check for, for compatibility:

- Neo Geo: the cartridge header's `NEO-GEO` magic and its checksum constant, and the `BACKUP RAM OK !` backup-RAM marker.
- Famicom Disk System: the `*NINTENDO-HVC*` disk-info string.
- Atari Lynx: the 51-byte public cartridge-signature modulus.
- ColecoVision: the cartridge header bytes `AA 55` and `55 AA`.
- Atari 7800: none in the image (it reads the cartridge footer bytes); the test carts' a78 headers carry the container magic `ATARI7800` and the end magic `ACTUAL CART DATA STARTS HERE`.
See `CONTRIBUTING.md` to contribute.

## Layout

| Path | What |
|---|---|
| `<bios>/` | one BIOS: sources, `build.sh`, linker script, `bios.toml` (manifest inputs), `pins.toml`, `prebuilt/`, `manifest.json` |
| `build/` | `toolchains.sh <m68k\|mipsel\|arm\|sh\|6502\|z80>` finds the cross binutils, or cc65 for 6502 (prints an install line on a miss); `toolchains.sh 8048` (or `cp1610`) the Macroassembler AS, which `install-asl.sh` builds user-level; `<arch>.mk` flags; `repro.sh <bios dir>` reproducibility check |
| `tools/romfix/` | `pad`, `checksum` (none, bytesum, crc32), `pin-check` (call-table slots against the ELF symbols) |
| `tools/manifest/` | `manifest.json` generator and staleness check |
| `testcarts/` | test programs for the emulator boot checks |
| `tools/emuboot/` | boots each BIOS's test carts on pinned headless emulators (CI `emu` and `dropin` jobs, `./check.sh --emu`) |
| `tools/guard/` | guards: no BIOS images, licence headers, CHANGELOG form, term check |
| `tools/release/` | changelog section and promotion, release asset layout and `release.json`, CI plan (changed BIOS dirs) |
| `scripts/release.sh` | cut a release |
| `check.sh` | the whole gate: toolchain, build, built == prebuilt, pin-check, repro, manifest, unit tests |

## Supported

State: **released** (in the stable zip, 1.0 or later), **in progress** (an image exists and ships only in the unstable zip),
**planned** (no usable image yet). Versions are each BIOS's own (`bios.toml`), not the release's.

| BIOS | System | CPU | Image (root name) | Version | State | Where it stands |
|---|---|---|---|---|---|---|
| `neogeo/` | Neo Geo MVS and AES | 68000 | one per system and region | 1.0.12 | released | Every documented BIOS call implemented |
| `a5200/` | Atari 5200 | 6502 | `5200.rom` | 1.0.5 | released | Done |
| `lynx/` | Atari Lynx | 65C02 | `lynxboot.img` | 1.0.1 | released | Done |
| `odyssey2/` | Odyssey² / Videopac G7000 | 8048 | `o2rom.bin` | 1.0.1 | released | Done |
| `coleco/` | ColecoVision (OS-7) | Z80 | `colecovision.rom` | 1.0.4 | released | Done |
| `a7800/` | Atari 7800 (NTSC and PAL) | 6502 | `7800 BIOS (U).rom`, `(E).rom` | 0.1.7 | in progress | In progress |
| `fds/` | Famicom Disk System | 6502 | `disksys.rom` | 0.1.16 | in progress | In progress |
| `intv/` | Intellivision (Executive ROM and GROM) | CP1610 | `exec.bin`, `grom.bin` | 0.1.13 | planned | Builds and compares with `prebuilt/`; not released: no emulator boot check passes yet |
| PC Engine CD | System Card 3 | HuC6280 | | | planned | Not started |
| Sega CD | Mega-CD / Sega CD | 68000 | | | planned | Not started |
| Saturn | Sega Saturn | SH-2 | | | planned | Not started |
| PlayStation | PS1 | MIPS R3000A | | | planned | Not started (C with a thin assembly layer) |

Per-BIOS details: `<bios>/README.md`. Run `./check.sh` before pushing (`./check.sh <bios>` for one BIOS, `--tests-only` for the unit tests, `--emu <bios>` for the emulator boot checks).

## CI and releases

- **CI** (`.github/workflows/ci.yml`) runs on pushes to `main`, pull requests and manual dispatch; docs-only changes (`*.md`, `docs/**`) run nothing, and a newer push cancels an older run.
  `tools/release/ci_plan.py` picks the BIOS dirs the diff touches (`build/**`, `check.sh` and `.github/**` pick all); each gets a matrix job that installs only its arch's toolchain (`build/ci-deps.sh`) and runs `./check.sh <bios>`. The unit tests run in their own job.
  After `check.sh`, an `emu` job per BIOS boots its own test carts on pinned headless emulators with the images built fresh (Neo Geo: Geolith on every image, MAME on the Europe MVS and AES images; `tools/emuboot/README.md`), and a `dropin` job boots the release's `neogeo.zip` and `aes.zip` (skipped with a notice while the release ships none). Each writes a table to the step summary. Artifacts: only when an `emu` or `dropin` job fails, its failing runs' key frames (PNGs, a few hundred KB) and outcomes are uploaded as `emu-frames-*`, kept 7 days. Nothing else is uploaded.
- **Also in CI:** a weekly full run (Monday 09:00 UTC) on every BIOS to catch toolchain drift; a guard (`tools/guard/nobios.py`) that fails on a binary or a file over 64 KiB outside `<bios>/prebuilt/` and `testcarts/`, or a `prebuilt/` that doesn't match `bios.toml`; Dependabot for the actions, monthly; and a `ci-ok` job that branch protection requires.
- **Release**, two ways, one script (`scripts/release.sh <version>`: clean tree on `main`, Unreleased non-empty, green `check.sh`, then it moves Unreleased into the version section, commits, tags `v<version>` and pushes):
  run it locally (the tag push starts `release.yml`), or run the **Release** workflow from the Actions tab with a `version` input, which runs the same script and publishes. A pushed `v*.*.*` tag also works.
  `release.yml` builds every BIOS and publishes exactly four assets: `reliabios-<version>.zip` (released BIOSes only, the drop-in), `reliabios-unstable-<version>.zip` (every non-planned BIOS, with a README that says the in-progress ones are unfinished), `SHA256SUMS` (both zips) and `release.json` (per image: bios, image, the BIOS's own version, channel, sha256, size, path inside the zip, default and root file name). It then tags `<bios>-v<version>` for each BIOS whose version is new. Notes are the tag's changelog section; the run fails without one.
  Each BIOS has its own version in `bios.toml`, separate from the release's; `versions.lock` ties it to the prebuilt bytes and `check.sh` fails when one changes without the other (`tools/release/README.md` "Versions").
  Each zip is a drop-in: each system's default image sits at the root under the file name emulators look for (`root_name` in `bios.toml`), and `reliabios/` holds every variant plus a README, `LICENSE`, `CHANGELOG.md`, `SHA256SUMS`, and each BIOS's `manifest.json`. Neo Geo has no root file (its emulators want a `neogeo.zip` with files we don't ship); see `tools/release/README.md`.
- **Verify a download** (attestations are created only when the repo is public or on a paid plan): `sha256sum -c reliabios/SHA256SUMS` after unzipping, and `gh attestation verify <asset> -R eternal-mu/bios` for its build attestation.
- The emulator boot checks use only our own images and test carts.

## Adding a BIOS

1. Sources, a linker script, and a `<bios>/build.sh [outdir]` that calls `build/toolchains.sh <arch>` and `make -f build/<arch>.mk` (see `neogeo/build.sh`); keep `KEEP_ELF=<dir>` support.
2. `<bios>/pins.toml`: the call-table slots programs depend on (slot address and symbol).
3. `<bios>/bios.toml`: name, arch, licence, `version` (0.1.0 to start; `released = true` and 1.0.0 once finished), sources, images (file, system, region, `default = true` on one), and `root_name` if an emulator loads a single file from its system folder.
4. Build, copy images to `prebuilt/`, then `python3 tools/manifest/manifest.py generate <bios>`.
5. `python3 tools/release/release.py versions update` (records the version and hashes in `versions.lock`), a `### <bios> <version>` section in `CHANGELOG.md`.
6. `./check.sh` must pass.

Requirements: bash, make, python 3.11+, the arch's GNU cross binutils (`build/toolchains.sh <arch>` says how to install).
