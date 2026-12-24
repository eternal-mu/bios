/* SPDX-License-Identifier: MPL-2.0 */
/* The screen reached from a running program, a disc started from the screen, and the reset button. A program may have left anything running
 * or set, so the machine is brought back by hand to what a disc's program is promised at power-on, and only then is a disc checked and entered. */

/* The assembly's on-chip tables and their writers (bios.S). */
extern void write_onchip(const u32 *pairs);
extern void write_bsc(const u32 *pairs, u32 count);
extern const u32 onchip_master[], dma_vectors[];

static void set_vbr(u32 v)
{
    __asm__ volatile("ldc %0,vbr" : : "r"(v) : "memory");
}

/* The SCU's three DMA channels and its DSP, and the master's two DMA channels: all write memory on their own, so they stop before it is cleared. */
static void dma_stop(void)
{
    u32 channel;
    for (channel = 0; channel < 3 * SCU_DMA_STRIDE; channel += SCU_DMA_STRIDE) {
        R32(SCU_D0EN + channel) = 0;
    }
    SCU_DSTP = 1;
    SCU_PPAF = 0;
    SH_CHCR0 = 0;
    SH_CHCR1 = 0;
    (void)SH_DMAOR;                     /* read, then cleared: that also clears the flags that hold DMA off */
    SH_DMAOR = 0;
}

/* The on-chip peripherals a program may have started, then their power-on values. */
static void onchip_reset(void)
{
    SH_DRCR0 = 0;
    SH_DRCR1 = 0;
    FRT_TCR = 0;
    FRT_FTCSR = 0;
    WDT_WTCSR = 0xA518;                 /* stopped, at its reset value */
    SH_SCR = 0;
    SH_SBYCR = 0;
    SH_DVCR = 0;
    UBC_BBRA = 0;
    UBC_BBRB = 0;
    UBC_BRCR = 0;
    write_onchip(onchip_master);
    write_bsc(dma_vectors, 3);
}

/* The second CPU off, every interrupt masked and no DMA: all of it writes memory on its own, so it stops before memory is cleared. */
static void others_stop(void)
{
    SMPC_IREG0 = SMPC_BREAK;            /* ends a peripheral read the program left waiting */
    smpc_now(SMPC_SSHOFF);              /* first: it may be writing what follows */
    SCU_IMS = SCU_ALL_MASKED;
    dma_stop();
}

/* 320 dots, and VDP1, VDP2, the SCU and the sound chip back at their power-on values (SMPC manual). The change raises an NMI and restores
 * the stored mask, so the system area is installed first. */
static void dots_320(void)
{
    sys_clock_set(0);
    (void)SH_DMAOR;                     /* the change's NMI raised NMIF: read, then cleared */
    SH_DMAOR = 0;
}

/* The second CPU off, no DMA, every interrupt masked, the system area and its own vector table as at power-on, 320 dots, the finished
 * picture and silence. Work RAM above the system area is left alone. */
static void machine_reset(void)
{
    ANIM->running = 0;                  /* a program may have left anything there */
    others_stop();
    clear_system_area();
    install_system_area();
    set_vbr(VEC_MASTER);
    onchip_reset();
    cache_purge();
    dots_320();
    sound_off();                        /* before the player could turn the volume up on a program's voices */
    video_init();                       /* the display on again: what follows waits for V-Blank */
    hardware_init();
    cd_recover();
    draw_finished();
}

/* Start on the screen, or a disc that appears on the power-on one: the same checks and hand-off as at power-on. Returns why not. */
static int start_disc(void)
{
    struct boot b;
    int state;
    machine_reset();
    clear_work_rams();
    state = disc_boot(smpc_area_code(), &b);
    if (state == DISC_OK)
        hand_off(&b);
    return state;
}

__attribute__((used)) static void player_main(void)
{
    machine_reset();
    screen(disc_contents(), 0);
}
