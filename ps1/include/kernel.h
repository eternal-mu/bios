/* SPDX-License-Identifier: MPL-2.0 */
/* The kernel's interface: call tables, control blocks, events, threads, heap and the C library. */
#ifndef KERNEL_H
#define KERNEL_H

#include "hw.h"

#define KSEG0(a) ((void *)(0x80000000u | (a)))
#define LOW32(a) MMIO32(0x80000000u | (a))

/* ---- call tables (psx-spx, "BIOS Function Summary") ---- */
#define A_COUNT 0xc0
#define B_COUNT 0x5e
#define C_COUNT 0x1e
typedef void (*Fn)(void);
extern Fn kernel_b_table[B_COUNT];
extern Fn kernel_c_table[C_COUNT];
#define A_TABLE ((Fn *)0x80000200u)
#define setA(n, f) (A_TABLE[n] = (Fn)(f))
#define setB(n, f) (kernel_b_table[n] = (Fn)(f))
#define setC(n, f) (kernel_c_table[n] = (Fn)(f))
void kernel_tables_init(void);
extern volatile uint32_t kernel_unimplemented; /* table << 16 | number of the last stub reached */

/* ---- Japanese glyphs (krom.c; the glyphs are boot/kanji.c, in ROM) ---- */
extern const unsigned char kanji_glyphs[];
int32_t krom_glyph(uint32_t code);
int32_t krom_offset(uint32_t code);
int32_t krom_place(uint32_t code);

/* ---- control blocks (psx-spx, "BIOS Control Blocks") ---- */
typedef struct {
    uint32_t status, unused;
    uint32_t reg[32];
    uint32_t epc, hi, lo, sr, cause;
    uint32_t spare[9];
} Tcb;
#define TCB_FREE 0x1000
#define TCB_USED 0x4000

typedef struct {
    uint32_t cls, status, spec, mode;
    void (*func)(void);
    uint32_t spare[2];
} Evcb;
#define EV_FREE 0x0000
#define EV_DISABLED 0x1000
#define EV_BUSY 0x2000
#define EV_READY 0x4000
#define EV_CALLBACK 0x1000
#define EV_MARK 0x2000

typedef struct ChainElement {
    struct ChainElement *next;
    void (*handler)(int);
    int (*verifier)(void);
    uint32_t spare;
} ChainElement;

typedef struct { ChainElement *first; uint32_t spare; } Excb;

typedef struct { uint32_t ra, sp, fp, s[8], gp; } JmpBuf;

void kernel_control_init(uint32_t events, uint32_t threads, uint32_t stack_top);
extern uint32_t config_record[3]; /* thread count, event count, stack top */
void GetConf(uint32_t *events, uint32_t *threads, uint32_t *stack_top); /* vectors.s */

/* ---- events ---- */
int OpenEvent(uint32_t cls, uint32_t spec, uint32_t mode, void (*func)(void));
int CloseEvent(uint32_t event);
int EnableEvent(uint32_t event);
void DeliverEvent(uint32_t cls, uint32_t spec);
void UnDeliverEvent(uint32_t cls, uint32_t spec);
void events_install(void);
void threads_install(void);

/* ---- exceptions ---- */
void exceptions_install(void);
void exception_entry(void);
void default_handlers_install(void);
extern uint32_t exception_card_slot[], card_slot_template[2]; /* the handler's card slot, 3 words; what its first two are, naming X */
int SysEnqIntRP(uint32_t priority, ChainElement *element);
uint32_t ChangeClearRCnt(uint32_t counter, uint32_t flag);
ChainElement *SysDeqIntRP(uint32_t priority, ChainElement *element);
void ReturnFromException(void) __attribute__((noreturn));
void SystemErrorUnresolvedException(void) __attribute__((noreturn));
void SystemError(int type, int code) __attribute__((noreturn));
void kernel_halt(void) __attribute__((noreturn));

/* ---- critical sections (syscalls) ---- */
int EnterCriticalSection(void);
void ExitCriticalSection(void);

/* ---- heap and kernel memory ---- */
typedef struct { uint32_t start, end, top; } Heap;
void heap_init(Heap *heap, uint32_t addr, uint32_t size);
void *heap_alloc(Heap *heap, uint32_t size);
void heap_free(void *block);
void SysInitMemory(uint32_t addr, uint32_t size);
void heap_install(void);
void *kmalloc(uint32_t size);

/* ---- the rest of the kernel ---- */
void libc_install(void);
void conv_install(void);
void sort_install(void);
void printf_install(void);
void timers_install(void);
void gpu_install(void);
void misc_install(void);
void FlushCache(void);

void *memcpy(void *dst, const void *src, size_t n);
void *memset(void *dst, int c, size_t n);
int memcmp_exact(const void *a, const void *b, size_t n);
size_t strlen(const char *s);

#endif
