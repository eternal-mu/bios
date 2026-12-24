/* SPDX-License-Identifier: MPL-2.0 */
/* A first-read program for test_boot.py: the backup library, the semaphores, the clock change and the mask calls, as a game would call them.
 * Results are words at 0x060A0000, read by the host; the last one is written when everything has returned. */
typedef unsigned int u32;
typedef unsigned short u16;
typedef unsigned char u8;

#define OUT ((volatile u32 *)0x260A0000)
#define SLOT(a) (*(u32 *)(a))
#define MEM(i) (*(volatile u8 *)(0x20180001 + 2 * (i)))

struct dir {
    u8 name[12], comment[11], language;
    u32 date, size;
    u16 blocks, pad;
};

typedef int (*f1)(u32);
typedef int (*f2)(u32, const void *);
typedef int (*f3)(u32, const void *, void *);
typedef int (*f4)(u32, const void *, const void *, u32);

static u8 area[0x100], work[0x100], data[200], back[200];
static struct dir entries[4];

void probe_main(void)
{
    u16 hirq = *(volatile u16 *)0x25890008;          /* as the program finds it */
    u16 devices[6];
    u32 n = 0, i, table, stat[6];
    struct dir e;
    u8 date[6];

    ((void (*)(void *, void *, void *))SLOT(0x06000358))(area, work, devices);
    table = SLOT(0x06000354);
#define FN(off) (*(u32 *)(table + (off)))
    OUT[n++] = (u32)devices[0] << 16 | devices[1];              /* 0: (1, 1) */
    OUT[n++] = (u32)devices[2] << 16 | devices[3];              /* 1: (0, 0) */
    OUT[n++] = ((f2)FN(4))(0, 0);                               /* 2: select */
    OUT[n++] = ((f1)FN(8))(1);                                  /* 3: format of an absent device */
    OUT[n++] = ((f1)FN(8))(0);                                  /* 4: format */
    OUT[n++] = ((f3)FN(12))(0, (void *)200, stat);              /* 5: stat */
    for (i = 0; i < 6; i++)
        OUT[n++] = stat[i];                                     /* 6-11 */
    for (i = 0; i < sizeof e; i++)
        ((u8 *)&e)[i] = 0;
    for (i = 0; i < 6; i++)
        e.name[i] = "SAVE_1"[i];
    e.comment[0] = 'c';
    e.language = 1;
    e.date = 12345678;
    e.size = sizeof data;
    for (i = 0; i < sizeof data; i++)
        data[i] = i * 7 + 3;
    OUT[n++] = ((f4)FN(16))(0, &e, data, 0);                    /* 12: write */
    OUT[n++] = ((f4)FN(16))(0, &e, data, 1);                    /* 13: exists */
    OUT[n++] = ((f4)FN(16))(0, &e, data, 0);                    /* 14: replace */
    OUT[n++] = ((f3)FN(20))(0, e.name, back);                   /* 15: read */
    for (i = 0; i < sizeof data && back[i] == data[i]; i++) {}
    OUT[n++] = i;                                               /* 16: 200 */
    back[0] ^= 1;
    OUT[n++] = ((f3)FN(32))(0, e.name, back);                   /* 17: one byte off */
    OUT[n++] = ((f3)FN(32))(0, e.name, data);                   /* 18: same */
    OUT[n++] = ((f4)FN(28))(0, "SAVE", (void *)4, (u32)entries);  /* 19: one match */
    OUT[n++] = entries[0].size << 16 | entries[0].blocks;       /* 20 */
    OUT[n++] = entries[0].date;                                 /* 21 */
    for (i = 0; i < 16 && MEM(i) == (u8)"BackUpRam Format"[i]; i++) {}
    OUT[n++] = i;                                               /* 22: 16 */
    OUT[n++] = (u32)MEM(128) << 24 | (u32)MEM(132) << 16 | (u32)MEM(133) << 8 | MEM(143);      /* 23: tag, "SA", language */
    ((void (*)(u32, void *))FN(36))(12345678, date);
    OUT[n++] = ((f1)FN(40))((u32)date);                         /* 24: the date back */
    OUT[n++] = (u32)date[0] << 24 | (u32)date[1] << 16 | (u32)date[2] << 8 | date[5];           /* 25 */
    e.size = 40000;
    e.name[5] = '2';
    OUT[n++] = ((f4)FN(16))(0, &e, data, 0);                    /* 26: no room */
    OUT[n++] = ((f2)FN(24))(0, "SAVE_1");                       /* 27: delete */
    OUT[n++] = ((f3)FN(20))(0, "SAVE_1", back);                 /* 28: not found */

    /* semaphores */
    OUT[n++] = ((f1)SLOT(0x06000330))(5);                       /* 29: taken */
    OUT[n++] = ((f1)SLOT(0x06000330))(5);                       /* 30: held */
    ((void (*)(u32))SLOT(0x06000334))(5);
    OUT[n++] = ((f1)SLOT(0x06000330))(5);                       /* 31: taken again */

    /* masks: set, change, the stored word */
    ((void (*)(u32))SLOT(0x06000340))(0xFFFF7FFE);
    OUT[n++] = SLOT(0x06000348);                                /* 32 */
    ((void (*)(u32, u32))SLOT(0x06000344))(0xFFFFFFFF, 0x8001);
    OUT[n++] = SLOT(0x06000348);                                /* 33 */

    /* the clock change there and back */
    ((void (*)(u32))SLOT(0x06000320))(1);
    OUT[n++] = SLOT(0x06000324);                                /* 34: 1 */
    ((void (*)(u32))SLOT(0x06000320))(0);
    OUT[n++] = SLOT(0x06000324);                                /* 35: 0 */
    OUT[n++] = SLOT(0x06000348);                                /* 36: the mask kept */
    OUT[n++] = hirq;                                            /* 37 */
    OUT[63] = 0x600D;
}
