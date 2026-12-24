# SPDX-License-Identifier: MPL-2.0
"""The one place the Saturn test disc and its runner agree on: addresses, the result block, the register snapshot list and the system-call table.

`python3 layout.py <out.h>` writes the C header the disc program is built from; `tools/saturnrun` imports this module, so the program and
the runner never keep two copies. Every address here is public hardware or documented BIOS interface (the SCU, VDP, SMPC and SH-2 register
maps, and the BIOS function slots the free SDKs call through), never read from a BIOS image.
"""
from __future__ import annotations

import sys
from typing import List, NamedTuple

# --- memory map (high work RAM, 0x06000000..0x060FFFFF; the BIOS owns the first 8 KiB) ------------------------------------------------------
IP_ADDR = 0x06002000          # the BIOS loads the initial program here
FIRST_READ_ADDR = 0x06004000  # and the first file of the disc here
MASTER_STACK = 0x060FF000     # header Stack-M: the BIOS leaves the master SH-2's r15 here at hand-off
SLAVE_STACK = 0x060FE000
RES = 0x06080000              # the result block (the queue ends before 0x9000; the tables start at O_TABLE), read and written by the runner
FIRST_READ_SIZE = 0x20000     # the first-read size in the header (the disc format has a minimum when one is given); the file is padded to it
IP_SIZE = 0x1100              # initial program size in the header (more than 4 KiB, as the disc format asks)
AREA_ENTRY = (0xE00, 0xE20, 0xE40, 0xE60)   # J/T, U, E entry stubs inside the initial program; the BIOS jumps to the one for its region
INIT_OFFSET = 0xE80           # common entry code after the four stubs
SECURITY_OFFSET, SECURITY_SIZE = 0x100, 0xD00   # the licence area a console may demand; supplied at build time, never stored here

# --- result block ------------------------------------------------------------------------------------------------------------------------
UNCACHED = 0x20000000        # address bit that selects the cache-through mirror; the disc and the BIOS read what the runner writes through it
MAGIC = 0x53415448            # "SATH"
O_MAGIC, O_STAGE, O_SUM_OK, O_SUM_SEEN = 0x00, 0x04, 0x08, 0x0C
STAGE_ENTRY, STAGE_FIRST_READ, STAGE_SNAPSHOT, STAGE_READY = 1, 2, 3, 4
O_ENTRY = 0x10                # r0..r15, then SR, GBR, VBR, PR: 20 words
ENTRY_NAMES = tuple("r%d" % i for i in range(16)) + ("sr", "gbr", "vbr", "pr")
O_VEC = 0x100                 # 256 words: the vector table at VBR
VEC_WORDS = 256
O_SNAP = 0x500                # one word per snapshot item
O_Q = 0x1000                  # command queue: go, done, count, progress, then entries
O_ENT = 0x1010
ENT_SIZE = 32                 # fn, a0, a1, a2, then results ret, x0, x1, x2
Q_MAX = 1024
O_TABLE = 0x10000             # priority tables the runner fills, TABLE_BYTES each, one per priority-table call in a batch
TABLE_WORDS = 16
TABLE_BYTES = TABLE_WORDS * 4

# --- the play disc (play.c): one program run three times, with a soft reset between, and what it leaves for the runner ------------------------
PLAY = 0x060B0000
PLAY_WORDS = ("magic", "stage", "want", "irq_count", "irqs_in_60", "cd_reads", "cd_irqs", "saved", "slave_count", "slave_read", "slave_ran",
              "reset_seen", "clean", "irqs_again", "kept", "changes", "refused", "disc2_data", "booted_disc",
              "slave_set", "slave_chg", "mask_after", "slave_done", "rom_calls")
DATA_SECTORS = 16             # the play disc's data file, DATA.BIN: each word is its disc number in the top byte and its index below
DATA_LSN = 85                 # where it lands: the file after the first-read program (21 + FIRST_READ_SIZE / 2048)


# --- the return disc (back.c): a program that calls the BIOS's own screen, is started again from it, and records the hand-off both times ----
BACK = 0x060B0000
BACK_MARK = 0x4241434B         # "BACK", left in the power-on clear memory by the first run
BACK_RESET_MARK = 0x52534554   # "RSET", in its second word: the reset button has been asked for
BACK_STATE_AT = 0x100          # one word per BACK_STATE item, read at the program's entry before it touches anything
BACK_WORDS = ("magic", "stage", "irqs", "slave_ran", "disc_ok",                     # what the second run saw working
              "busy_dma", "busy_slave", "busy_clock",                                # that the first run really left the machine busy
              "reset_armed", "reset_d0en", "reset_dma",                              # the run after the reset button: what was set, what is left
              "vectors", "slots", "priority", "semaphores", "scu_funcs", "dirt_low", "dirt_high", "dotsel", "header")
BACK_RECORDED, BACK_CALLING, BACK_RETURNED, BACK_AGAIN, BACK_DONE, BACK_RESET, BACK_RESET_DONE = 1, 2, 3, 4, 5, 6, 7


class State(NamedTuple):
    name: str
    addr: int
    width: int
    mask: int = 0xFFFFFFFF     # the bits that do not depend on the moment they are read
    group: str = "machine"     # "machine": interrupts, on-chip, SCU, SMPC, CD; "video": VDP1, VDP2, SCSP


# What the second start's program must find as the first did. Registers that only count, or whose flags follow the display, are masked off or left out,
# and so are the watchdog's two reserved bits (0x18), which one core drops on a write.
BACK_STATE: List[State] = [
    State("smpc_sf", 0x20100063, 1), State("smpc_ddr1", 0x20100079, 1), State("smpc_ddr2", 0x2010007B, 1), State("smpc_iosel", 0x2010007D, 1),
    State("smpc_exle", 0x2010007F, 1),
    State("scu_asr0", 0x25FE00B0, 4), State("scu_asr1", 0x25FE00B4, 4), State("scu_aref", 0x25FE00B8, 4), State("scu_rsel", 0x25FE00C4, 4),
    State("scu_aiack", 0x25FE00A8, 4), State("scu_dsta", 0x25FE007C, 4),
    State("cd_hirq", 0x25890008, 2, 0x003E), State("cd_hirqmask", 0x2589000C, 2),
    State("bios_mask", 0x06000348, 4), State("bios_clock", 0x06000324, 4), State("bup_table", 0x06000354, 4),
    State("sh_ccr", 0xFFFFFE92, 1), State("sh_tier", 0xFFFFFE10, 1), State("sh_ftcsr", 0xFFFFFE11, 1, 0x81), State("sh_tcr", 0xFFFFFE16, 1),
    State("sh_iprb", 0xFFFFFE60, 2), State("sh_vcra", 0xFFFFFE62, 2), State("sh_vcrb", 0xFFFFFE64, 2), State("sh_vcrc", 0xFFFFFE66, 2),
    State("sh_vcrd", 0xFFFFFE68, 2), State("sh_drcr0", 0xFFFFFE71, 1), State("sh_drcr1", 0xFFFFFE72, 1), State("sh_wtcsr", 0xFFFFFE80, 1, 0x67),
    State("sh_sbycr", 0xFFFFFE91, 1), State("sh_icr", 0xFFFFFEE0, 2, 0x7FFF), State("sh_ipra", 0xFFFFFEE2, 2), State("sh_vcrwdt", 0xFFFFFEE4, 2),
    State("sh_vcrdiv", 0xFFFFFF0C, 4), State("sh_dvcr", 0xFFFFFF08, 4), State("sh_bbra", 0xFFFFFF48, 2), State("sh_bbrb", 0xFFFFFF68, 2),
    State("sh_chcr0", 0xFFFFFF8C, 4), State("sh_chcr1", 0xFFFFFF9C, 4), State("sh_vcrdma0", 0xFFFFFFA0, 4), State("sh_vcrdma1", 0xFFFFFFA8, 4),
    State("sh_dmaor", 0xFFFFFFB0, 4), State("sh_bcr1", 0xFFFFFFE0, 4), State("sh_bcr2", 0xFFFFFFE4, 4), State("sh_wcr", 0xFFFFFFE8, 4),
    State("sh_mcr", 0xFFFFFFEC, 4),
    State("vdp1_modr", 0x25D00016, 2, group="video"),
    State("vdp2_tvmd", 0x25F80000, 2, group="video"), State("vdp2_exten", 0x25F80002, 2, group="video"),
    State("vdp2_vrsize", 0x25F80006, 2, group="video"), State("vdp2_ramctl", 0x25F8000E, 2, group="video"),
    State("vdp2_bgon", 0x25F80020, 2, group="video"), State("vdp2_spctl", 0x25F800E0, 2, group="video"),
    State("vdp2_prisa", 0x25F800F0, 2, group="video"), State("vdp2_clofen", 0x25F80110, 2, group="video"),
    State("scsp_mvol", 0x25B00400, 2, group="video"), State("scsp_mcieb", 0x25B0042A, 2, group="video"),
    State("scsp_scieb", 0x25B0041E, 2, group="video"), State("scsp_slot0", 0x25B00000, 2, group="video"),
    State("scsp_send16", 0x25B00216, 2, group="video"), State("scsp_send17", 0x25B00236, 2, group="video"),
]

class Snap(NamedTuple):
    name: str
    addr: int
    width: int


# Registers and BIOS words the disc copies at hand-off, in order. Write-only registers (the SCU interrupt mask among them) read back as zero and are left out;
# the runner compares, it does not interpret.
SNAPSHOT: List[Snap] = [
    Snap("smpc_sr", 0x20100061, 1), Snap("smpc_sf", 0x20100063, 1), Snap("smpc_pdr1", 0x20100075, 1), Snap("smpc_pdr2", 0x20100077, 1),
    Snap("smpc_ddr1", 0x20100079, 1), Snap("smpc_ddr2", 0x2010007B, 1), Snap("smpc_iosel", 0x2010007D, 1), Snap("smpc_exle", 0x2010007F, 1),
    Snap("scu_ist", 0x25FE00A4, 4), Snap("scu_aref", 0x25FE00B8, 4), Snap("scu_rsel", 0x25FE00C4, 4),
    Snap("scu_ver", 0x25FE00C8, 4),
    Snap("vdp1_tvmr", 0x25D00000, 2), Snap("vdp1_fbcr", 0x25D00002, 2), Snap("vdp1_edsr", 0x25D00010, 2), Snap("vdp1_modr", 0x25D00016, 2),
    Snap("vdp2_tvmd", 0x25F80000, 2), Snap("vdp2_exten", 0x25F80002, 2), Snap("vdp2_tvstat", 0x25F80004, 2), Snap("vdp2_vrsize", 0x25F80006, 2),
    Snap("vdp2_ramctl", 0x25F8000E, 2), Snap("vdp2_bgon", 0x25F80020, 2), Snap("vdp2_prisa", 0x25F800F0, 2), Snap("vdp2_spctl", 0x25F800E0, 2),
    Snap("scsp_mvol", 0x25B00400, 2), Snap("cd_hirq", 0x25890008, 2), Snap("cd_hirqmask", 0x2589000C, 2),
    Snap("bios_mask", 0x06000348, 4), Snap("bios_clock", 0x06000324, 4),
]
SNAP_INDEX = {s.name: i for i, s in enumerate(SNAPSHOT)}

# --- the BIOS function slots a game calls through (word at the address = function pointer; data slots hold a value) ---------------------------
SLOTS = {
    "pri_table_set": 0x06000280, "cd_player": 0x0600026C, "scu_ihr_set": 0x06000300, "scu_ihr_get": 0x06000304, "cpu_ihr_set": 0x06000310,
    "cpu_ihr_get": 0x06000314, "clock_set": 0x06000320, "mask_set": 0x06000340, "mask_chg": 0x06000344,
}
SLOT_SNAPSHOT = tuple(SLOTS.values()) + (0x06000A80,)   # the words the runner reads from RAM after the disc ran: the slots and the priority table
BIOS_MASK_WORD = 0x06000348    # the stored SCU mask (data)
BIOS_CLOCK_WORD = 0x06000324   # the stored clock mode (data)
ROM_CALLS = (0x000005E4, 0x000005E8, 0x000005EC)   # fixed ROM longwords, each a routine the licence object calls when a program runs it again
PRI_TABLE = 0x06000A80         # the priority table the BIOS keeps (data, TABLE_WORDS words)
VECTOR_BASE = 0x06000000       # where the BIOS places the master's vector table (VBR)

# Calls the queue runs. "fn" is the number in an entry; the runner names them.
FUNCS = {"scu_ihr_set": 0, "scu_ihr_get": 1, "cpu_ihr_set": 2, "cpu_ihr_get": 3, "mask_set": 4, "mask_chg": 5, "pri_table_set": 6, "clock_set": 7}
# Valid input domains for the fuzz: SCU interrupt numbers, CPU vector numbers a game may hook, both documented by the free SDKs.
SCU_VECTORS = tuple(range(0x40, 0x4E))
CPU_VECTORS = tuple(range(0x60, 0x80))   # the on-chip peripheral vectors, free for a game to hook; 0x40..0x5F belong to the SCU dispatcher


def header(path: str) -> None:
    lines = ["/* SPDX-License-Identifier: MPL-2.0 */", "/* Generated by layout.py; do not edit. */", "#ifndef LAYOUT_H", "#define LAYOUT_H"]
    def d(n, v):
        lines.append("#define %s 0x%08XU" % (n, v))
    for n, v in (("RES", RES), ("MAGIC", MAGIC), ("O_STAGE", O_STAGE), ("O_SUM_OK", O_SUM_OK), ("O_SUM_SEEN", O_SUM_SEEN), ("O_VEC", O_VEC),
                 ("VEC_WORDS", VEC_WORDS), ("O_SNAP", O_SNAP), ("O_Q", O_Q), ("O_ENT", O_ENT), ("ENT_SIZE", ENT_SIZE), ("Q_MAX", Q_MAX),
                 ("STAGE_FIRST_READ", STAGE_FIRST_READ), ("STAGE_SNAPSHOT", STAGE_SNAPSHOT), ("STAGE_READY", STAGE_READY),
                 ("BIOS_MASK_WORD", BIOS_MASK_WORD), ("PRI_TABLE", PRI_TABLE),
                 ("ROM_CALL_0", ROM_CALLS[0]), ("ROM_CALL_1", ROM_CALLS[1]), ("ROM_CALL_2", ROM_CALLS[2])):
        d(n, v)
    for k, v in SLOTS.items():
        d("SLOT_" + k.upper(), v)
    for k, v in FUNCS.items():
        d("FN_" + k.upper(), v)
    d("PLAY", PLAY)
    for i, name in enumerate(PLAY_WORDS):
        d("P_" + name.upper(), 4 * i)
    for n, v in (("PLAY_COUNT", len(PLAY_WORDS)), ("DATA_SECTORS", DATA_SECTORS), ("DATA_LSN", DATA_LSN)):
        d(n, v)
    for n, v in (("BACK", BACK), ("BACK_MARK", BACK_MARK), ("BACK_RESET_MARK", BACK_RESET_MARK), ("BACK_STATE_AT", BACK_STATE_AT), ("BACK_RECORDED", BACK_RECORDED),
                 ("BACK_CALLING", BACK_CALLING), ("BACK_RETURNED", BACK_RETURNED), ("BACK_AGAIN", BACK_AGAIN), ("BACK_DONE", BACK_DONE),
                 ("BACK_RESET", BACK_RESET), ("BACK_RESET_DONE", BACK_RESET_DONE)):
        d(n, v)
    for i, name in enumerate(BACK_WORDS):
        d("B_" + name.upper(), 4 * i)
    lines.append("#define BACK_STATE_COUNT %d" % len(BACK_STATE))
    lines.append("#define SNAP_COUNT %d" % len(SNAPSHOT))
    lines.append("struct snap { unsigned addr, width; };")
    lines.append("static const struct snap snap_table[SNAP_COUNT] = {")
    lines += ["    { 0x%08X, %d }, /* %s */" % (s.addr, s.width, s.name) for s in SNAPSHOT]
    lines += ["};", "static const struct snap back_table[BACK_STATE_COUNT] = {"]
    lines += ["    { 0x%08X, %d }, /* %s */" % (x.addr, x.width, x.name) for x in BACK_STATE]
    lines += ["};", "#endif", ""]
    with open(path, "w") as f:
        f.write("\n".join(lines))


def asm_constants(path: str) -> None:
    """The constants ip.S, start.S and link.ld use, as `.set` lines (gas) and plain assignments (ld)."""
    consts = (("IP_ADDR", IP_ADDR), ("FIRST_READ", FIRST_READ_ADDR), ("MASTER_STACK", MASTER_STACK), ("SLAVE_STACK", SLAVE_STACK), ("RES", RES),
              ("IP_SIZE", IP_SIZE), ("O_STAGE", O_STAGE), ("O_ENTRY", O_ENTRY), ("FIRST_SIZE", FIRST_READ_SIZE))
    with open(path, "w") as f:
        if path.endswith(".ld"):
            f.write("".join("%s = 0x%X;\n" % c for c in consts))
        else:
            f.write("".join("    .set %s, 0x%X\n" % c for c in consts))


if __name__ == "__main__":
    out = sys.argv[1]
    header(out + "/layout.h")
    asm_constants(out + "/layout.inc")
    asm_constants(out + "/layout.ld")
