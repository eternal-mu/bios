/* SPDX-License-Identifier: MPL-2.0 */
/* The first-read program of the play disc: it does what a running program does and leaves what happened in the play block, which the runner
 * reads (layout.py: PLAY, PLAY_WORDS). Three runs, told apart by the power-on clear memory, which a soft reset keeps:
 *   1. interrupts on, disc reads under them, a saved file, the slave, then a soft reset (the SMPC's NMI request);
 *   2. the same disc again: what the reset left, then two disc changes (the runner puts in the wrong disc first, then the second of the set);
 *   3. after another reset, the second disc's own run.
 * Every wait is bounded, so a fault ends in a missing result, not a hang. No variable shifts or divisions (SH-2). */
#include "layout.h"

#define OUT(off) R32((PLAY | 0x20000000U) + (off))
#define IRQ_COUNT OUT(P_IRQ_COUNT)
#include "disc_lib.h"

#define PCLR 0x26000210U                /* SYS_PCLRMEM, cache-through */
#define RESET_ONCE 0x52535431U
#define RESET_TWICE 0x52535432U

#define BUP_AREA 0x060D0000U
#define BUP_WORK 0x060D8000U
#define FILE_BYTES 200
#define WANT ((u8 *)0x060E0000)              /* no .bss: the file's buffers sit at fixed addresses */
#define GOT ((u8 *)0x060E0100)
#define ENTRY ((u8 *)0x060E0200)
#define DEVICES ((u8 *)0x060E0300)

/* The disc's data file holds its disc number and each word's index. */
static int data_is_disc(u32 disc)
{
    u32 i, tag = disc == 2 ? 0x02000000U : 0x01000000U;
    for (i = 0; i < DATA_SECTORS * 512; i++)
        if (BUFFER[i] != (tag | i))
            return 0;
    return 1;
}

/* ---- the saved file -------------------------------------------------------------------------------------------------------------------- */
typedef int (*f1)(u32);
typedef int (*f3)(u32, const void *, void *);
typedef int (*f4)(u32, const void *, const void *, u32);
#define FN(off) R32(R32(0x06000354) + (off))

static void file_name(u8 *entry)
{
    static const char name[] = "PLAYTEST";
    u32 i;
    for (i = 0; i < 36; i++)
        entry[i] = 0;
    for (i = 0; i < sizeof name - 1; i++)
        entry[i] = name[i];
    entry[31] = FILE_BYTES;                          /* the size, at +28 */
}

static void backup_start(void)
{
    u32 stat[6];
    ((void (*)(u32, u32, void *))R32(0x06000358))(BUP_AREA, BUP_WORK, DEVICES);
    if (((f3)FN(12))(0, (void *)FILE_BYTES, stat) == 2)          /* unformatted */
        ((f1)FN(8))(0);
}

static void fill(u8 *data)
{
    u32 i, v = 3;
    for (i = 0; i < FILE_BYTES; i++, v += 7)
        data[i] = v;
}

static int file_reads_back(void)
{
    u32 i;
    file_name(ENTRY);
    fill(WANT);
    for (i = 0; i < FILE_BYTES; i++)
        GOT[i] = 0;
    if (((f3)FN(20))(0, ENTRY, GOT) != 0)
        return 0;
    for (i = 0; i < FILE_BYTES; i++)
        if (GOT[i] != WANT[i])
            return 0;
    return 1;
}

/* ---- the slave ------------------------------------------------------------------------------------------------------------------------- */
/* The stored mask as it is in RAM, whichever CPU wrote it last. */
#define STORED_MASK R32(BIOS_MASK_WORD | 0x20000000U)
#define OPEN_MASK 0xFFFFFFFEU            /* what interrupts_on leaves: only V-Blank-In let through */

static void slave_main(void)
{
    set_sr(0xF0);
    ((void (*)(u32))R32(SLOT_MASK_SET))(0x0000000F);             /* as a program's second CPU does while it sets itself up */
    OUT(P_SLAVE_SET) = STORED_MASK == OPEN_MASK;
    ((void (*)(u32, u32))R32(SLOT_MASK_CHG))(0x0000000F, 0);
    OUT(P_SLAVE_CHG) = STORED_MASK == OPEN_MASK;
    OUT(P_SLAVE_DONE) = 1;
    for (;;)
        OUT(P_SLAVE_COUNT)++;
}

/* ---- the master's mask after the slave's calls ----------------------------------------------------------------------------------------- */
/* Its next change must build on its own value, and V-Blank-In must still arrive. The mask is put right afterwards, so only this check fails. */
static void mask_after_slave(void)
{
    u32 i, before, kept;
    for (i = 0; i < 60 && !OUT(P_SLAVE_DONE); i++)
        wait_frames(1);
    R32(BIOS_MASK_WORD | 0x40000000U) = 0;           /* purge the master's cached copy, as a program's own traffic would in time */
    ((void (*)(u32, u32))R32(SLOT_MASK_CHG))(0xFFFFFFFF, 0);
    kept = STORED_MASK == OPEN_MASK;
    before = OUT(P_IRQ_COUNT);
    wait_frames(10);
    OUT(P_MASK_AFTER) = kept && OUT(P_IRQ_COUNT) - before >= 8;
    ((void (*)(u32))R32(SLOT_MASK_SET))(OPEN_MASK);
}

/* ---- the routines at fixed ROM addresses ----------------------------------------------------------------------------------------------- */
/* rom_call(routine, a, b): the routine is called with a mark in each of r8-r14 and one on the stack; 1 when it came back to the caller with
 * those, r15 and PR as they were. r15 is kept at a fixed address, so a routine that moved it still returns here. */
int rom_call(u32 routine, u32 a, u32 b);
__asm__(
    "    .text\n"
    "    .align 2\n"
    "rom_call:\n"
    "    mov.l r8,@-r15\n    mov.l r9,@-r15\n    mov.l r10,@-r15\n    mov.l r11,@-r15\n"
    "    mov.l r12,@-r15\n    mov.l r13,@-r15\n    mov.l r14,@-r15\n    sts.l pr,@-r15\n"
    "    mov #0x5A,r0\n    mov.l r0,@-r15\n"
    "    mov.l 4f,r1\n    mov.l r15,@r1\n"
    "    mov r4,r1\n    mov r5,r4\n    mov r6,r5\n"
    "    mov #8,r8\n    mov #9,r9\n    mov #10,r10\n    mov #11,r11\n    mov #12,r12\n    mov #13,r13\n    mov #14,r14\n"
    "    jsr @r1\n    nop\n"
    "1:  sts pr,r0\n    mov.l 5f,r1\n    cmp/eq r1,r0\n    bf 2f\n"
    "    mov.l 4f,r1\n    mov.l @r1,r0\n    cmp/eq r0,r15\n    bf 2f\n"
    "    mov.l @r15,r0\n    cmp/eq #0x5A,r0\n    bf 2f\n"
    "    mov r8,r0\n    cmp/eq #8,r0\n    bf 2f\n    mov r9,r0\n    cmp/eq #9,r0\n    bf 2f\n"
    "    mov r10,r0\n    cmp/eq #10,r0\n    bf 2f\n    mov r11,r0\n    cmp/eq #11,r0\n    bf 2f\n"
    "    mov r12,r0\n    cmp/eq #12,r0\n    bf 2f\n    mov r13,r0\n    cmp/eq #13,r0\n    bf 2f\n"
    "    mov r14,r0\n    cmp/eq #14,r0\n    bf 2f\n"
    "    bra 3f\n    mov #1,r0\n"
    "2:  mov #0,r0\n"
    "3:  mov.l 4f,r1\n    mov.l @r1,r15\n    add #4,r15\n"
    "    lds.l @r15+,pr\n    mov.l @r15+,r14\n    mov.l @r15+,r13\n    mov.l @r15+,r12\n"
    "    mov.l @r15+,r11\n    mov.l @r15+,r10\n    mov.l @r15+,r9\n    rts\n    mov.l @r15+,r8\n"
    "    .align 2\n"
    "4:  .long 0x060E0400\n"
    "5:  .long 1b\n"
);

/* One bit per fixed longword whose routine came back intact. A longword that is no address in the ROM is not called: the run goes on. */
static void rom_routines(void)
{
    static const u32 at[3] = { ROM_CALL_0, ROM_CALL_1, ROM_CALL_2 };
    u32 i, f, bit = 1, ok = 0;
    for (i = 0; i < 3; i++, bit += bit) {
        f = R32(at[i]);
        if (!(f & 1) && (f & 0xDFFFFFFFU) >= 0x400 && (f & 0xDFFFFFFFU) < 0x80000 && rom_call(f, (u32)WANT, (u32)GOT))
            ok |= bit;
    }
    OUT(P_ROM_CALLS) = ok;
}

/* ---- the three runs -------------------------------------------------------------------------------------------------------------------- */
static void first_run(void)
{
    u32 i, before, reads = 0;

    if (OUT(P_MAGIC) == MAGIC)                       /* reset once already, yet the clear memory is empty: the BIOS lost it */
        return;
    for (i = 0; i < PLAY_COUNT; i++)
        OUT(i * 4) = 0;
    OUT(P_MAGIC) = MAGIC;
    OUT(P_STAGE) = 1;

    interrupts_on();
    before = OUT(P_IRQ_COUNT);
    wait_frames(60);
    OUT(P_IRQS_IN_60) = OUT(P_IRQ_COUNT) - before;

    before = OUT(P_IRQ_COUNT);
    for (i = 0; i < 4; i++)
        if (disc_read(DATA_LSN, DATA_SECTORS) && data_is_disc(1))
            reads++;
    OUT(P_CD_READS) = reads;
    OUT(P_CD_IRQS) = OUT(P_IRQ_COUNT) - before;

    backup_start();
    file_name(ENTRY);
    fill(WANT);
    ((f4)FN(16))(0, ENTRY, WANT, 0);
    OUT(P_SAVED) = file_reads_back();

    ((void (*)(u32, void (*)(void)))R32(SLOT_CPU_IHR_SET))(0x94, slave_main);
    smpc(SMPC_SSHON);
    wait_frames(5);
    before = OUT(P_SLAVE_COUNT);
    OUT(P_SLAVE_READ) = disc_read(DATA_LSN, DATA_SECTORS) && data_is_disc(1);
    OUT(P_SLAVE_RAN) = OUT(P_SLAVE_COUNT) != before;
    mask_after_slave();
    rom_routines();

    R32(PCLR) = RESET_ONCE;
    OUT(P_STAGE) = 2;
    smpc(SMPC_NMIREQ);                               /* interrupts on, the slave running */
    wait_frames(120);
    OUT(P_STAGE) = 0xDEAD;                           /* no reset came */
}

/* Asks the runner for a disc change and waits for the lid to have moved and the drive to be ready; 1 with the new disc's header read. */
static int next_disc(void)
{
    u32 i;
    HIRQ = (u16)~DCHG;
    OUT(P_WANT)++;
    for (i = 0; i < 600; i++) {
        if ((HIRQ & DCHG) && drive_state() > 0 && drive_state() < 6)
            break;
        wait_frames(1);
    }
    if (i == 600)
        return 0;
    wait_frames(30);
    cd(0x0401, 0, 0, 0, ESEL, 0);                    /* the block's software reset */
    cd(0xE000, 0, 0, 0, EFLS, 0);                    /* the new disc is authenticated, as a game's disc library does */
    for (i = 0; i < 600 && drive_state() == 0; i++)
        wait_frames(1);
    cd(0x4800, 0, 0, 0, ESEL, 0);
    cd(0x6000, 0, 0, 0, ESEL, 0);                    /* 2048-byte sectors */
    return disc_read(0, 1);
}

/* The header's device field, "CD-n/m" at 0x38, in the sector last read. */
static u32 disc_number(void)
{
    volatile u8 *h = (volatile u8 *)BUFFER;
    return h[0x38] == 'C' && h[0x39] == 'D' && h[0x3B] >= '1' && h[0x3B] <= '9' ? h[0x3B] - '0' : 0;
}

static void second_run(void)
{
    u32 before, i;
    OUT(P_STAGE) = 3;
    OUT(P_RESET_SEEN) = 1;
    before = OUT(P_SLAVE_COUNT);
    wait_frames(10);
    OUT(P_CLEAN) = OUT(P_SLAVE_COUNT) == before && R32(BIOS_MASK_WORD) == 0xFFFFFFFFU;

    interrupts_on();
    before = OUT(P_IRQ_COUNT);
    wait_frames(30);
    OUT(P_IRQS_AGAIN) = OUT(P_IRQ_COUNT) - before;

    backup_start();
    OUT(P_KEPT) = file_reads_back();

    for (i = 1; i <= 2; i++) {                       /* "Insert disc 2": the wrong one is refused, the right one read */
        if (!next_disc())
            return;
        OUT(P_CHANGES) = i;
        if (disc_number() != 2) {
            OUT(P_REFUSED) = disc_number();
            continue;
        }
        OUT(P_DISC2_DATA) = disc_read(DATA_LSN, DATA_SECTORS) && data_is_disc(2);
        break;
    }
    R32(PCLR) = RESET_TWICE;
    OUT(P_STAGE) = 4;
    smpc(SMPC_NMIREQ);
}

void main(void)
{
    u32 run = R32(PCLR);
    if (run == 0) {
        first_run();
    } else if (run == RESET_ONCE) {
        second_run();
    } else if (run == RESET_TWICE) {
        const volatile u8 *h = (const volatile u8 *)0x06000C00;     /* the BIOS's copy of this disc's header */
        OUT(P_BOOTED_DISC) = h[0x3B] - '0';
        OUT(P_STAGE) = 5;
    }
    for (;;) {}
}
