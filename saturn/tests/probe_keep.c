/* SPDX-License-Identifier: MPL-2.0 */
/* A first-read program for test_screen.py: looks for the file a previous boot wrote to the internal backup memory, then writes it. Leaves at
 * 0x060A0000: done, the read's result code, the first four bytes read (0 when there was nothing to read). */

typedef unsigned char u8;
typedef unsigned int u32;

struct dir {
    u8 name[12];
    u8 comment[11];
    u8 language;
    u32 date;
    u32 size;
    u32 blocks;
};

#define R32(a) (*(volatile u32 *)(a))
#define RESULT ((volatile u32 *)0x260A0000)

static u8 area[0x100], work[0x100], data[4] = "Keep", back[4];
static const struct dir entry = { "KEEP", "kept", 1, 0, 4, 0 };

void probe_main(void);
void probe_main(void)
{
    unsigned short devices[6];
    const u32 *table;
    int code;
    ((void (*)(void *, void *, void *))R32(0x06000358))(area, work, devices);
    table = (const u32 *)R32(0x06000354);
    if (((int (*)(u32, u32, void *, u32))table[3])(0, 4, back, 0) == 2)        /* stat says unformatted */
        ((int (*)(u32))table[2])(0);
    code = ((int (*)(u32, const u8 *, u8 *))table[5])(0, entry.name, back);
    RESULT[1] = code;
    RESULT[2] = code ? 0 : *(const u32 *)back;
    ((int (*)(u32, const struct dir *, const u8 *, u32))table[4])(0, &entry, data, 0);
    RESULT[0] = 0x600D;
}
