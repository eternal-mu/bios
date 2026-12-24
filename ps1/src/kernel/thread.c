/* SPDX-License-Identifier: MPL-2.0 */
/* Threads (psx-spx, "BIOS Thread Functions"). Handles are FF000000h plus the block's number. A switch is a syscall that changes which TCB
   the exception exit restores. */
#include "kernel.h"

int change_thread_syscall(Tcb *next);

static Tcb *blocks(void) { return (Tcb *)LOW32(0x110); }
static uint32_t block_count(void) { return LOW32(0x114) / sizeof(Tcb); }

static int get_free_TCB_slot(void) {
    for (uint32_t i = 0; i < block_count(); i++)
        if (blocks()[i].status == TCB_FREE) return (int)i;
    return -1;
}

static int OpenTh(uint32_t pc, uint32_t sp, uint32_t gp) {
    int i = get_free_TCB_slot();
    if (i < 0) return -1;
    Tcb *t = &blocks()[i];
    t->status = TCB_USED;
    t->unused = 0x1000; /* psx-spx: "Not used (set to 1000h by OpenTh)" */
    t->epc = pc;
    t->reg[28] = gp;
    t->reg[29] = sp;
    t->reg[30] = sp; /* every other word, SR too, is what the block last held */
    return (int)(0xff000000u | (uint32_t)i);
}

static int CloseTh(uint32_t thread) {
    uint32_t i = thread & 0xffff;
    if (i < block_count()) blocks()[i].status = TCB_FREE;
    return 1;
}

static int ChangeTh(uint32_t thread) {
    uint32_t i = thread & 0xffff;
    if (i >= block_count()) return 1;
    return change_thread_syscall(&blocks()[i]);
}

void threads_install(void) {
    setB(0x0e, OpenTh);
    setB(0x0f, CloseTh);
    setB(0x10, ChangeTh);
    setC(0x05, get_free_TCB_slot);
}
