<!-- SPDX-License-Identifier: MPL-2.0 -->
# emuboot: boot a BIOS's own test carts on headless emulators

Every CI run that touches a BIOS boots its test cart (`testcarts/<bios>/`) on pinned, headless emulators, with the images built fresh from source, and fails on a regression.

```sh
./check.sh --emu neogeo                              # everything CI's emu and dropin jobs run
python3 -I tools/emuboot/emuboot.py matrix neogeo [--emu geolith|mame] [--image mvs.bin] [--case plain|eyecatch] [--prebuilt] [--artifacts DIR] [--json]
python3 -I tools/emuboot/emuboot.py matrix neogeo --record-goldens     # after an intended screen change or an emulator pin bump
python3 -I tools/emuboot/emuboot.py dropin --dist dist [--preview]     # the release's containers; --preview adds the unreleased companions
python3 -I tools/emuboot/emuboot.py fetch neogeo                       # build or install the pinned emulators into ~/.cache/reliabios/emu
```

Exit 0: every run passed, or the whole system is skipped with a `SKIPPED:` notice. 1: a check failed. 2: an emulator or input could not be set up.

## What a run checks

A run boots one image with the cart for 420 frames and reads the cart's result block (work RAM at `$100000`, see `testcarts/neogeo/README.md`) every 5 frames.

| Check | Fails when |
|---|---|
| `boot` | the emulator did not start, crashed, or stopped early |
| `handoff` | the cart never saw the BIOS hand over (`NGRB`), or not by frame 250 (the BIOS waits out its retry pacing first) |
| `pass` | the cart never wrote its pass marker (`RBOK`: the boot reached the game's normal USER requests with the game's vblank handler running) |
| `alive` | the cart's frame counter did not move in the last 10 frames (hang) |
| `stable` | the hand-off disappeared, the counter went backwards, or MAME reported a machine reset (a watchdog reset loop) |
| `picture` | the finished start screen is not exactly the mark and the word where the brand puts them (`picture.py`; a run of its own, as are the other systems' `picture` runs). `picture-none`: a header flag 2 cart gets a lit pixel |
| `frame N` | the screen digest at key frame N (10, 25, 40, 120, 239, 270, 300) differs from `testcarts/neogeo/golden/frames.json` (a missing golden fails too) |

## Famicom Disk System saving

`matrix fds` also runs two checks on FCEUmm, Mesen and arqNES:

- `fdssave.py` boots `testcarts/fds/prebuilt/save.fds`, lets it write one file and append another, boots the disk the drive wrote and compares every byte loaded back. A boot check alone does not see a write that fails.
- `fdsstack.py` boots `stack.fds` and makes each disk call with its parameter blocks, buffers and file list at each place in the stack page. It checks the result, that no byte the caller owns changed, and that no block of the disk changed except those the call was asked to write. A core that cannot keep a written count between calls gets `SetFileCount` after each write. Mesen hands the disk back only when it closes, so its disk is checked once per boot.

arqNES is its released libretro core (`pins.toml`, downloaded and checked against the pinned digest), used as a black box.

## Saturn

`matrix saturn` (`saturn.py`) runs the built image through `tools/saturnrun`'s `self-test`, `play` and `jingle` (the startup's sound, `run_jingle.py`) suites on Beetle Saturn and on Yaba Sanshiro, one run each with the test discs in `testcarts/saturn/prebuilt/`. Yaba Sanshiro draws with OpenGL only: building it needs the GL headers, running it EGL (`libgl-dev`, `libegl1`, `libgl1-mesa-dri` on Ubuntu; software rendering is enough). The suites judge themselves, so there is no result-block probe and no golden frame. A check a core cannot judge is listed in the summary as not judged, with the reason, and never counts as a pass.

## PlayStation

`matrix ps1` (`sound.py`) record the startup's sound through `tools/ps1run/run_jingle.py` (Beetle PSX and PCSX-ReARMed, NA and EU, against the same image with the player switched off). Its other suites are run by hand (`ps1/README.md`).

## Neo Geo matrix

| Emulator | Runs | Pin (`pins.toml`) |
|---|---|---|
| Geolith (libretro core, a small ctypes host in `libretro.py`) | every image (MVS and AES, all four regions) x the cart as it ships (`plain`, header flag 2) and a copy with header byte `$114` = 0 (`eyecatch`) | built from source at the pinned commit |
| MAME (`-video none -sound none`, a Lua script reads the result block and the screen) | `mvs.bin` and `aes.bin`, Europe region, x the same two cases | the Ubuntu 24.04 package, pinned by version |

The system folder for each run is made from the build output: the image 16-bit byte-swapped (the `[bios] swap16` switch) under the name the emulator reads for its region, plus the companions (`sm1`, `sfix`, `zoom`; unreleased ones included, as the matrix tests the images, not the release).
MAME loads Neo Geo carts only through a software list, so the runner writes a one-entry list for the `.neo` cart into a temp hash path.

Goldens are frame digests (16 hex digits of a sha256 over the frame size and the pixel colours), not pictures. Emulator output is deterministic, so a digest changes only when the emulator or the image's screen does.
Both emulators draw the eye-catcher, so the `eyecatch` digests step through the animation. Geolith needs its `geolith_palette` option answered (the host answers with the core's defaults): without it every frame is black.

## Drop-in containers

`dropin` boots `neogeo.zip` and `aes.zip` exactly as `release.py dist` lays them out: every region in Geolith, Europe in MAME. It is also the check of the byte order (`swap16`): a container in the wrong order does not boot.
While a companion is unreleased `release.py` writes no container; the job prints a `SKIPPED:` notice (a GitHub annotation in CI) and passes, and turns on by itself when the containers appear. `--preview` builds a release with `--include-unreleased` and boots that, so the layout and the byte order are checked before the first release.

## Other systems

`coleco` and `lynx` use the generic path (`generic.py`): a libretro core (Gearcoleco; Beetle Lynx and Handy), the default image as the one file in the system folder (`root_name`), the cart `coleco/prebuilt` or `lynx/prebuilt/*.lnx`, and a declarative `testcarts/<system>/probe.toml` for the result block. They are skipped while the BIOS's `bios.toml` says `status = "planned"` (the rule of `tools/release/ci_plan.py`), and when there is no cart or probe file, and turn on when the first image lands.

## Saturn

`matrix saturn` (`saturn.py`) runs the built image through `tools/saturnrun`'s `self-test` and `play` suites on Beetle Saturn and on Yaba Sanshiro, one run each with the test discs in `testcarts/saturn/prebuilt/`. Yaba Sanshiro draws with OpenGL only: building it needs the GL headers, running it EGL (`libgl-dev`, `libegl1`, `libgl1-mesa-dri` on Ubuntu; software rendering is enough). The suites judge themselves, so there is no result-block probe and no golden frame. A check a core cannot judge is listed in the summary as not judged, with the reason, and never counts as a pass.

## Code

| File | What |
|---|---|
| `picture.py` | the drawn boot screen: each system's placement, the brand's bars and glyphs, the check |
| `trace.py` | what a run records (`Trace`), the outcome logic (`judge`), frame digests, PNGs for failure artifacts |
| `libretro.py` | the headless libretro host |
| `neogeo.py` | system folders, cart variants, the Geolith and MAME adapters |
| `jingle.py`, `listen.py` | the boot jingle as a core plays it: record to memory, judge notes, level, silence and hand-off |
| `sound.py` | the matrix items of the PlayStation recording check |
| `generic.py` | the Lynx and ColecoVision path |
| `runner.py` | the plan, goldens, artifacts, summary |
| `gallery.py` | records every BIOS's boot screen (mp4 with audio, png of the finished picture) and writes a static `index.html`: `python3 -I tools/emuboot/gallery.py --out DIR` (needs ffmpeg; Neo Geo on MAME, the rest on libretro with audio and video sinks; images with no boot screen are listed, not recorded). The Neo Geo cart carries the checks' stand-in sound program: its own never enables the interrupt that starts the jingle on a first boot |
| `gallery_hosts.py` | gallery's systems with no hand-off cart in the boot checks: PlayStation, Saturn (empty drive), Intellivision (the title cart) |
| `provision.py`, `pins.toml` | the pinned emulators and how they are built or installed |
| `tests/` | the outcome logic and the runner against a fake emulator, the cart and system-folder helpers |

CI (`.github/workflows/ci.yml`): the `emu` job runs per BIOS in the plan's `emu` list (`ci_plan.py`: the BIOS dirs built, plus any whose `testcarts/<bios>/` changed, plus all when `tools/emuboot` or `tools/release` changed), after `check.sh`; the emulator build is cached under `~/.cache/reliabios/emu` keyed by the pinned commits (`emuboot.py pin-key`).
The `dropin` job boots the containers. Both write a table to the step summary; on failure only they upload the failing runs' key frames as PNGs plus the outcome (`emu-frames-*`, 7 days).
