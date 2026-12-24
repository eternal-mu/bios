# tools

Python 3.10+, standard library only. Tests: `python3 -m unittest discover tools`.

| Tool | What |
|---|---|
| `emuboot/` | boots each BIOS's test carts on pinned headless emulators (`emuboot/README.md`) |
| `romfix/` | finish an image: pad, checksum, pin check |
| `manifest/` | `manifest.json` generation and check |
| `release/` | versions, release zip, CI plan (`release/README.md`) |
| `guard/` | the no-BIOS, licence, CHANGELOG, term and header-routine guards |
| `cvcase/`, `intvcase/`, `o2case/`, `intvrom/` | patch one case into a system's call-test cart; the Intellicart `.rom` writer and parser |
| `ps1run/` | runs the PlayStation behaviour checks on two emulator cores (`ps1run/README.md`) |
| `saturnrun/` | runs the Sega Saturn test discs on two emulator cores (`saturnrun/README.md`) |
| `z80sim/`, `mcs48sim/` | small CPU cores for tests of the images that need one |

## Neo Geo zoom table

Tests: `neogeo/zoom/test_gen.py`.

## z80sim: a small Z80 core for tests

`tools/z80sim/z80.py` runs the Z80 subset the reliaBIOS images use (documented flags and T-states, NMI and interrupt mode 1; IX and IY through the DD and FD prefixes in their documented forms; no CB or shadow registers) and raises `NotImplementedError` on any other opcode. The bus object supplies memory and ports, so each BIOS adds its own board model (the Neo Geo sound board is `neogeo/sm1/bench.py`). It is for tests only and is never given a real image.
