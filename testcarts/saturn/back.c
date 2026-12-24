/* SPDX-License-Identifier: MPL-2.0 */
/* The first-read program of the return disc. It does what a program does when its player holds the soft-reset buttons: it calls the BIOS's
 * own screen (SYS_EXECDMP), from which the player starts the disc again. Three runs, told apart by the power-on clear memory:
 *   1. records the hand-off state, then leaves the machine as busy as it can (second CPU, DMA, sound, 352 dots, its own vector table,
 *      interrupts, work RAM) and calls the screen;
 *   2. records the same state, checks that interrupts, the second CPU and the disc still work, then sets 352 dots, arms DMA and asks for the
 *      reset button's NMI;
 *   3. records the same state and whether any of that DMA still runs.
 * The runner holds the buttons, presses Start and compares the two records (layout.py: BACK, BACK_WORDS, BACK_STATE). After each record it
 * waits, so that the runner can take the picture and the sound of the machine as the BIOS left it. Every wait is bounded. No variable shifts
 * or divisions (SH-2). */
#include "layout.h"

#define OUT(off) R32((BACK | 0x20000000U) + (off))
#define IRQ_COUNT OUT(B_IRQS)
#include "disc_lib.h"

#define PCLR 0x26000210U                /* SYS_PCLRMEM, cache-through */
#define SMPC_IREG0 R8(0x20100001)
#define SMPC_IREG1 R8(0x20100003)
#define SMPC_IREG2 R8(0x20100005)
#define SMPC_OREG(n) R8(0x20100021 + 2 * (n))
#define SMPC_INTBACK 0x10
#define SMPC_RESDISA 0x1A
#define VDP2(off) R16(0x25F80000U + (off))
#define SCU(off) R32(0x25FE0000U + (off))
#define SCSP(off) R16(0x25B00000U + (off))
#define SOUND_RAM 0x25A00000U

#define SLAVE_LOW 0x20280000U           /* the slave counts here and at SLAVE_HIGH for as long as it runs */
#define SLAVE_HIGH 0x260F0000U
#define DMA_TO 0x260C8000U              /* a DMA channel left armed on every V-Blank writes here */
#define DMA_FROM (SOUND_RAM + 0x20000)
#define VECTORS 0x060CA000U             /* the program's own vector table */
#define ENTRY_FRAMES 60

static u32 sum_words(u32 from, u32 to)
{
    u32 a, sum = 0;
    for (a = from | 0x20000000U; a < (to | 0x20000000U); a += 4) {
        if (a == PCLR || a == PCLR + 4)
            continue;
        sum = (sum << 1 | sum >> 31) ^ R32(a);
    }
    return sum;
}

/* The words that are not zero. */
static u32 dirt(u32 from, u32 to)
{
    u32 a, n = 0;
    for (a = from | 0x20000000U; a < (to | 0x20000000U); a += 4)
        if (R32(a))
            n++;
    return n;
}

static u32 read_item(u32 addr, u32 width)
{
    if (width == 1)
        return R8(addr);
    if (width == 2)
        return R16(addr);
    return R32(addr);
}

/* The dot clock in use, from the SMPC's status report (OREG10 bit 6: 0 for 320 dots, 1 for 352). */
static u32 dot_select(void)
{
    u32 i;
    for (i = 0; i < SPINS && (SMPC_SF & 1); i++) {}
    wait_frames(1);
    for (i = 0; i < SPINS && (TVSTAT & 8); i++) {}
    SMPC_IREG0 = 0x01;
    SMPC_IREG1 = 0x00;
    SMPC_IREG2 = 0xF0;
    SMPC_SF = 1;
    SMPC_COMREG = SMPC_INTBACK;
    for (i = 0; i < SPINS && (SMPC_SF & 1); i++) {}
    return (SMPC_OREG(10) >> 6) & 1;
}

/* Everything, read before the program writes anything but this block. */
static void record(void)
{
    u32 i, funcs = 0;
    for (i = 0; i < BACK_STATE_COUNT; i++)
        OUT(BACK_STATE_AT + i * 4) = read_item(back_table[i].addr, back_table[i].width);
    OUT(B_DIRT_LOW) = dirt(0x00200000, 0x00300000);
    /* Above what the disc loaded, less the entry's record, this block and the two CPUs' stacks. */
    OUT(B_DIRT_HIGH) = dirt(0x06024000, RES) + dirt(RES + 0x100, BACK) + dirt(BACK + 0x1000, 0x060FD000) + dirt(0x060FF000, 0x06100000);
    OUT(B_VECTORS) = sum_words(0x06000000, 0x06000200) ^ sum_words(0x06000400, 0x06000800);
    OUT(B_SLOTS) = sum_words(0x06000200, 0x06000400);
    OUT(B_PRIORITY) = sum_words(PRI_TABLE, PRI_TABLE + 0x80);
    OUT(B_SEMAPHORES) = sum_words(0x06000B00, 0x06000C00);
    OUT(B_HEADER) = sum_words(0x06000C00, 0x06000D00);
    for (i = 0x40; i < 0x60; i++)
        funcs = (funcs << 1 | funcs >> 31) ^ ((u32 (*)(u32))R32(SLOT_SCU_IHR_GET))(i);
    OUT(B_SCU_FUNCS) = funcs;
    OUT(B_DOTSEL) = dot_select();
}

static void slave_main(void)
{
    set_sr(0xF0);
    for (;;) {
        R32(SLAVE_LOW)++;
        R32(SLAVE_HIGH)++;
    }
}

static void start_slave(void)
{
    ((void (*)(u32, void (*)(void)))R32(SLOT_CPU_IHR_SET))(0x94, slave_main);
    smpc(SMPC_SSHON);
    wait_frames(5);
}

static void nothing(void)
{
}

/* A square wave looping on sound slot 0 at full volume. */
static void start_sound(void)
{
    u32 i;
    for (i = 0; i < 100; i++)
        R16(SOUND_RAM + 0x10000 + 2 * i) = i < 50 ? 0x4000 : 0xC000;
    for (i = 2; i < 0x18; i += 2)
        SCSP(i) = 0;
    SCSP(0x06) = 100;                   /* loop end */
    SCSP(0x08) = 0x001F;                /* attack at once, no decay */
    SCSP(0x16) = 0xE000;                /* direct send, full */
    SCSP(0x400) = 0x020F;               /* master volume 15 */
    SCSP(0x00) = 0x1821;                /* key on, normal loop, start 0x10000 */
    SCSP(0x418) = 0x0000;
    SCSP(0x42A) = 0x0040;               /* timer A would interrupt the main CPU */
}

/* The program's own video: things the BIOS's screen has no reason to write. */
static void start_video(void)
{
    VDP2(0x00) = 0x8001;                /* the clock change left the display off: on again, 352 dots */
    VDP2(0x0E) = 0x1000;                /* colour RAM mode 1 */
    VDP2(0x22) = 0x0F01;                /* mosaic on NBG0 */
    VDP2(0x9A) = 0x0001;                /* NBG0 vertical cell scroll */
    VDP2(0x9C) = 0x0002;
    VDP2(0xD0) = 0x0003;                /* windows on NBG0 */
    VDP2(0xC0) = 0x0020;
    VDP2(0xC2) = 0x0020;
    VDP2(0xC4) = 0x0100;
    VDP2(0xC6) = 0x0080;
    VDP2(0xE0) = 0x0020;                /* sprites shown */
    VDP2(0xEC) = 0x0001;
    VDP2(0xF0) = 0x0707;
    VDP2(0x110) = 0x0061;               /* colour offset on NBG0 and the back screen */
    VDP2(0x112) = 0x0000;
    VDP2(0x114) = 0x00C0;
    VDP2(0x116) = 0x0180;
    VDP2(0x118) = 0x0060;
    R16(0x25D00006) = 0x801F;           /* VDP1: erase colour, erase area, plot every frame */
    R16(0x25D00008) = 0x0000;
    R16(0x25D0000A) = 0x50DF;
    R16(0x25D00004) = 0x0002;
}

/* A DMA channel of the SCU that fires at every V-Blank-In until someone stops it, and the second CPU's own controller left configured. */
static void start_dma(void)
{
    u32 i;
    for (i = 0; i < 64; i++)
        R32(DMA_FROM + i * 4) = 0x5A5A5A5A;
    SCU(0x10) = 0;
    SCU(0x00) = DMA_FROM & 0x07FFFFFF;
    SCU(0x04) = DMA_TO & 0x07FFFFFF;
    SCU(0x08) = 256;
    SCU(0x0C) = 0x00000102;
    SCU(0x14) = 0x00000000;             /* direct, start factor V-Blank-In */
    SCU(0x10) = 0x00000100;             /* enabled */
    R32(0xFFFFFFB0) = 1;                /* DMAOR: master enable */
    R32(0xFFFFFF8C) = 0x00000004;       /* CHCR0: interrupt enable, channel off */
}

static void start_cpu(void)
{
    u32 i;
    for (i = 0; i < 256; i++)
        R32(VECTORS + i * 4) = (u32)nothing;
    for (i = 0x40; i < 0x60; i++)
        R32(VECTORS + i * 4) = R32(0x06000000 + i * 4);
    /* Vector 11 is left to "nothing" too: a reset button or clock change taken through this table would not end as it should. */
    R16(0xFFFFFE62) = 0x1111;           /* VCRA */
    R16(0xFFFFFEE4) = 0x1213;           /* VCRWDT */
    R16(0xFFFFFEE2) = 0x0F00;           /* IPRA */
    R8(0xFFFFFE16) = 0x02;              /* TCR */
    R16(0xFFFFFE80) = 0xA53D;           /* the watchdog counting as an interval timer, its interrupt at level 0 */
    R8(0xFFFFFE92) = 0x19;              /* cache purged, two-way */
}

#define RESET_DMA 0x260C9000U          /* each SCU level's destination, 0x400 apart */
#define NOT_WRITTEN 0x12345678U

/* The three SCU levels armed on the timer 0 start factor (the timers are off, so nothing starts), the SH-2's DMA allowed, 352 dots. */
static void arm_for_reset(void)
{
    u32 level;
    ((void (*)(u32))R32(SLOT_CLOCK_SET))(1);         /* first: the clock change resets the SCU */
    VDP2(0x00) = 0x8001;                             /* the clock change left the display off: waits for frames need it */
    for (level = 0; level < 3; level++) {
        u32 at = level << 5;
        SCU(at + 0x00) = DMA_FROM & 0x07FFFFFF;
        SCU(at + 0x04) = (RESET_DMA + (level << 10)) & 0x07FFFFFF;
        SCU(at + 0x08) = 256;
        SCU(at + 0x0C) = 0x00000102;
        SCU(at + 0x14) = 0x00000003;                 /* start factor: timer 0 */
        SCU(at + 0x10) = 0x00000100;                 /* enabled */
    }
    R32(0xFFFFFFB0) = 1;
}

/* After the reset button: make the start factor happen, and see whether any level still answers it. */
static void reset_run(void)
{
    u32 level, ran = 0;
    OUT(B_RESET_D0EN) = SCU(0x10) | SCU(0x30) | SCU(0x50);
    for (level = 0; level < 3; level++)
        R32(RESET_DMA + (level << 10)) = NOT_WRITTEN;
    SCU(0x90) = 1;                                   /* T0C: the line timer 0 fires on */
    SCU(0x98) = 1;                                   /* the timers on */
    wait_frames(3);
    SCU(0x98) = 0;
    for (level = 0; level < 3; level++)
        if (R32(RESET_DMA + (level << 10)) != NOT_WRITTEN)
            ran = ran + ran + 1;                     /* no variable shifts */
    OUT(B_RESET_DMA) = ran;
    for (level = 0; level < 3; level++)
        SCU((level << 5) + 0x10) = 0;
    OUT(B_STAGE) = BACK_RESET_DONE;
}

static void first_run(void)
{
    static const u32 junk[32] = { 0x00F0FFFF, 0x00100001, 0x00200002, 0x00300003 };
    u32 i;

    interrupts_on();
    wait_frames(5);
    ((void (*)(u32))R32(SLOT_CLOCK_SET))(1);         /* 352 dots; turns the second CPU off */
    start_video();
    ((void (*)(u32, void (*)(void)))R32(SLOT_SCU_IHR_SET))(0x41, nothing);
    ((void (*)(u32, void (*)(void)))R32(SLOT_CPU_IHR_SET))(0x60, nothing);
    ((void (*)(const u32 *))R32(SLOT_PRI_TABLE_SET))(junk);
    ((u32 (*)(u32))R32(0x06000330))(5);
    ((u32 (*)(u32))R32(0x06000330))(200);
    ((void (*)(u32, u32, void *))R32(0x06000358))(0x060D0000, 0x060D8000, (void *)0x060E0300);
    for (i = 0; i < 0x400; i += 4) {
        R32(0x202C0000U + i) = 0xDEADBEEF;
        R32(0x260E0000U + i) = 0xDEADBEEF;
    }
    start_sound();
    start_dma();
    start_slave();
    cd(0x0200, 0, 0, 0, DRDY, 0);                    /* a transfer of the table of contents, never closed */
    smpc(SMPC_RESDISA);
    wait_frames(5);
    OUT(B_BUSY_DMA) = R32(DMA_TO);
    OUT(B_BUSY_SLAVE) = R32(SLAVE_LOW);
    OUT(B_BUSY_CLOCK) = R32(0x06000324);
    R8(0x2010007D) = 1;                              /* the pad port in direct mode */
    R8(0x20100079) = 0x40;
    set_sr(0xF0);
    start_cpu();
    __asm__ volatile("ldc %0,vbr" : : "r"(VECTORS));
    set_sr(0);

    OUT(B_STAGE) = BACK_CALLING;
    wait_frames(ENTRY_FRAMES);                       /* the runner starts holding the buttons here */
    HIRQ = (u16)~CMOK;                               /* no CD command outstanding, and the flag that says so cleared */
    R16(0x2589000C) = 0xFFFF;
    ((void (*)(void))R32(SLOT_CD_PLAYER))();
    OUT(B_STAGE) = BACK_RETURNED;
}

static void second_run(void)
{
    u32 before;
    interrupts_on();
    before = OUT(B_IRQS);
    wait_frames(30);
    OUT(B_IRQS) = OUT(B_IRQS) - before;              /* the count of those 30 frames */
    set_sr(0xF0);
    start_slave();
    before = R32(SLAVE_LOW);
    wait_frames(2);
    OUT(B_SLAVE_RAN) = R32(SLAVE_LOW) != before;
    cd(0x0401, 0, 0, 0, ESEL, 0);
    cd(0x6000, 0, 0, 0, ESEL, 0);
    OUT(B_DISC_OK) = disc_read(16, 1) && (BUFFER[0] & 0x00FFFFFFU) == 0x00434430U;   /* the volume descriptor: 1, "CD0" */
    OUT(B_STAGE) = BACK_DONE;
    wait_frames(ENTRY_FRAMES);                       /* the runner reads this run's words */
    arm_for_reset();
    OUT(B_RESET_ARMED) = dot_select() == 1 && (R32(0xFFFFFFB0) & 1);
    R32(PCLR + 4) = BACK_RESET_MARK;
    smpc(SMPC_NMIREQ);                               /* the reset button's NMI */
}

void main(void)
{
    u32 i, again = R32(PCLR) == BACK_MARK, reset = again && R32(PCLR + 4) == BACK_RESET_MARK;
    if (!again)
        for (i = 0; i < BACK_STATE_AT + BACK_STATE_COUNT * 4; i += 4)
            OUT(i) = 0;
    record();
    OUT(B_MAGIC) = MAGIC;
    OUT(B_STAGE) = reset ? BACK_RESET : again ? BACK_AGAIN : BACK_RECORDED;
    wait_frames(ENTRY_FRAMES);
    if (reset) {
        reset_run();
    } else if (again) {
        OUT(B_IRQS) = 0;
        second_run();
    } else {
        R32(PCLR) = BACK_MARK;
        R32(PCLR + 4) = 0;
        first_run();
    }
    for (;;) {}
}
