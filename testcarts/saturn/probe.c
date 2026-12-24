/* SPDX-License-Identifier: MPL-2.0 */
/* The Saturn test disc's first-read program. It records what the BIOS left in place (register snapshot, vector table) in the result block,
 * then serves the runner: the runner writes call entries into the queue, this loop performs each through the BIOS function slots and writes
 * the results back. No variable shifts, divisions or libc (the SH-2 has no shad/shld; the build assembles for SH-2 and refuses anything else). */
#include "layout.h"

/* The runner writes the queue behind the CPU's back, so the disc reads and writes the result block through the cache-through mirror. */
#define RESU (RES | 0x20000000U)

typedef unsigned int u32;
typedef unsigned short u16;
typedef unsigned char u8;

#define W32(a) (*(volatile u32 *)(a))
#define SLOT(a) (W32(a))

extern u32 __fr_start[], __fr_end[];

static int valid_fn(u32 p)
{
    if (p & 1)
        return 0;
    return (p >= 0x100 && p < 0x00100000) || (p >= 0x06000000 && p < 0x06100000);
}

static u32 rd(u32 addr, u32 width)
{
    if (width == 1)
        return *(volatile u8 *)addr;
    if (width == 2)
        return *(volatile u16 *)addr;
    return *(volatile u32 *)addr;
}

static void checksum(void)
{
    u32 *p = __fr_start, sum = 0;
    u32 *end = __fr_end;
    u32 *field = &__fr_start[2];
    while (p < end) {
        if (p != field)
            sum += *p;
        p++;
    }
    W32(RESU + O_SUM_SEEN) = sum;
    W32(RESU + O_SUM_OK) = (sum == *field && __fr_start[1] == (u32)((u8 *)end - (u8 *)__fr_start)) ? 1 : 0;
}

static void snapshot(void)
{
    u32 vbr, i;
    __asm__ volatile("stc vbr,%0" : "=r"(vbr));
    for (i = 0; i < VEC_WORDS; i++)
        W32(RESU + O_VEC + i * 4) = W32(vbr + i * 4);
    for (i = 0; i < SNAP_COUNT; i++)
        W32(RESU + O_SNAP + i * 4) = rd(snap_table[i].addr, snap_table[i].width);
}

typedef void (*call2)(u32, u32);
typedef void (*call1)(u32);
typedef u32 (*get1)(u32);

static void perform(volatile u32 *e)
{
    u32 fn = e[0], a0 = e[1], a1 = e[2];
    u32 ret = 0, x0 = 0, x1 = 0, x2 = 0, f = 0;
    switch (fn) {
    case FN_SCU_IHR_SET:
        f = SLOT(SLOT_SCU_IHR_SET);
        if (valid_fn(f) && valid_fn(SLOT(SLOT_SCU_IHR_GET))) {
            ((call2)f)(a0, a1);
            x0 = ((get1)SLOT(SLOT_SCU_IHR_GET))(a0);
        } else
            ret = 0xBAD50001;
        break;
    case FN_SCU_IHR_GET:
        f = SLOT(SLOT_SCU_IHR_GET);
        if (valid_fn(f))
            ret = ((get1)f)(a0);
        else
            ret = 0xBAD50001;
        break;
    case FN_CPU_IHR_SET: {
        u32 vbr;
        __asm__ volatile("stc vbr,%0" : "=r"(vbr));
        f = SLOT(SLOT_CPU_IHR_SET);
        if (valid_fn(f) && valid_fn(SLOT(SLOT_CPU_IHR_GET))) {
            ((call2)f)(a0, a1);
            x0 = ((get1)SLOT(SLOT_CPU_IHR_GET))(a0);
            x1 = W32(vbr + a0 * 4);
        } else
            ret = 0xBAD50001;
        break;
    }
    case FN_CPU_IHR_GET:
        f = SLOT(SLOT_CPU_IHR_GET);
        if (valid_fn(f))
            ret = ((get1)f)(a0);
        else
            ret = 0xBAD50001;
        break;
    case FN_MASK_SET:
        f = SLOT(SLOT_MASK_SET);
        if (valid_fn(f)) {
            ((call1)f)(a0);
            x0 = W32(BIOS_MASK_WORD);
        } else
            ret = 0xBAD50001;
        break;
    case FN_MASK_CHG:
        f = SLOT(SLOT_MASK_CHG);
        if (valid_fn(f)) {
            x2 = W32(BIOS_MASK_WORD);
            ((call2)f)(a0, a1);
            x0 = W32(BIOS_MASK_WORD);
        } else
            ret = 0xBAD50001;
        break;
    case FN_PRI_TABLE_SET:
        f = SLOT(SLOT_PRI_TABLE_SET);
        if (valid_fn(f)) {
            ((call1)f)(a0);
            x0 = W32(PRI_TABLE);
            x1 = W32(PRI_TABLE + 4);
            x2 = W32(PRI_TABLE + 8);
        } else
            ret = 0xBAD50001;
        break;
    case FN_CLOCK_SET:
        f = SLOT(SLOT_CLOCK_SET);
        if (valid_fn(f)) {
            ((call1)f)(a0);
            x0 = rd(0x06000324, 4);
        } else
            ret = 0xBAD50001;
        break;
    default:
        ret = 0xBAD50002;
        break;
    }
    e[4] = ret;
    e[5] = x0;
    e[6] = x1;
    e[7] = x2;
}

void main(void)
{
    volatile u32 *q = (volatile u32 *)(RESU + O_Q);
    W32(RESU + O_STAGE) = STAGE_FIRST_READ;
    checksum();
    snapshot();
    W32(RESU + O_STAGE) = STAGE_SNAPSHOT;
    q[0] = 0;
    q[1] = 0;
    q[2] = 0;
    q[3] = 0;
    W32(RESU) = MAGIC;
    W32(RESU + O_STAGE) = STAGE_READY;
    for (;;) {
        if (q[0] != q[1]) {
            u32 n = q[2], i;
            volatile u32 *e = (volatile u32 *)(RESU + O_ENT);
            if (n > Q_MAX)
                n = Q_MAX;
            for (i = 0; i < n; i++) {
                q[3] = i + 1;
                perform(e);
                e += ENT_SIZE / 4;
                __asm__ volatile("" : "+r"(e));   /* keep the pointer: the compiler would rebuild it as i<<5, which needs shld */
            }
            q[3] = 0;
            q[1] = q[0];
        }
    }
}
