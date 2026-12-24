/* SPDX-License-Identifier: MPL-2.0 */
/* Control blocks and their configuration, RAM size, GetSystemInfo, AdjustA0Table, the Japanese glyph calls. */
#include "kernel.h"

#define ROM_DATE (*(const uint32_t *)0xbfc00100u)
#define ROM_MAKER ((const char *)0xbfc00108u)

/* The configuration as three words, which GetConf, SetConf and the boot use and a program may write: thread count, event count, stack top
. Aligned, so that GetConf's loads share one upper half. */
__attribute__((aligned(16))) uint32_t config_record[3];

/* The blocks the table of tables points at, from fresh kernel memory. A thread that was running stays the current one, in block 0. */
void kernel_control_init(uint32_t events, uint32_t threads, uint32_t stack_top) {
    static Tcb current;
    int running = LOW32(0x108) != 0; /* cleared with the rest of RAM at boot */
    if (!threads) threads = 1;
    if (running) memcpy(&current, *(Tcb **)LOW32(0x108), sizeof current);

    SysInitMemory(0x8000e000u, 0x2000); /* kernel memory starts over */
    Excb *chains = kmalloc(4 * sizeof(Excb));
    Tcb **process = kmalloc(sizeof(Tcb *));
    Tcb *tcbs = kmalloc(threads * sizeof(Tcb));
    Evcb *evcbs = kmalloc(events * sizeof(Evcb));
    if (!chains || !process || !tcbs || !evcbs) kernel_halt();
    memset(chains, 0, 4 * sizeof(Excb));
    memset(tcbs, 0, threads * sizeof(Tcb));
    memset(evcbs, 0, events * sizeof(Evcb));
    for (uint32_t i = 0; i < threads; i++) tcbs[i].status = TCB_FREE;
    if (running) tcbs[0] = current;
    tcbs[0].status = TCB_USED;
    *process = tcbs;

    LOW32(0x100) = (uint32_t)chains;
    LOW32(0x104) = 4 * sizeof(Excb);
    LOW32(0x108) = (uint32_t)process;
    LOW32(0x10c) = sizeof(Tcb *);
    LOW32(0x110) = (uint32_t)tcbs;
    LOW32(0x114) = threads * sizeof(Tcb);
    LOW32(0x120) = (uint32_t)evcbs;
    LOW32(0x124) = events * sizeof(Evcb);
    config_record[0] = threads;
    config_record[1] = events;
    config_record[2] = stack_top;
}

/* The drive's five events live in the blocks that SetConf replaces. */
extern void cd_after_setconf(void) __attribute__((weak));

static int SetConf(uint32_t events, uint32_t threads, uint32_t stack_top) {
    irq_off();
    kernel_control_init(events, threads, stack_top);
    default_handlers_install();
    if (cd_after_setconf) cd_after_setconf();
    ExitCriticalSection();
    return 0;
}

static int SetMem(uint32_t megabytes) {
    if (megabytes != 2 && megabytes != 8) return 0;
    RAM_SIZE_REG = (RAM_SIZE_REG & ~0x700u) | (megabytes == 8 ? 0x300u : 0);
    LOW32(0x60) = megabytes;
    return 0;
}

static uint32_t GetSystemInfo(uint32_t index) {
    static const uint16_t halfwords[] = {0, 0x400, 0, 0x200, 0, 0, 1, 1, 1};
    if (index == 0) return ROM_DATE;
    if (index == 1) return 3;
    if (index == 2) return (uint32_t)ROM_MAKER;
    if (index == 5) return LOW32(0x60) << 10;
    if (index >= 6 && index <= 0x0e) return halfwords[index - 6];
    return 0;
}

/* C(1Ch): the file and terminal entries of the B table, mirrored into the A table. */
static void AdjustA0Table(void) {
    for (int i = 0; i < 10; i++) A_TABLE[i] = kernel_b_table[0x32 + i];
    for (int i = 0; i < 4; i++) A_TABLE[0x3b + i] = kernel_b_table[0x3c + i];
}

/* B(51h) and B(53h): where a Japanese character's glyph is, and where within its set. */
static uint32_t Krom2RawAdd(uint32_t code) {
    int32_t place = krom_place(code);
    return place < 0 ? 0xffffffffu : (uint32_t)kanji_glyphs + (uint32_t)place * 30;
}

static int32_t Krom2Offset(uint32_t code) { return krom_offset(code); }

void misc_install(void) {
    setB(0x51, Krom2RawAdd);
    setB(0x53, Krom2Offset);
    setA(0x9c, SetConf);
    setA(0x9d, GetConf);
    setA(0x9f, SetMem);
    setA(0xb4, GetSystemInfo);
    setC(0x1c, AdjustA0Table);
}
