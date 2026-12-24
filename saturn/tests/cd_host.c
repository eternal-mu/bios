/* SPDX-License-Identifier: MPL-2.0 */
/* cd.h on the host for test_cd.py, over a stand-in CD block: it answers the commands a sector read sends, and the test says after how many
 * frames the sectors have arrived and whether the play-end flag is ever raised. */
#include <stdint.h>
#include <string.h>

typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;

#define RAM 0x06000000u
static u8 regs[0x40], ram[0x10000];
static u32 fifo = 0x5A5A5A5Au;

static void *at(u32 a)
{
    if ((a & ~0xFFFFu) == 0x25810000u || a == 0x25898000u)
        return &fifo;
    if ((a & ~0x3Fu) == 0x25890000u)
        return regs + (a & 0x3F);
    return ram + (a - RAM) % sizeof ram;
}

#define R8(a) (*(volatile u8 *)at(a))
#define R16(a) (*(volatile u16 *)at(a))
#define R32(a) (*(volatile u32 *)at(a))
#define CD_TOC RAM
static u32 hi16(u32 v) { return v >> 16; }
static u32 shl11(u32 v) { return v << 11; }
#include "cd.h"

static u32 flags, frame, asked, arrived, played_at, arrive_after, raise_end, will_arrive;
static int fetched_at;

/* A command is waiting when CMOK has been cleared; the other flags keep only what the write left set. Otherwise a frame goes by. */
static int poll_frame(void)
{
    if (!(CD_HIRQ & HIRQ_CMOK)) {
        u32 op = CD_CR1 >> 8, count = CD_CR4;
        flags &= CD_HIRQ;
        CD_CR1 = CD_CR2 = CD_CR3 = CD_CR4 = 0;
        if (op == 0x48) {
            arrived = 0;
            flags |= HIRQ_ESEL;
        } else if (op == 0x10) {
            asked = count;
            played_at = frame;
        } else if (op == 0x51) {
            CD_CR4 = arrived;
        } else if (op == 0x63) {
            fetched_at = (int)(frame - played_at);
            flags |= HIRQ_DRDY;
        } else if (op == 0x06) {
            flags |= HIRQ_EHST;
        }
        flags |= HIRQ_CMOK;
        CD_HIRQ = flags;
        return 0;
    }
    frame++;
    if (asked && frame - played_at >= arrive_after) {
        arrived = will_arrive ? asked : 0;
        if (raise_end)
            flags |= HIRQ_PEND;
        CD_HIRQ = flags;
    }
    return 1;
}

/* Returns cd_read's result; *frames is how long after the play command it took the sectors, or gave up. */
int host_read(u32 count, u32 after, int arrive, int end_flag, u32 *frames, u8 *out)
{
    int ok;
    flags = HIRQ_CMOK;
    CD_HIRQ = flags;
    frame = asked = arrived = 0;
    arrive_after = after;
    will_arrive = arrive;
    raise_end = end_flag;
    fetched_at = -1;
    memset(ram, 0, sizeof ram);
    ok = cd_read(0, count, RAM);
    *frames = ok ? (u32)fetched_at : frame - played_at;
    memcpy(out, ram, shl11(count));
    return ok;
}
