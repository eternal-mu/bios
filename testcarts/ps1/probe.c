// SPDX-License-Identifier: MPL-2.0
// The PlayStation probe: a PS-EXE the test disc boots. It records the state it was entered with, then performs the calls the runner queues in RAM
// (tools/ps1run). Addresses and numbers come from ps1layout.py (build.sh writes layout.h). It reaches the BIOS only through the A0h, B0h and C0h
// entries and the syscall instruction.
#include <stdint.h>

#include "layout.h"

int ps1call(uint32_t table, uint32_t function, const uint32_t args[6]);
uint32_t ps1syscall(uint32_t number, uint32_t a1);
void do_break(void);
void do_overflow(void);
uint32_t registers_survive(uint32_t loops);

#define REG32(a) (*(volatile uint32_t *)(a))
#define REG16(a) (*(volatile uint16_t *)(a))

static volatile uint32_t s_counters[8];

static void counter_cb(void) { s_counters[CNT_callback]++; }

static int compare_words(const void *a, const void *b) {
    uint32_t x = *(const uint32_t *)a, y = *(const uint32_t *)b;
    return x < y ? -1 : x > y;
}

// Runs as a second thread: count, then hand control back to the first thread (B0:10h ChangeThread).
static void thread_fn(uint32_t arg) {
    for (;;) {
        s_counters[CNT_thread_runs]++;
        s_counters[CNT_thread_arg] = arg;
        uint32_t args[6] = {0xff000000};
        ps1call(0xb0, 0x10, args);
    }
}

// A chain entry of its own (C0:02h SysEnqIntRP): the verifier takes the vertical blank, the handler gets what the verifier returned.
static int irq_verifier(void) {
    if (!(REG32(0x1f801070) & REG32(0x1f801074) & 1)) return 0;
    s_counters[CNT_irq_verifier]++;
    return 7;
}

static void irq_handler(int value) { s_counters[CNT_irq_handler] += value; }

uint32_t bios_setjmp(uint32_t *buffer) __attribute__((returns_twice));

static uint32_t setjmp_round_trip(uint32_t value) {
    static uint32_t buffer[13];
    static volatile uint32_t passes;
    passes = 0;
    uint32_t got = bios_setjmp(buffer);
    if (passes++ == 0) {
        uint32_t back[6] = {(uint32_t)buffer, value};
        ps1call(0xa0, 0x14, back);
        return 0xdeadbeef;
    }
    return got;
}

static void timer_wait(uint32_t loops) {
    for (volatile uint32_t i = 0; i < loops; i++);
}

// Waits for `count` vertical blanks by watching the counter a callback event keeps, with a bound so a kernel with no vblank cannot hang it.
static uint32_t vblank_wait(uint32_t count) {
    uint32_t seen = 0, start = REG32(0x1f801110);
    for (uint32_t spin = 0; spin < 4000000 && seen < count; spin++) {
        uint32_t now = REG32(0x1f801814) >> 31;
        if (now != (start & 1)) {
            start = now;
            seen++;
        }
    }
    return seen;
}

static void atexit_fn(void) { s_counters[CNT_exit]++; }

static uint32_t printf_call(uint32_t format, uint32_t a, uint32_t b) {
    uint32_t args[6] = {format, a, b};
    return ps1call(0xa0, 0x3f, args);
}

static void snapshot(void) {
    volatile uint32_t *r = (volatile uint32_t *)(RESULT + SNAPSHOT_AT);
    r[SNAP_i_mask] = REG32(0x1f801074);
    r[SNAP_i_stat] = REG32(0x1f801070);
    r[SNAP_dpcr] = REG32(0x1f8010f0);
    r[SNAP_dicr] = REG32(0x1f8010f4);
    r[SNAP_gpustat] = REG32(0x1f801814);
    r[SNAP_spucnt] = REG16(0x1f801daa);
    r[SNAP_spu_main_l] = REG16(0x1f801d80);
    r[SNAP_spu_main_r] = REG16(0x1f801d82);
    r[SNAP_spu_cd_l] = REG16(0x1f801db0);
    r[SNAP_spu_cd_r] = REG16(0x1f801db2);
    r[SNAP_spu_reverb_l] = REG16(0x1f801d84);
    r[SNAP_spu_reverb_r] = REG16(0x1f801d86);
    if (r[SNAP_sr] & 0x40000000) {   // coprocessor 2 usable
        uint32_t v;
        __asm__ volatile("cfc2 %0, $24\n nop" : "=r"(v));
        r[SNAP_gte_ofx] = v;
        __asm__ volatile("cfc2 %0, $25\n nop" : "=r"(v));
        r[SNAP_gte_ofy] = v;
        __asm__ volatile("cfc2 %0, $26\n nop" : "=r"(v));
        r[SNAP_gte_h] = v;
        __asm__ volatile("cfc2 %0, $29\n nop" : "=r"(v));
        r[SNAP_gte_zsf3] = v;
        __asm__ volatile("cfc2 %0, $30\n nop" : "=r"(v));
        r[SNAP_gte_zsf4] = v;
    }
    r[SNAP_vec_80] = REG32(0x80000080);
    r[SNAP_vec_a0] = REG32(0x800000a0);
    r[SNAP_vec_b0] = REG32(0x800000b0);
    r[SNAP_vec_c0] = REG32(0x800000c0);
    r[SNAP_ram_size] = REG32(0x80000060);
    r[SNAP_tot_excb] = REG32(0x80000100);
    r[SNAP_tot_excb_size] = REG32(0x80000104);
    r[SNAP_tot_pcb] = REG32(0x80000108);
    r[SNAP_tot_pcb_size] = REG32(0x8000010c);
    r[SNAP_tot_tcb] = REG32(0x80000110);
    r[SNAP_tot_tcb_size] = REG32(0x80000114);
    r[SNAP_tot_evcb] = REG32(0x80000120);
    r[SNAP_tot_evcb_size] = REG32(0x80000124);
    r[SNAP_cmdline] = REG32(0x80000180);
    r[SNAP_timer1_mode] = REG32(0x1f801114);
}

void probeMain(void) {
    snapshot();
    volatile uint32_t *helpers = (volatile uint32_t *)(RESULT + HELPERS_AT);
    helpers[HELP_counter_cb] = (uint32_t)counter_cb;
    helpers[HELP_compare_words] = (uint32_t)compare_words;
    helpers[HELP_thread_fn] = (uint32_t)thread_fn;
    helpers[HELP_irq_verifier] = (uint32_t)irq_verifier;
    helpers[HELP_irq_handler] = (uint32_t)irq_handler;
    helpers[HELP_do_break] = (uint32_t)do_break;
    helpers[HELP_do_overflow] = (uint32_t)do_overflow;
    helpers[HELP_setjmp_round_trip] = (uint32_t)setjmp_round_trip;
    helpers[HELP_registers_survive] = (uint32_t)registers_survive;
    helpers[HELP_timer_wait] = (uint32_t)timer_wait;
    helpers[HELP_vblank_wait] = (uint32_t)vblank_wait;
    helpers[HELP_atexit_fn] = (uint32_t)atexit_fn;
    helpers[HELP_printf_call] = (uint32_t)printf_call;
    helpers[HELP_counters] = (uint32_t)s_counters;
    volatile uint32_t *queue = (volatile uint32_t *)QUEUE;
    queue[0] = queue[1] = queue[2] = 0;
    REG32(RESULT) = MAGIC;
    for (;;) {
        if (!queue[0]) continue;
        uint32_t count = queue[1];
        volatile uint32_t *results = (volatile uint32_t *)RESULTS;
        for (uint32_t i = 0; i < count && i < QUEUE_MAX; i++) {
            volatile uint32_t *e = queue + QUEUE_HEADER + i * ENTRY_WORDS;
            uint32_t op = e[0], at = e[1], function = e[2], args[6], v = 0;
            for (int k = 0; k < 6; k++) args[k] = e[3 + k];
            switch (op) {
                case OP_CALL: v = ps1call(at, function, args); break;
                case OP_FN: v = ((uint32_t(*)(uint32_t, uint32_t, uint32_t, uint32_t))at)(args[0], args[1], args[2], args[3]); break;
                case OP_READ32: v = REG32(at); break;
                case OP_WRITE32: REG32(at) = args[0]; break;
                case OP_READ16: v = REG16(at); break;
                case OP_WRITE16: REG16(at) = args[0]; break;
                case OP_SPIN: timer_wait(args[0]); break;
                case OP_SYSCALL: v = ps1syscall(args[0], args[1]); break;
            }
            results[i * 2] = v;
            results[i * 2 + 1] = 1;
            queue[2] = i + 1;
        }
        queue[0] = 0;
    }
}
