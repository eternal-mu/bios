<!-- SPDX-License-Identifier: MPL-2.0 -->
# Japanese glyphs

The glyphs come from GNU Unifont's Japanese version, `unifont_jp-18.0.02.hex.gz`, unmodified, from
`https://unifoundry.com/pub/unifont/unifont-18.0.02/font-builds/` (sha256
`f70435d314175d48c675369e4cfd3fe4545dc5097482927f6e9b0527b5ddd968`). The file is not committed: `unifont.toml` pins the address and
the checksum, and `../fetch_font.py` downloads it once into `$RELIABIOS_EMU_CACHE` or `~/.cache/reliabios/emu`. `gen_kanji.py`
reads it at build time and nothing else uses it; the boot screen keeps the brand's pixel font.

If that address sends other bytes or cannot be reached, `fetch_font.py` takes GNU's source archive instead,
`https://ftp.gnu.org/gnu/unifont/unifont-18.0.02/unifont-18.0.02.tar.gz` (42.6 MB, sha256
`a36f000d6f465880a285c0b9aa45bcbed66fb9a217e9d593efc81e8b7066f8c7`), and uses its `font/precompiled/unifont_jp-18.0.02.hex`, checked
against the sha256 of the unpacked font (`1d538cbf923cfb78ff3ec95fcb7fb65e60d21f92b10320dfa73f6687266a7abb`). Only the checked font
is kept, never the archive. With no good copy from either and none cached, the build stops.

Copyright (C) 1998-2026 Roman Czyborra, Paul Hardy, Qianqian Fang, Andrew Miller, Johnnie Weaver, David Corbett, and others.
Dual licensed, SIL Open Font License 1.1 or GPL 2+ with the font embedding exception (`https://unifoundry.com/unifont/`);
we take it under the OFL, `OFL-1.1.txt` here (from `https://unifoundry.com/OFL-1.1.txt`). No reserved font name is declared.
The image carries the copyright line and the licence text beside the glyphs.

How a glyph is fitted to the call's 16x15 cell: a blank edge row is dropped; a glyph with none loses a repeated row, or has
its two most alike rows joined. Glyphs 8 pixels wide are centred; line drawings are carried out to the cell's edges.

Also looked at: Shinonome 16 (public domain, but uses all sixteen rows); the X.org `jiskan16` ("by permission to use",
not a free licence).
