# zoom

`gen.py` writes `000-lo.lo` (131072 bytes) from its documented behaviour; `build.sh [outdir]` calls it. Tests: `test_gen.py`.

The table is the hardware's fixed sprite-shrink lookup table, generated here from its rule (the same bytes emulators generate in code). It is shipped only inside the Neo Geo drop-in containers, as the file name emulators load.
