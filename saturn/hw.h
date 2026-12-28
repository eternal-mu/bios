/* SPDX-License-Identifier: MPL-2.0 */
/* Hardware registers and the work-RAM map. The SMPC, SCU, VDP1, VDP2 and SCSP registers are from the console maker's public user's
 * manuals, the on-chip ones from the SH7095 hardware manual. */
typedef unsigned int u32;
typedef unsigned short u16;
typedef unsigned char u8;

#define R8(a) (*(volatile u8 *)(a))
#define R16(a) (*(volatile u16 *)(a))
#define R32(a) (*(volatile u32 *)(a))

/* SMPC (byte access) */
#define SMPC_IREG0 R8(0x20100001)
#define SMPC_IREG1 R8(0x20100003)
#define SMPC_IREG2 R8(0x20100005)
#define SMPC_IREG3 R8(0x20100007)
#define SMPC_IREG4 R8(0x20100009)
#define SMPC_IREG5 R8(0x2010000B)
#define SMPC_IREG6 R8(0x2010000D)
#define SMPC_COMREG R8(0x2010001F)
#define SMPC_OREG(n) R8(0x20100021 + 2 * (n))
#define SMPC_SF R8(0x20100063)
#define SMPC_DDR1 R8(0x20100079)
#define SMPC_DDR2 R8(0x2010007B)
#define SMPC_IOSEL R8(0x2010007D)
#define SMPC_EXLE R8(0x2010007F)
#define SMPC_BREAK 0x40                    /* in IREG0 */
#define SMPC_MSHON 0x00
#define SMPC_SSHOFF 0x03
#define SMPC_SNDOFF 0x07
#define SMPC_CKCHG352 0x0E
#define SMPC_CKCHG320 0x0F
#define SMPC_INTBACK 0x10
#define SMPC_SETTIME 0x16
#define SMPC_SETSMEM 0x17
#define SMPC_RESENAB 0x19
#define SMPC_RESDISA 0x1A

/* SCU */
#define SCU_IMS R32(0x25FE00A0)
#define SCU_IST R32(0x25FE00A4)
#define SCU_AIACK R32(0x25FE00A8)
#define SCU_ASR0 R32(0x25FE00B0)
#define SCU_ASR1 R32(0x25FE00B4)
#define SCU_AREF R32(0x25FE00B8)
#define SCU_RSEL R32(0x25FE00C4)
#define SCU_ASR_VALUE 0x1FF01FF0
#define SCU_ALL_MASKED 0xFFFFFFFF

#define SCU_D0EN 0x25FE0010
#define SCU_DMA_STRIDE 0x20                /* from one channel's registers to the next's */
#define SCU_DSTP R32(0x25FE0060)
#define SCU_PPAF R32(0x25FE0080)

/* VDP1, VDP2, SCSP */
#define VDP1_TVMR R16(0x25D00000)
#define VDP1_FBCR R16(0x25D00002)
#define VDP1_PTMR R16(0x25D00004)
#define VDP1_EWDR R16(0x25D00006)
#define VDP1_EWLR R16(0x25D00008)
#define VDP1_EWRR R16(0x25D0000A)
#define VDP2_VRAM 0x25E00000
#define VDP2_CRAM 0x25F00000
#define VDP2(off) R16(0x25F80000 + (off))
#define VDP2_TVSTAT VDP2(0x04)
#define TVSTAT_PAL 0x0001
#define TVSTAT_VBLANK 0x0008
#define SCSP_MVOL R16(0x25B00400)          /* bits 3-0 volume, bit 9 MEM4MB */
#define SCSP_MEM4MB 0x0200                 /* 4 Mbit sound RAM: the manual says always set it here */
#define SCSP_SLOT(n, off) R16(0x25B00000 + (n) * 0x20 + (off))
#define SOUND_RAM 0x25A00000

/* SH7604 on-chip */
#define FRT_TIER R8(0xFFFFFE10)
#define INTC_ICR R16(0xFFFFFEE0)
#define INTC_IPRB R16(0xFFFFFE60)
#define INTC_VCRC R16(0xFFFFFE66)
#define SH_CCR R8(0xFFFFFE92)
#define SH_MCR R32(0xFFFFFFEC)
#define SH_SCR R8(0xFFFFFE02)
#define FRT_FTCSR R8(0xFFFFFE11)
#define FRT_TCR R8(0xFFFFFE16)
#define SH_DRCR0 R8(0xFFFFFE71)
#define SH_DRCR1 R8(0xFFFFFE72)
#define WDT_WTCSR R16(0xFFFFFE80)          /* written as a word, 0xA5 above */
#define SH_SBYCR R8(0xFFFFFE91)
#define SH_DVCR R32(0xFFFFFF08)
#define UBC_BBRA R16(0xFFFFFF48)
#define UBC_BBRB R16(0xFFFFFF68)
#define UBC_BRCR R16(0xFFFFFF78)
#define SH_CHCR0 R32(0xFFFFFF8C)
#define SH_CHCR1 R32(0xFFFFFF9C)
#define SH_DMAOR R32(0xFFFFFFB0)
#define BSC_KEY 0xA55A0000

/* Work RAM: the system's first 8 KiB. Everything the BIOS keeps is below the default stacks. */
#define VEC_MASTER 0x06000000
#define VEC_SLAVE 0x06000400
#define SLAVE_ENTRY_VECTOR 0x94
#define SLOT_CD_PLAYER 0x0600026C
#define SLOT_PRI_SET 0x06000280
#define SLOT_FIRST 0x06000300       /* 0x06000300-0x0600037C: the documented slots, the rest a do-nothing routine */
#define SLOT_LAST 0x0600037C
#define SLOT_SCU_SET 0x06000300
#define SLOT_SCU_GET 0x06000304
#define SLOT_CPU_SET 0x06000310
#define SLOT_CPU_GET 0x06000314
#define SLOT_CLOCK_SET 0x06000320
#define CLOCK_WORD 0x06000324
#define SLOT_SEM_TAKE 0x06000330
#define SLOT_SEM_CLEAR 0x06000334
#define SLOT_MASK_SET 0x06000340
#define SLOT_MASK_CHG 0x06000344
#define MASK_WORD 0x06000348
#define BUP_TABLE_WORD 0x06000354
#define SLOT_BUP_INIT 0x06000358
#define PCLR_MEM 0x06000210        /* 8 bytes, zeroed at power-on only */
#define SCU_FUNCS 0x06000900       /* 32 function pointers, index = vector - 0x40 */
#define SCU_EXTRA 0x06000980       /* mask bits the running SCU handlers add */
#define SLAVE_SP_WORD 0x06000984
#define CLOCK_BUSY 0x06000988      /* non-zero while a clock change waits for its NMI */
#define PRI_TABLE 0x06000A80       /* 32 longwords */
#define SEMAPHORES 0x06000B00      /* 256 bytes */
#define HEADER_COPY 0x06000C00     /* the disc header's first 256 bytes, for the program */
#define ANIM_STATE 0x06000D00      /* the boot animation: frame, word step, running, last V-blank flag */
#define JINGLE_STATE 0x06000D20    /* the boot sound (jingle.h): zero whenever it is not playing */
#define CD_TOC 0x06001000          /* the disc's table of contents, 408 bytes: the player reads it */
#define SYSTEM_END 0x06002000
#define LOW_RAM 0x00200000
#define LOW_END 0x00300000
#define CLEAR_PIECE 0x1000          /* cleared between two polls of the frame */
#define IP_ADDR 0x06002000
#define WORK_END 0x06100000
#define DEFAULT_MASTER_SP 0x06002000
#define DEFAULT_SLAVE_SP 0x06001000
#define UNCACHED 0x20000000

/* Shifts by 6 and 11 written out: gcc's SH-4 code would use shld, which the SH-2 does not have. */
static u32 shl6(u32 v)
{
    __asm__("shll2 %0\n\tshll2 %0\n\tshll2 %0" : "+r"(v) : : "t");
    return v;
}

static u32 shl11(u32 v)
{
    __asm__("shll8 %0\n\tshll2 %0\n\tshll %0" : "+r"(v) : : "t");
    return v;
}

static u32 hi16(u32 v)
{
    __asm__("shlr16 %0" : "+r"(v));
    return v;
}
