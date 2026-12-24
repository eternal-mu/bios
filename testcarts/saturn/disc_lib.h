/* SPDX-License-Identifier: MPL-2.0 */
/* What the disc programs that call the BIOS while running share: register names, frame waits, the SMPC and CD block commands and a sector
 * read into BUFFER. The program including this defines IRQ_COUNT, the word its V-Blank function counts in. */
typedef unsigned int u32;
typedef unsigned short u16;
typedef unsigned char u8;

#define R8(a) (*(volatile u8 *)(a))
#define R16(a) (*(volatile u16 *)(a))
#define R32(a) (*(volatile u32 *)(a))
#define TVSTAT R16(0x25F80004)
#define SMPC_COMREG R8(0x2010001F)
#define SMPC_SF R8(0x20100063)
#define SMPC_SSHON 0x02
#define SMPC_NMIREQ 0x18

#define HIRQ R16(0x25890008)
#define CR1 R16(0x25890018)
#define CR2 R16(0x2589001C)
#define CR3 R16(0x25890020)
#define CR4 R16(0x25890024)
#define CDDATA R32(0x25818000)
#define CMOK 0x0001
#define DRDY 0x0002
#define DCHG 0x0020
#define ESEL 0x0040
#define EHST 0x0080
#define EFLS 0x0200

#define BUFFER ((volatile u32 *)0x260C0000U)        /* sectors read from the disc */
#define SPINS 0x400000U

static void set_sr(u32 v)
{
    __asm__ volatile("ldc %0,sr" : : "r"(v) : "memory");
}

static void on_vblank(void)
{
    IRQ_COUNT++;
}

static void wait_frames(u32 n)
{
    u32 i;
    while (n--) {
        for (i = 0; i < SPINS && (TVSTAT & 8); i++) {}
        for (i = 0; i < SPINS && !(TVSTAT & 8); i++) {}
    }
}

static void interrupts_on(void)
{
    ((void (*)(u32, void (*)(void)))R32(SLOT_SCU_IHR_SET))(0x40, on_vblank);
    ((void (*)(u32, u32))R32(SLOT_MASK_CHG))(0xFFFFFFFE, 0);      /* let V-Blank-In through */
    set_sr(0);
}

static void smpc(u32 cmd)
{
    u32 i;
    for (i = 0; i < SPINS && (SMPC_SF & 1); i++) {}
    wait_frames(1);
    for (i = 0; i < SPINS && (TVSTAT & 8); i++) {}               /* clear of V-Blank-In */
    SMPC_SF = 1;
    SMPC_COMREG = cmd;
}

static int wait_hirq(u32 bits)
{
    u32 i;
    for (i = 0; i < SPINS; i++)
        if ((HIRQ & bits) == bits)
            return 1;
    return 0;
}

/* One CD block command; returns CR4 of the answer, the status byte in *status. */
static u32 cd(u32 c1, u32 c2, u32 c3, u32 c4, u32 end, u32 *status)
{
    u32 r1, r4;
    wait_hirq(CMOK);
    HIRQ = (u16)~(CMOK | end);
    CR1 = c1;
    CR2 = c2;
    CR3 = c3;
    CR4 = c4;
    wait_hirq(CMOK);
    r1 = CR1;
    (void)CR2;
    (void)CR3;
    r4 = CR4;
    if (status)
        *status = r1 >> 8;
    if (end)
        wait_hirq(end);
    return r4;
}

static __attribute__((unused)) u32 drive_state(void)
{
    u32 s;
    cd(0, 0, 0, 0, 0, &s);
    return s & 0x0F;
}

/* `count` sectors from logical sector `lsn` into BUFFER; 1 when they all arrived. */
static int disc_read(u32 lsn, u32 count)
{
    u32 fad = lsn + 150, i, w, tries;
    volatile u32 *to = BUFFER;
    cd(0x4800, 0, 0, 0, ESEL, 0);                    /* empty the partition */
    cd(0x3000, 0, 0, 0, ESEL, 0);                    /* the drive feeds filter 0 */
    cd(0x1080, fad, 0x0080, count, 0, 0);
    for (tries = 0; tries < 600 && cd(0x5100, 0, 0, 0, 0, 0) < count; tries++)
        wait_frames(1);
    if (tries == 600)
        return 0;
    cd(0x6300, 0, 0, count, DRDY, 0);
    for (i = 0; i < count; i++) {
        for (w = 0; w < 512; w++)
            *to++ = CDDATA;
        __asm__ volatile("" : "+r"(to));             /* or the compiler computes the end as count << 11, which needs shld */
    }
    cd(0x0600, 0, 0, 0, EHST, 0);
    return 1;
}
