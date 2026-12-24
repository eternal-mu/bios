# SPDX-License-Identifier: MPL-2.0
"""The one definition of the PS1 probe's addresses and numbers. build.sh turns it into layout.h for probe.c; tools/ps1run imports it."""

LOAD = 0x80010000          # where the probe is linked
STACK = 0x801FFF00         # the STACK line of the disc's SYSTEM.CNF
THREADS = 4                # its TCB line
EVENTS = 16                # its EVENT line

RESULT = 0x80080000        # magic, entry snapshot, helper addresses
QUEUE = 0x80081000         # go, count, done, then entries
RESULTS = 0x80084000       # two words an entry: v0, finished
SCRATCH = 0x80090000       # buffers the runner fills and reads back
SCRATCH_SIZE = 0x10000
MAGIC = 0x31534F50         # "POS1"

QUEUE_HEADER = 4           # words: go, count, done, spare
ENTRY_WORDS = 9            # op, table or address, function, six arguments
QUEUE_MAX = 320

# The second program on the disc (SUB.EXE), for LoadTest, Load and Exec: it records its arguments and registers at SUB_OUT and returns.
SUB_AT = 0x800A0000
SUB_OUT = 0x8009F000       # a0, a1, gp, sp
SUB_FILL = 0x8009F100      # its header's memfill region
SUB_FILL_SIZE = 0x40
SUB_GP = 0x12345670
SUB_STACK = 0x8009E000     # sp = stack base + size
SUB_STACK_SIZE = 0x800

OP_CALL, OP_FN, OP_READ32, OP_WRITE32, OP_READ16, OP_WRITE16, OP_SPIN, OP_SYSCALL = 1, 2, 3, 4, 5, 6, 7, 8

# Words of the entry snapshot, after the magic word at RESULT + 0.
SNAPSHOT = ["sp", "gp", "fp", "ra", "a0", "a1", "sr", "cause", "i_mask", "i_stat", "dpcr", "dicr", "gpustat", "spucnt", "spu_main_l", "spu_main_r",
            "spu_cd_l", "spu_cd_r", "spu_reverb_l", "spu_reverb_r", "gte_ofx", "gte_ofy", "gte_h", "gte_zsf3", "gte_zsf4",
            "vec_80", "vec_a0", "vec_b0", "vec_c0", "ram_size", "tot_excb", "tot_excb_size", "tot_pcb", "tot_pcb_size", "tot_tcb", "tot_tcb_size",
            "tot_evcb", "tot_evcb_size", "cmdline", "timer1_mode"]
SNAPSHOT_AT = 4            # byte offset of the first snapshot word from RESULT
HELPERS_AT = 0x200         # byte offset of the helper address table from RESULT
# Functions of the probe a call can be handed (their addresses are only known to the probe itself).
HELPERS = ["counter_cb", "compare_words", "thread_fn", "irq_verifier", "irq_handler", "do_break", "do_overflow", "setjmp_round_trip",
           "registers_survive", "timer_wait", "vblank_wait", "atexit_fn", "printf_call", "counters"]
# Words at the "counters" helper address, in this order.
COUNTERS = ["callback", "thread_runs", "irq_verifier", "irq_handler", "thread_arg", "exit"]
