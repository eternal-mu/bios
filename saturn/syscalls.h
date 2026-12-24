/* SPDX-License-Identifier: MPL-2.0 */
/* The system calls behind the work-RAM slots. */

extern void scu_stubs(void);        /* 32 stubs of STUB_SIZE bytes, one per SCU vector (bios.S) */
extern void do_nothing(void);
extern void return_only(void);
extern void loop_forever(void);
extern void nmi_entry(void);
#define STUB_SIZE 8

static int is_scu_vector(u32 v)
{
    return (v >= 0x40 && v <= 0x4D) || (v >= 0x50 && v <= 0x5F);
}

static u32 default_vector(u32 v)
{
    v &= 0xFF;
    return is_scu_vector(v) ? (u32)scu_stubs + (v - 0x40) * STUB_SIZE : (u32)do_nothing;
}

static void sys_scu_set(u32 vector, u32 fn)
{
    if (is_scu_vector(vector))
        R32(SCU_FUNCS + (vector - 0x40) * 4) = fn ? fn : (u32)return_only;
}

static u32 sys_scu_get(u32 vector)
{
    return is_scu_vector(vector) ? R32(SCU_FUNCS + (vector - 0x40) * 4) : 0;
}

/* The manual does not check the range, so neither do these: vector + 0x100 reaches the slave's table from the master. */
static void sys_cpu_set(u32 vector, u32 handler)
{
    R32(get_vbr() + vector * 4) = handler ? handler : default_vector(vector);
}

static u32 sys_cpu_get(u32 vector)
{
    return R32(get_vbr() + vector * 4);
}

/*: `n` is the value the call was given; bit 15 set means the A-Bus interrupt stays masked. */
static void apply_mask(u32 mask, u32 n)
{
    R32(MASK_WORD) = mask;
    SCU_IMS = mask | R32(SCU_EXTRA);
    SCU_IST = (n & 0xFFFF) | (n & 0x8000 ? 0xFFFF0000 : 0);
    if (!(n & 0x8000))
        SCU_AIACK = 1;
}

/* BCR1 bit 15 tells the two SH-2s apart, as at reset. The mask calls do nothing on the second one: the stored mask is the
 * master's, and its next change builds on it. */
static int on_second_cpu(void)
{
    return (R32(0xFFFFFFE0) & 0x8000) != 0;
}

static void sys_mask_set(u32 mask)
{
    u32 sr;
    if (on_second_cpu())
        return;
    sr = irq_off();
    apply_mask(mask, mask);
    set_sr(sr);
}

static void sys_mask_chg(u32 and_bits, u32 or_bits)
{
    u32 sr;
    if (on_second_cpu())
        return;
    sr = irq_off();
    apply_mask((R32(MASK_WORD) & and_bits) | or_bits, and_bits | or_bits);
    set_sr(sr);
}

static void sys_pri_set(const u32 *table)
{
    u32 i;
    for (i = 0; i < 32; i++)
        R32(PRI_TABLE + i * 4) = table[i];
}

/* SYS_TASSEM and SYS_CLRSEM: one byte a semaphore, used through the cache-through mirror. */
static u32 sys_sem_take(u32 n)
{
    u32 taken;
    __asm__ volatile("tas.b @%1\n\tmovt %0" : "=r"(taken) : "r"(SEMAPHORES + UNCACHED + (n & 0xFF)) : "t", "memory");
    return taken;
}

static void sys_sem_clear(u32 n)
{
    R8(SEMAPHORES + UNCACHED + (n & 0xFF)) = 0;
}

static void smpc_now(u32 cmd);

/* SYS_CHGSYSCK. The SMPC's NMI ends the wait (nmi_entry sets CLOCK_BUSY to 2); the VDP, SCU and SCSP registers
 * come back at their power-on values and the slave is off. */
static void sys_clock_set(u32 mode)
{
    u32 sr = irq_off();
    smpc_now(SMPC_RESDISA);
    SCU_AIACK = 0;
    SCU_AREF = 0;
    SH_MCR = BSC_KEY | 0x007C;
    R32(CLOCK_BUSY) = 1;
    smpc_now(mode ? SMPC_CKCHG352 : SMPC_CKCHG320);
    while (*(volatile u32 *)CLOCK_BUSY == 1)
        __asm__ volatile("sleep" : : : "memory");
    R32(CLOCK_BUSY) = 0;
    smpc_now(SMPC_MSHON);
    SH_MCR = BSC_KEY | 0x0078;
    SCU_RSEL = 1;
    SCU_ASR0 = SCU_ASR_VALUE;
    SCU_ASR1 = SCU_ASR_VALUE;
    SCU_AREF = 0x1F;
    SCU_AIACK = 1;
    SCU_IMS = R32(MASK_WORD);
    SCU_IST = R32(MASK_WORD);
    VDP2(0x00) = mode ? 0x0001 : 0x0000;
    smpc_now(SMPC_RESENAB);
    R32(CLOCK_WORD) = mode;
    set_sr(sr);
}

/* The priority table: the upper half the SR value, the lower half the extra mask. */
static void default_priority_table(void)
{
    u32 i, level = 0x00F00000, mask = 0xFFFF;
    for (i = 0; i < 32; i++) {
        u32 word;
        if (i < 7) {
            word = level | mask;
            level -= 0x00100000;
            mask = (mask + mask) & 0xFFFF;
        } else {
            word = i < 9 ? 0x0080FF80 : 0x0070FE00;
        }
        R32(PRI_TABLE + i * 4) = word;
    }
}

static void sys_cd_player(void);
static u32 bup_init(u32 area, u32 work, u32 devices);

/* Vector tables, the SCU routine's tables and the slots. PCLR_MEM lies inside the master's table: its two words are left alone. */
static void install_system_area(void)
{
    u32 i;
    for (i = 0; i < 256; i++) {
        if (VEC_MASTER + i * 4 != PCLR_MEM && VEC_MASTER + i * 4 != PCLR_MEM + 4)
            R32(VEC_MASTER + i * 4) = default_vector(i);
        R32(VEC_SLAVE + i * 4) = (u32)do_nothing;
    }
    for (i = 4; i <= 9; i += 5) {                    /* illegal instruction and CPU address error stop */
        R32(VEC_MASTER + i * 4) = (u32)loop_forever;
        R32(VEC_SLAVE + i * 4) = (u32)loop_forever;
    }
    R32(VEC_MASTER + 11 * 4) = (u32)nmi_entry;
    for (i = 0; i < 32; i++)
        R32(SCU_FUNCS + i * 4) = (u32)return_only;
    R32(SCU_EXTRA) = 0;
    default_priority_table();
    for (i = SLOT_FIRST; i <= SLOT_LAST; i += 4)
        R32(i) = (u32)return_only;
    R32(SLOT_CD_PLAYER) = (u32)sys_cd_player;
    R32(SLOT_PRI_SET) = (u32)sys_pri_set;
    R32(SLOT_SCU_SET) = (u32)sys_scu_set;
    R32(SLOT_SCU_GET) = (u32)sys_scu_get;
    R32(SLOT_CPU_SET) = (u32)sys_cpu_set;
    R32(SLOT_CPU_GET) = (u32)sys_cpu_get;
    R32(SLOT_CLOCK_SET) = (u32)sys_clock_set;
    R32(CLOCK_WORD) = 0;
    R32(SLOT_SEM_TAKE) = (u32)sys_sem_take;
    R32(SLOT_SEM_CLEAR) = (u32)sys_sem_clear;
    R32(SLOT_MASK_SET) = (u32)sys_mask_set;
    R32(SLOT_MASK_CHG) = (u32)sys_mask_chg;
    R32(MASK_WORD) = SCU_ALL_MASKED;
    R32(BUP_TABLE_WORD) = 0;
    R32(SLOT_BUP_INIT) = (u32)bup_init;
}
