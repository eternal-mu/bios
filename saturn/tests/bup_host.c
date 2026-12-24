/* SPDX-License-Identifier: MPL-2.0 */
/* bup.h on the host for test_bup.py: the memory is an array, and writes stop when the budget runs out, as they would with the power. */
#include <stdint.h>
#include <string.h>

typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;

u8 mem[0x8000];
long budget = -1, writes;

static void host_set(u32 i, u8 v)
{
    writes++;
    if (budget) {
        mem[i] = v;
        if (budget > 0)
            budget--;
    }
}

#define BUP_BYTE(i) (mem[i])
#define BUP_SET(i, v) host_set((i), (v))
static u32 unused;
#define R16(a) (*(u16 *)&unused)        /* only BUP_Init, which is not called here */
#define R32(a) (unused)
#define BUP_TABLE_WORD 0
static u32 shl6(u32 v) { return v << 6; }
#include "bup.h"

int host_format(u32 device) { return bup_format(device); }
int host_delete(const char *name) { u8 n[12] = { 0 }; strncpy((char *)n, name, 11); return bup_delete(0, n); }

int host_write(const char *name, const u8 *data, u32 size)
{
    struct bup_dir e;
    memset(&e, 0, sizeof e);
    strncpy((char *)e.name, name, 11);
    e.size = size;
    return bup_write(0, &e, data, 0);
}

int host_read(const char *name, u8 *out, u32 *size)
{
    u8 n[12] = { 0 };
    u32 first;
    strncpy((char *)n, name, 11);
    first = bup_find(n);
    *size = first ? bup_get(shl6(first) + 30, 4) : 0;
    return *size > sizeof mem ? BUP_BROKEN : bup_read(0, n, out);
}

/* The listed names, 12 bytes each; -1 for a memory that is not formatted. */
int host_names(char *names, u32 room)
{
    static struct bup_dir list[32];
    static const u8 every[12];
    int i, n;
    if (!bup_formatted())
        return -1;
    n = bup_directory(0, every, room < 32 ? room : 32, list);
    n = n < 0 ? (int)room : n;
    for (i = 0; i < n; i++)
        memcpy(names + 12 * i, list[i].name, 12);
    return n;
}
