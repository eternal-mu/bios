<!-- SPDX-License-Identifier: MPL-2.0 -->
# Release tooling

`release.py` builds every non-planned BIOS and lays out the release in `dist/`: always exactly four assets.

| Asset | What |
|---|---|
| `reliabios-<v>.zip` | the stable drop-in zip: released BIOSes only (`released = true` in `bios.toml`) |
| `reliabios-unstable-<v>.zip` | every non-planned BIOS, released and in progress. Its README says plainly that the in-progress ones are unfinished and lists each BIOS's version |
| `SHA256SUMS` | the two zips (`sha256sum -c SHA256SUMS`); each zip's own `reliabios/SHA256SUMS` covers its members |
| `release.json` | per image: `bios`, `image`, `version` (the BIOS's own), `channel` (`stable` or `unstable`), `zips` (the zips that hold it), `sha256`, `size`, `path` inside the zip, `default`, `root_name` (the root file name, or null), `system`, `region`. Top level: `version` (the release's) and `zips`. `containers` carry `version`, `channel` and `zips` too |

`<v>` is the release version. It is separate from each BIOS's version (next section): release 0.2.0 can carry neogeo 1.0.0 and a5200 0.1.0.

## Versions

Each non-planned `bios.toml` has `[bios] version = "MAJOR.MINOR.PATCH"`; a finished BIOS also has `released = true`.

- A released BIOS is 1.0.0 or later and ships in both zips. An in-progress BIOS stays at 0.y.z and ships only in the unstable zip. The check enforces both directions.
- **Patch**: a fix with the same behavior. **Minor**: better compatibility (a game or emulator that failed now works). **Major**: a change emulators or users would notice (a different default, a removed image, a changed file name or layout).
- The version changes exactly when the prebuilt bytes change. `versions.lock` (repo root) holds each BIOS's version and the sha256 of every `<bios>/prebuilt/*.bin`; `release.py versions check`, run by `check.sh` (per BIOS and in the unit-test step), fails when:
  - the bytes changed and the version did not;
  - the version changed and the bytes did not (one exception: the promotion of a finished BIOS, 0.y.z to exactly 1.0.0 with `released = true`, may keep its bytes);
  - the bytes changed and the version did not go up;
  - `released = true` with a version below 1.0.0, or a version of 1.0.0 or later without it;
  - `CHANGELOG.md` has no `### <bios> <version>` section for the current version (it goes under Unreleased; promotion carries it into the release);
  - the lock has no entry for a BIOS, or an entry for one that is gone.
- To bump: edit `[bios] version`, rebuild `prebuilt/`, `python3 tools/manifest/manifest.py generate <bios>`, add the changelog section, then `python3 tools/release/release.py versions update`. `update` applies the same rules and refuses (writing nothing) a bad bump, so the lock cannot be made to agree by accident.
- The lock is committed rather than read from the last release's `release.json`, so the check needs no network and no tag, and runs on every branch. A reviewer sees the version and hash change in one diff.
- The release workflow tags `<bios>-v<version>` for each BIOS whose tag does not exist yet (`release.py bios-tags` lists them), after the release is published.

Zip layout (both zips; the stable one just holds fewer BIOSes): each BIOS's default image at the root under its `root_name`; everything else under `reliabios/` (`README.md` generated from `bios.toml`,

`bios.toml` inputs: `[bios] root_name` (file name at the zip root, for the default image; an `[[image]] root_name` gives that image its own root file too, for a system whose emulator reads one file per region), `[bios] root_note` (README text when there is no root file), `[[image]] default = true`
(exactly one per BIOS with a `root_name`). A planned BIOS keeps its entries until its status leaves `planned`.

## What emulators load from a system folder

Read from public docs and source only (libretro-super core info files, FBNeo, MAME, Geolith); nothing filed or posted. Links are to the default branch, so a
line may have moved; the file and function name stay valid.

| Emulator | System | Expected name or container | CRC check | Source |
|---|---|---|---|---|
| Geolith (libretro) | Neo Geo MVS | `neogeo.zip` in the system folder; inside: the BIOS by region (`sp-s2.sp1` EU, `sp-u2.sp1` US (also the default), `japan-j3.bin` JP, `sp-45.sp1` AS), plus required `sfix.sfix`, `sm1.sm1`, `000-lo.lo`; one missing member fails the load | none: members are read by name, with no CRC and no size check | [libretro.c](https://github.com/libretro/geolith-libretro/blob/master/libretro/libretro.c) (`aes.zip`/`neogeo.zip` choice), [geo.c](https://github.com/libretro/geolith-libretro/blob/master/src/geo.c) (`geo_bios_load`) |
| Geolith (libretro) | Neo Geo AES | `aes.zip`; inside: `neo-epo.bin` (every region but JP) or `neo-po.bin` (JP), plus `000-lo.lo`. **No `sfix.sfix` and no `sm1.sm1`**: both are loaded only for MVS and the universe BIOS | none | `geo.c` `geo_bios_load`; [geo_z80.c](https://github.com/libretro/geolith-libretro/blob/master/src/geo_z80.c) `geo_z80_reset` ("AES does not have SM1 ROM") |
| FBNeo (libretro) | Neo Geo | `neogeo.zip`, searched in the game's folder, `system/fbneo/`, `system/` and, for patched sets, `system/fbneo/patched/`. Members: `sp-s3.sp1` (the first, required BIOS entry), the other BIOSes (`sp-s2.sp1`, `sp-u2.sp1`, `japan-j3.bin`, `sp-45.sp1` (512 KiB there), `neo-epo.bin`, `neo-po.bin` ... all optional), `sm1.sm1` and `sfix.sfix` (required, 131072 bytes each). **No `000-lo.lo`: FBNeo generates the zoom table** | **matches by CRC only.** A member with a CRC it does not know is not seen; a required entry that is not found stops the load ("ROM ... is required"). Exception: with the core option for patched romsets on and the file in `system/fbneo/patched/`, a member is matched by name and used with a warning ("Using ROM with unknown crc") | [libretro.cpp](https://github.com/libretro/FBNeo/blob/master/src/burner/libretro/libretro.cpp) (`open_archive`, `find_rom_by_crc`, `find_rom_by_name`, `locate_archive`), [retro_common.cpp](https://github.com/libretro/FBNeo/blob/master/src/burner/libretro/retro_common.cpp) (`set_neogeo_bios_availability`), [d_neogeo.cpp](https://github.com/finalburnneo/FBNeo/blob/master/src/burn/drv/neogeo/d_neogeo.cpp) (BIOS table), [neo_run.cpp](https://github.com/finalburnneo/FBNeo/blob/master/src/burn/drv/neogeo/neo_run.cpp) (`NeoInitZoomROM`) |
| FBNeo (standalone, Windows and SDL) | Neo Geo | `roms/neogeo.zip`; same members | CRC first, then by file name. **Right name and size but wrong CRC: a warning dialog ("has a CRC of ... It should be ..."), then it starts.** Missing or too-small required member: error, no start | [bzip.cpp (sdl)](https://github.com/finalburnneo/FBNeo/blob/master/src/burner/sdl/bzip.cpp) (`FindRomByCrc`, `RomFind[i].nState = 2`), [drv.cpp (win32)](https://github.com/finalburnneo/FBNeo/blob/master/src/burner/win32/drv.cpp) (`DrvBzipOpen`: `BZIP_STATUS_BADDATA` warns, `BZIP_STATUS_ERROR` refuses) |
| MAME (standalone, libretro) | Neo Geo | `neogeo.zip` (parent set `neogeo`), by name: the BIOS chosen with `-bios` (`sp-s2.sp1` euro, the first and default; `sp-u2.sp1` us; `vs-bios.rom` or `japan-j3.bin` japan; `sp-45.sp1` asia-mv1c at 512 KiB; `sp-s3.sp1` asia-mv1b), `sm1.sm1`, `sfix.sfix`, `000-lo.lo` | **a wrong CRC or length is a warning**, shown with the rest at the end ("WRONG CHECKSUMS", "WRONG LENGTH", then "WARNING: the machine might not run correctly"); the machine still starts. A missing file is fatal ("Required files are missing") | [neogeo.cpp](https://github.com/mamedev/mame/blob/master/src/mame/snk/neogeo.cpp) (`NEOGEO_BIOS`, `NEO_BIOS_AUDIO_*`, `ROM_Y_ZOOM`), [romload.cpp](https://github.com/mamedev/mame/blob/master/src/emu/romload.cpp) (`m_warnings`, `m_errors`) |
| MAME | Neo Geo AES | `aes.zip` (set `aes`): `neo-epo.bin`, `neo-po.bin`, `neodebug.rom`, `000-lo.lo`. No `sm1.sm1`, no `sfix.sfix` | same as above | `neogeo.cpp` `ROM_START( aes )` |
| NeoCD (libretro) | Neo Geo CD | `neocd/` folder, CD BIOS files; not the cartridge BIOS | not traced | `neocd_libretro.info` |
| Handy (libretro) | Lynx | `lynxboot.img` in the system folder (optional) | none documented in the core info | `handy_libretro.info` |
| Beetle Lynx (libretro) | Lynx | `lynxboot.img` in the system folder | none documented in the core info | `mednafen_lynx_libretro.info` |
| Gearcoleco (libretro, standalone) | ColecoVision | `colecovision.rom`, exactly 8192 bytes | size only; no CRC read in `Memory.cpp` | `Gearcoleco` `src/Memory.cpp`, `gearcoleco_libretro.info` |
| blueMSX (libretro) | ColecoVision | under its `Machines/` folder via a machine config; not a single system-folder file | not traced | `bluemsx_libretro.info` |

Result for Neo Geo, from the traces above:
- **What a drop-in needs.** MVS (`neogeo.zip`): the 68000 BIOS under the emulator's file name, `sm1.sm1` (131072 bytes), `sfix.sfix` (131072 bytes), `000-lo.lo` (131072 bytes). AES (`aes.zip`, Geolith and MAME): the 68000 BIOS under `neo-epo.bin` / `neo-po.bin` and `000-lo.lo` only. AES needs no Z80 BIOS and no fix ROM.
- **A BIOS the emulator does not know by CRC.** Geolith and MAME load it (MAME prints a warning); FBNeo standalone warns and loads it; FBNeo libretro refuses unless the set is placed in `system/fbneo/patched/` with the patched-romsets option on. Our images will therefore work out of the box in Geolith and MAME and in FBNeo standalone, and in FBNeo libretro only through the patched path. This is an emulator-side limit; reliaBIOS never fakes a CRC.
- **Sizes matter more than CRCs.** MAME and FBNeo list `sm1.sm1`, `sfix.sfix` and `000-lo.lo` at 131072 bytes and the 68000 BIOS at 131072 bytes (`sp-45.sp1`: 524288); a short file is a warning in MAME and a refusal for a required member in FBNeo.
- **Byte order.** Real BIOS files are 16-bit byte-swapped relative to 68000 order: MAME loads them with `ROM_LOAD16_WORD_SWAP` into a big-endian 16-bit region, and Geolith swaps the BIOS after loading (`geo_m68k_bios_bswap`). Our `prebuilt/*.bin` are in plain 68000 order (the first long is the initial stack pointer in big-endian order). The zip members must therefore be `swap16(image)`. **Confirmed by a boot check (2026-12-10):** the image put in a `neogeo.zip` member as is and 16-bit swapped, each booting the test cartridge through Geolith: `{"as_is": false, "swapped": true}`. Only the swapped member boots, so `swap16 = true` is right for every BIOS member.

## Neo Geo drop-in: `root_layout` (containers)

`root_name` is one file at the zip root. Neo Geo needs containers: the zip's root holds `neogeo.zip` and `aes.zip`, each itself a zip whose members come from several sources. `neogeo/bios.toml` is the live example; this is its shape:

```toml
[bios]
swap16 = true                          # global byte-order switch (default true); false writes plain 68000 order everywhere

[[container]]
name = "neogeo.zip"                    # file at the zip root; a deterministic zip (sorted members, fixed time, stored names as below)
system = "mvs"
[[container.member]]
name = "sp-s2.sp1"
from = "mvs.bin"
swap16 = true
[[container.member]]
name = "sp-u2.sp1"
from = "mvs-us.bin"
swap16 = true   # Geolith default region, MAME us
[[container.member]]
name = "japan-j3.bin"
from = "mvs-jp.bin"
swap16 = true
[[container.member]]
name = "sp-s3.sp1"
from = "mvs-as.bin"
swap16 = true   # MAME asia-mv1b; FBNeo's required first BIOS entry
[[container.member]]
name = "sp-45.sp1"
from = "mvs-as.bin"
swap16 = true   # Geolith AS (MAME and FBNeo expect 512 KiB under this name: a warning there)
[[container.member]]
name = "neo-epo.bin"
from = "aes.bin"
swap16 = true   # FBNeo's AES mode lives in neogeo.zip
[[container.member]]
name = "neo-po.bin"
from = "aes-jp.bin"
swap16 = true
[[container.member]]
name = "sm1.sm1"
companion = "sm1"   # built by neogeo/sm1
[[container.member]]
name = "sfix.sfix"
companion = "sfix"
[[container.member]]
name = "000-lo.lo"
companion = "zoom"

[[container]]
name = "aes.zip"
system = "aes"
[[container.member]]
name = "neo-epo.bin"
from = "aes.bin"
swap16 = true
# every region but JP (Geolith); aes-us.bin and aes-as.bin have no name here
[[container.member]]
name = "neo-po.bin"
from = "aes-jp.bin"
swap16 = true
[[container.member]]
name = "000-lo.lo"
companion = "zoom"

[[companion]]                          # one more file; `dir` set: built by <dir>/build.sh <outdir>; absent: read from the BIOS's own build output
id = "sm1"
dir = "neogeo/sm1"
file = "sm1.sm1"
released = false                       # default true; false keeps it out, so a container needing it is skipped whole
[[companion]]
id = "sfix"
file = "sfix.bin"                      # built by neogeo/build.sh
[[companion]]
id = "zoom"
dir = "neogeo/zoom"
file = "000-lo.lo"
released = false
```

- **Default.** The EU MVS image (`mvs.bin`, already `default = true`) is what a user with no region setting gets: it is `sp-s2.sp1`, MAME's first BIOS and Geolith's EU file. Geolith's loader falls back to US (`sp-u2.sp1`) for an unknown region, so that name is present as well; all regions are in the container, each under the name the emulators already use for that region, so "which is default" is the emulator's own choice. The AES default is `aes.bin` (EU) under `neo-epo.bin`.
- **Regions.** MVS: four names, four images (EU, US, JP, AS); AS appears twice because MAME/FBNeo and Geolith use different names. AES: `neo-epo.bin` carries the EU image (Geolith uses it for US and AS too) and `neo-po.bin` the JP one; the US and AS AES images stay only under `reliabios/neogeo/`.
- **Rules for the tool.**
  - A member `from` a BIOS image is read from the build output; it is byte-swapped when the member has `swap16 = true` **and** `[bios] swap16` is not false. A `companion` member is never swapped.
  - Names are plain and unique per container and per zip root. Each member has exactly one of `from`, `companion`.
  - **No partial container.** A container is written only when every member exists. If a companion is unreleased (`released = false`) or its build output is missing, that container is skipped whole and the zip's `reliabios/README.md` says which members are missing. A broken config (duplicate name, unknown companion, image not built) is an error, not a skip.
  - A container is a deflated zip with members sorted by name, fixed 1980-01-01 times and fixed attributes, so the release is byte-reproducible.
  - `release.json` gains `containers` (only when one shipped): per container `bios`, `container`, `system`, `path`, `sha256`, `size` and `members` (`name`, `source`, `swap16`, `sha256`, `size`). `root_name` stays for single-file systems. Container files are in the zip's `SHA256SUMS`.
  - The README's "Systems with no file at the root" entry appends, per container, whether it is at the root (with its members) or not in this release (with the missing members).
- **Still to do for a shipped `neogeo.zip` and `aes.zip`:** release `sm1` and `zoom` (flip `released` in `neogeo/bios.toml`), teach `check.sh`, `tools/guard/nobios.py` (`allowed_dir` knows only top-level `<bios>/prebuilt/`) and `tools/manifest` about nested companion dirs, and confirm the swap order (the switch is `[bios] swap16`).

1. **Swap order of the BIOS members.** Answered: swapped (see Byte order above). Public evidence agreed: MAME `ROM_LOAD16_WORD_SWAP`, Geolith `geo_m68k_bios_bswap`, the wiki's "P ROM" page. Sm1, sfix and zoom files are not swapped (they are byte-wide ROMs).
2. **FBNeo libretro.** Whether to document the `system/fbneo/patched/` route in the zip's README, or ship a second, patched-layout zip. Tracked, not proposed here.
3. **`sp-45.sp1` at 512 KiB.** MAME and FBNeo expect 524288 bytes under this name (a multi-BIOS image). Ours is 131072: a warning in MAME, ignored in FBNeo unless selected. Alternative: leave the name to Geolith only and let MAME users pick the `sp-s3.sp1` Asia BIOS.
4. **NeoCD.** Out of scope: different BIOS family, not traced.
5. **UniBIOS and the debug BIOS.** Not shipped; no name reserved.

## Tests

`python3 -W ignore::ResourceWarning -m unittest discover tools` (layout and version tests use fake BIOS entries in `tests/test_release.py`; one test runs the version check on this repo).

## Preview containers

`release.py dist <version> --include-unreleased` builds the containers with every companion, released or not, so the layout and the `swap16` byte order can be boot-tested before the first release (`tools/emuboot`, the `dropin` job). Its output is for checks only and is never published.

## CI and releases

- **CI** (`.github/workflows/ci.yml`) runs on pushes to `main`, pull requests and manual dispatch; docs-only changes (`*.md`, `docs/**`) run nothing, and a newer push cancels an older run.
  `tools/release/ci_plan.py` picks the BIOS dirs the diff touches (`build/**`, `check.sh` and `.github/**` pick all); each gets a matrix job that installs only its arch's toolchain (`build/ci-deps.sh`) and runs `./check.sh <bios>`. The unit tests run in their own job.
  After `check.sh`, an `emu` job per BIOS boots its own test carts on pinned headless emulators with the images built fresh (Neo Geo: Geolith on every image, MAME on the Europe MVS and AES images; `tools/emuboot/README.md`), and a `dropin` job boots the release's `neogeo.zip` and `aes.zip` (skipped with a notice while the release ships none). Each writes a table to the step summary. Artifacts: only when an `emu` or `dropin` job fails, its failing runs' key frames (PNGs, a few hundred KB) and outcomes are uploaded as `emu-frames-*`, kept 7 days. Nothing else is uploaded.
- **Also in CI:** a weekly full run (Monday 09:00 UTC) on every BIOS to catch toolchain drift; a guard (`tools/guard/nobios.py`) that fails on a binary or a file over 64 KiB outside `<bios>/prebuilt/` and `testcarts/`, or a `prebuilt/` that doesn't match `bios.toml`; Dependabot for the actions, monthly; and a `ci-ok` job that branch protection requires.
- **Release**, two ways, one script (`scripts/release.sh <version>`: clean tree on `main`, Unreleased non-empty, green `check.sh`, then it moves Unreleased into the version section, commits, tags `v<version>` and pushes):
  run it locally (the tag push starts `release.yml`), or run the **Release** workflow from the Actions tab with a `version` input, which runs the same script and publishes. A pushed `v*.*.*` tag also works.
  `release.yml` builds every BIOS and publishes exactly four assets: `reliabios-<version>.zip` (released BIOSes only, the drop-in), `reliabios-unstable-<version>.zip` (every non-planned BIOS, with a README that says the in-progress ones are unfinished), `SHA256SUMS` (both zips) and `release.json` (per image: bios, image, the BIOS's own version, channel, sha256, size, path inside the zip, default and root file name). It then tags `<bios>-v<version>` for each BIOS whose version is new. Notes are the tag's changelog section; the run fails without one.
  Each BIOS has its own version in `bios.toml`, separate from the release's; `versions.lock` ties it to the prebuilt bytes and `check.sh` fails when one changes without the other ("Versions" above).
  Each zip is a drop-in: each system's default image sits at the root under the file name emulators look for (`root_name` in `bios.toml`), and `reliabios/` holds every variant plus a README, `LICENSE`, `CHANGELOG.md`, `SHA256SUMS`, and each BIOS's `manifest.json`. Neo Geo has no root file (its emulators want a `neogeo.zip` with files we don't ship); see "Neo Geo drop-in" above.
- **Verify a download** (attestations are created only when the repo is public or on a paid plan): `sha256sum -c reliabios/SHA256SUMS` after unzipping, and `gh attestation verify <asset> -R eternal-mu/bios` for its build attestation.
- The emulator boot checks use only our own images and test carts.
