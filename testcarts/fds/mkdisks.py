# SPDX-License-Identifier: MPL-2.0
"""Builds the FDS test disks (testcarts/fds/README.md), driven by build.sh:

    mkdisks.py gen   <dir>            writes <dir>/tags.inc (constants the 6502 sources share) and prints one line per disk: <name> <program> [NAME=value ...]
    mkdisks.py build <dir> <outdir>   reads <dir>/<name>/{code|probe}.bin, vecs.bin, nmien.bin and writes <outdir>/<name>.fds for every disk

`handoff.fds`: one side, three boot files (the probe at $6000, the vectors at $DFF6, a one-byte file to PPUCTRL), then a stall file the BIOS reads
past (not a boot file) so the NMI the second boot file enables arrives while the load is still running (programming guide).
The side/disk number are 0, so any BIOS boots it. The data-driven disks (calls, errors, helpers, pads, vectors) carry the same boot files, plus their tables.
No disk carries a licence message, a vendor name or a BIOS byte.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # build.sh runs this with -I, which drops the script's own directory
import cases  # noqa: E402
import fdsdisk as d  # noqa: E402
import records  # noqa: E402

BOOT_CODE = 2
STALL = d.File(0x30, "STALL", 0x6400, bytes(8192))   # ID above every boot code: never loaded, only read past


def handoff(parts: dict) -> bytes:
    files = [d.File(0, "PROBE", 0x6000, parts["probe"]),
             d.File(1, "VECTORS", 0xDFF6, parts["vecs"]),
             d.File(2, "NMIEN", 0x2000, parts["nmien"]),
             STALL]
    return d.image([d.side(files, BOOT_CODE)])


def _boot_files(parts: dict, tables: list) -> list:
    """CODE first, the tables next (each a (name, address, bytes)), then the vectors and the PPUCTRL file last: the NMI it enables comes after the rest is in place."""
    files = [d.File(0, "CODE", 0x6000, parts["probe"])]
    for name, addr, data in tables:
        files.append(d.File(len(files), name, addr, data))
    files.append(d.File(len(files), "VECTORS", 0xDFF6, parts["vecs"]))
    files.append(d.File(len(files), "NMIEN", 0x2000, parts["nmien"]))
    return files


def _data_side(parts: dict, tables: list, data_files: list, **kw) -> bytes:
    boot = _boot_files(parts, tables)
    return d.side(boot + [STALL] + data_files, len(boot) - 1, **kw)


def error_side(parts: dict, fault: str) -> bytes:
    boot = _boot_files(parts, [("CASES", cases.DATA, cases.errors_table().encode())])
    files = list(cases.ERROR_FILES)
    bad = {"order-swapped": "swap", "missing-data": "nodata"}.get(fault, "")
    if bad:
        files = [d.File(f.id, f.name, f.addr, f.data, f.type, f.number, bad) if f.name == "FAULTY" else f for f in files]
    allf = boot + [STALL] + files
    count = {"count-too-high": len(allf) + 3, "count-low": len(boot) + 1}.get(fault)
    sd = d.side(allf, len(boot) - 1, count=count)
    if fault == "truncated":
        sd = d.side(allf, len(boot) - 1, trunc_at=d.file_offset(sd, "FAULTY") + 32)
    return sd


def boot_error_image(parts: dict, fault: str) -> bytes:
    """Side A cannot boot, side B is the hand-off disk: the disk is corrected the way a player would (a script of eject, side change, insert)."""
    good = handoff(parts)
    if fault == "no-disk":
        return good
    sd = d.sides_of(good)[0]
    if fault == "wrong-side":
        bad = d.side([d.File(0, "PROBE", 0x6000, parts["probe"]), d.File(1, "VECTORS", 0xDFF6, parts["vecs"]), d.File(2, "NMIEN", 0x2000, parts["nmien"]), STALL],
                     BOOT_CODE, side=1)
    elif fault == "damaged-info":
        bad = d.side([d.File(0, "PROBE", 0x6000, parts["probe"]), d.File(1, "VECTORS", 0xDFF6, parts["vecs"]), d.File(2, "NMIEN", 0x2000, parts["nmien"]), STALL],
                     BOOT_CODE, string=b"*NOT-A-DISK-**")
    else:
        raise ValueError("unknown boot fault %r" % fault)
    return d.image([bad, sd])


# ---- the save disk: not in the registry, which lists the disks compared run by run; tools/emuboot/fdssave.py boots it twice and judges it itself ----
def _save_content(seed: int, n: int) -> bytes:
    """Pseudo-random bytes with the values a drive could confuse (gap $00, start mark $80, $FF) at the start, across the page and at the end."""
    edge = bytes([0x80, 0x00, 0x00, 0x80, 0xFF])
    b = bytearray((i * 37 + seed + (i >> 8)) & 0xFF for i in range(n))
    for at in (0, n // 2, n - len(edge)):
        b[at:at + len(edge)] = edge
    return bytes(b)


SAVE_FILES = (d.File(0x40, "WRITTEN", 0x0500, _save_content(11, 300)), d.File(0x41, "APPENDED", 0x0640, _save_content(101, 212)))
SAVE_FILE_COUNT = 5               # CODE, SOURCE, VECTORS, NMIEN and the stall file: the position WriteFile writes at


def save_source() -> bytes:
    """What the program writes, loaded to PRG-RAM at cases.DATA: the two files' contents, one after the other."""
    return b"".join(f.data for f in SAVE_FILES)


def save_inc() -> str:
    """The file list and the two File Header structures (ID, name, load address, size, type, source address, source type) as ca65 macros."""
    def macro(name: str, data: bytes) -> list:
        return [".macro " + name, "        .byte " + ", ".join("$%02X" % b for b in data), ".endmacro"]

    lines = ["; SPDX-License-Identifier: MPL-2.0", "; generated by mkdisks.py: do not edit", "", "SAVE_POSITION = %d" % SAVE_FILE_COUNT]
    lines += macro("SAVE_LIST", cases.file_list([f.id for f in SAVE_FILES]))
    source = cases.DATA
    for name, f in zip(("SAVE_HEADER_WRITTEN", "SAVE_HEADER_APPENDED"), SAVE_FILES):
        lines += macro(name, cases.file_header(f.id, f.name, f.addr, len(f.data), f.type, source, 0))
        source += len(f.data)
    return "\n".join(lines) + "\n"


def save_disk(parts: dict) -> bytes:
    return d.image([_data_side(parts, [("SOURCE", cases.DATA, save_source())], [])])


# ---- the stack-page disk: tools/emuboot/fdsstack.py makes every disk call on it, one at a time; two sides, so a disk side can be changed under a stuck call ----
STACK_FILES = (d.File(0x40, "ALPHA", 0x0500, _save_content(7, 48)), d.File(0x41, "BETA", 0x0540, _save_content(59, 64)))
STACK_STALL = d.File(0x30, "STALL", 0x6400, bytes(1024))     # long enough for the NMI of the bypass to arrive, short enough for hundreds of loads
STACK_COUNT = 6                   # CODE, VECTORS, NMIEN, the stall file and the two files
STACK_NEW = _save_content(131, 32)                           # what AppendFile and WriteFile write


def stack_disk(parts: dict) -> bytes:
    boot = _boot_files(parts, [])
    files = boot + [STACK_STALL] + list(STACK_FILES)
    return d.image([d.side(files, len(boot) - 1, side=n) for n in (0, 1)])


def build_disk(spec: records.DiskSpec, parts: dict) -> bytes:
    name = spec.name
    if spec.program == "probe":
        if name.startswith("boot-"):
            return boot_error_image(parts, name[len("boot-"):])
        return handoff(parts)
    if name == "calls-load":
        return d.image([_data_side(parts, [("CASES", cases.DATA, cases.load_table().encode())], cases.LOAD_FILES)])
    if name == "calls-info":
        return d.image([_data_side(parts, [("CASES", cases.DATA, cases.info_table(cases.total_files(cases.INFO_FILES)).encode())], cases.INFO_FILES)])
    if name == "calls-write":
        return d.image([_data_side(parts, [("CASES", cases.DATA, cases.write_table(cases.total_files(cases.WRITE_FILES)).encode())], cases.WRITE_FILES)])
    if name.startswith("errors-"):
        return d.image([error_side(parts, name[len("errors-"):])])
    if name == "helpers":
        table, _ = cases.helpers_table()
        return d.image([_data_side(parts, [("HELPERS", cases.DATA, table), ("PARAMS", 0x7800, cases.params())], [])])
    if name in ("pads", "vectors"):
        return handoff(parts)
    raise ValueError("no builder for disk %r" % name)


def _decimal(v: str) -> str:
    return str(int(v[1:], 16)) if v.startswith("$") else v


def gen(out: str) -> int:
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "tags.inc"), "w") as f:
        f.write(records.tags_inc())
    for spec in records.registry().values():
        print(" ".join([spec.name, spec.program] + ["%s=%s" % (k, _decimal(v)) for k, v in spec.defines.items()]))
    with open(os.path.join(out, "save.inc"), "w") as f:
        f.write(save_inc())
    print("save save")
    print("stack stack")
    return 0


def read_parts(src: str) -> dict:
    parts = {}
    for key, files in (("probe", ("code.bin", "probe.bin")), ("vecs", ("vecs.bin",)), ("nmien", ("nmien.bin",))):
        for fn in files:
            p = os.path.join(src, fn)
            if os.path.exists(p):
                with open(p, "rb") as f:
                    parts[key] = f.read()
                break
        else:
            raise FileNotFoundError("%s: none of %s" % (src, files))
    if len(parts["probe"]) > 0x1000 or len(parts["vecs"]) != 10 or parts["nmien"] != b"\x80":
        raise ValueError("%s: code over 4 KiB, vecs.bin not 10 bytes or nmien.bin not $80" % src)
    return parts


def build(src: str, out: str) -> int:
    os.makedirs(out, exist_ok=True)
    for name, spec in records.registry().items():
        parts = read_parts(os.path.join(src, name))
        with open(os.path.join(out, name + ".fds"), "wb") as f:
            f.write(build_disk(spec, parts))
    with open(os.path.join(out, "save.fds"), "wb") as f:
        f.write(save_disk(read_parts(os.path.join(src, "save"))))
    with open(os.path.join(out, "stack.fds"), "wb") as f:
        f.write(stack_disk(read_parts(os.path.join(src, "stack"))))
    return 0


def main(argv) -> int:
    if len(argv) == 3 and argv[1] == "gen":
        return gen(argv[2])
    if len(argv) == 4 and argv[1] == "build":
        return build(argv[2], argv[3])
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
