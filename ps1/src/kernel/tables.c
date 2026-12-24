/* SPDX-License-Identifier: MPL-2.0 */
/* The A0h, B0h and C0h tables: every slot holds something that returns (or halts where that is documented) before each part fills its own. */
#include "kernel.h"

Fn kernel_b_table[B_COUNT];
Fn kernel_c_table[C_COUNT];
volatile uint32_t kernel_unimplemented;

extern void stub_a(void), stub_b(void), stub_c(void);
extern uint32_t vector_exception[4], vector_a[4], vector_b[4], vector_c[4];

int kernel_stub(uint32_t table, uint32_t number) {
    kernel_unimplemented = table << 16 | number;
    return 0;
}

static int return_zero(void) { return 0; }
void kernel_halt(void) {
    irq_off();
    for (;;) {}
}
void SystemErrorUnresolvedException(void) { kernel_halt(); }
void SystemError(int type, int code) {
    (void)type;
    (void)code;
    kernel_halt();
}

static void copy_words(uint32_t at, const uint32_t *from) {
    for (int i = 0; i < 4; i++) LOW32(at + 4 * i) = from[i];
}

static void init_vectors(void) {
    copy_words(0xa0, vector_a);
    copy_words(0xb0, vector_b);
    copy_words(0xc0, vector_c);
    FlushCache();
}

static void install_exception_handlers(void) {
    copy_words(0x80, vector_exception);
    copy_words(0x00, vector_exception); /* what a read through a null pointer finds (psx-spx, "Garbage Area") */
    FlushCache();
}

extern void warm_entry(void); /* reset.s */
static Fn *get_b0_table(void) { return kernel_b_table; }
static Fn *get_c0_table(void) { return kernel_c_table; }

typedef struct { uint8_t first, last; } Range;

static void fill(void (*set)(int, Fn), const Range *ranges, int count, Fn with) {
    for (int i = 0; i < count; i++)
        for (int n = ranges[i].first; n <= ranges[i].last; n++) set(n, with);
}
static void put_a(int n, Fn f) { A_TABLE[n] = f; }
static void put_b(int n, Fn f) { kernel_b_table[n] = f; }
static void put_c(int n, Fn f) { kernel_c_table[n] = f; }
#define RANGES(r) r, (int)(sizeof(r) / sizeof(r[0]))

void kernel_tables_init(void) {
    static const Range a_zero[] = {{0x52, 0x52}, {0x57, 0x5a}, {0x73, 0x77}, {0x79, 0x7b}, {0x7d, 0x7d}, {0x7f, 0x80}, {0x82, 0x8f}, {0xb0, 0xb1}, {0xb3, 0xb3}};
    static const Range a_halt[] = {{0x06, 0x06}, {0x3a, 0x3a}, {0x4f, 0x50}, {0x53, 0x53}, {0x9a, 0x9b}};
    static const Range b_halt[] = {{0x1a, 0x1f}, {0x21, 0x23}, {0x2a, 0x2b}, {0x38, 0x38}, {0x52, 0x52}, {0x5a, 0x5a}};
    static const Range c_zero[] = {{0x09, 0x09}, {0x0e, 0x11}, {0x14, 0x14}}; /* 09h: nothing to zero-fill */
    static const Range c_halt[] = {{0x0b, 0x0b}};
    for (int i = 0; i < A_COUNT; i++) A_TABLE[i] = stub_a;
    for (int i = 0; i < B_COUNT; i++) kernel_b_table[i] = stub_b;
    for (int i = 0; i < C_COUNT; i++) kernel_c_table[i] = stub_c;
    fill(put_a, RANGES(a_zero), (Fn)return_zero);
    fill(put_a, RANGES(a_halt), (Fn)kernel_halt);
    fill(put_b, RANGES(b_halt), (Fn)kernel_halt);
    fill(put_c, RANGES(c_zero), (Fn)return_zero);
    fill(put_c, RANGES(c_halt), (Fn)kernel_halt);
    setA(0x40, SystemErrorUnresolvedException);
    setA(0x44, FlushCache);
    setA(0x45, init_vectors);
    setA(0xa0, warm_entry);
    setA(0xa1, SystemError);
    setB(0x56, get_c0_table);
    setB(0x57, get_b0_table);
    setC(0x07, install_exception_handlers);
    install_exception_handlers();
    init_vectors();
}
