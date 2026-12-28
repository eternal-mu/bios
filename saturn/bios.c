/* SPDX-License-Identifier: MPL-2.0 */
/* The C layer of the Saturn BIOS, compiled to SH-2 assembly and included by bios.S. No globals: the image has no .data or .bss, and what
 * must be kept lives at the fixed work-RAM addresses in hw.h. */
#include "hw.h"
#include "boot_data.h"

static u32 get_vbr(void)
{
    u32 v;
    __asm__ volatile("stc vbr,%0" : "=r"(v));
    return v;
}

static void set_sr(u32 v)
{
    __asm__ volatile("ldc %0,sr" : : "r"(v) : "memory");
}

static u32 irq_off(void)
{
    u32 sr;
    __asm__ volatile("stc sr,%0" : "=r"(sr));
    set_sr(sr | 0xF0);
    return sr;
}

static void cache_purge(void)
{
    SH_CCR = 0;
    SH_CCR = 0x11;                  /* purge, enable */
    __asm__ volatile("" : : : "memory");    /* RAM may have changed under the compiler too */
}

#include "video.h"

#include "jingle.h"

/* ---- SMPC ------------------------------------------------------------------------------------------------------------------------------ */
static int smpc_idle(void)
{
    u32 i;
    for (i = 0; i < 0x100000; i++) {
        if (!(SMPC_SF & 1))
            return 1;
        poll_frame();
    }
    return 0;
}

/* A command with no wait for the display: for the clock change, where the VDP2 is off. */
static void smpc_now(u32 cmd)
{
    if (!smpc_idle())
        return;
    SMPC_SF = 1;
    SMPC_COMREG = cmd;
    smpc_idle();
}

/* Commands go out during the display period, well clear of the 300 us after V-Blank-In. */
static void smpc_command(u32 cmd)
{
    if (!smpc_idle())
        return;
    wait_display();
    SMPC_SF = 1;
    SMPC_COMREG = cmd;
    smpc_idle();
}

/* INTBACK, status only: the area code is OREG9. */
static u32 smpc_area_code(void)
{
    if (!smpc_idle())
        return 0;
    wait_display();
    SMPC_IREG0 = 0x01;
    SMPC_IREG1 = 0x00;
    SMPC_IREG2 = 0xF0;
    SMPC_SF = 1;
    SMPC_COMREG = SMPC_INTBACK;
    if (!smpc_idle())
        return 0;
    return SMPC_OREG(9) & 0x0F;
}

#include "syscalls.h"
#include "cd.h"
#include "disc.h"
#include "bup.h"

extern void enter_program(u32 entry, u32 stack) __attribute__((noreturn));
extern void restart_screen(void) __attribute__((noreturn));

static void hardware_init(void)
{
    SCU_IMS = SCU_ALL_MASKED;
    VDP1_PTMR = 0;                  /* no plotting */
    VDP1_TVMR = 0;
    VDP1_FBCR = 0;
    VDP1_EWDR = 0;
    VDP1_EWLR = 0;
    VDP1_EWRR = 0;
    SCSP_MVOL = SCSP_MEM4MB | jingle_volume();      /* volume 0 unless the boot sound is playing */
    SCU_ASR0 = SCU_ASR_VALUE;
    SCU_ASR1 = SCU_ASR_VALUE;
    SCU_AREF = 0x1F;
    SCU_AIACK = 1;
    smpc_command(SMPC_RESENAB);
    smpc_command(SMPC_SSHOFF);
    smpc_command(SMPC_SNDOFF);      /* the sound CPU stays off */
    SMPC_DDR1 = 0;
    SMPC_DDR2 = 0;
    SMPC_IOSEL = 0;
    SMPC_EXLE = 0;
}

/* ---- the boot picture ------------------------------------------------------------------------------------------------------------------ */
struct anim {
    u32 frame, running, vblank;
    int step;
};
#define ANIM ((volatile struct anim *)ANIM_STATE)

/* 1 at the start of V-blank, once a frame. */
static int vblank_edge(void)
{
    u32 v = VDP2_TVSTAT & TVSTAT_VBLANK, edge = v && !ANIM->vblank;
    ANIM->vblank = v;
    return edge;
}

/* 1 once per frame, at the start of V-blank; a running boot animation advances then. The disc is read between these calls. */
static int poll_frame(void)
{
    u32 edge = vblank_edge();
    if (edge && ANIM->running) {
        int pal = VDP2_TVSTAT & TVSTAT_PAL;
        u32 f = ANIM->frame, frames = pal ? ANIM_FRAMES_PAL : ANIM_FRAMES_NTSC;
        if (f < frames) {
            anim_frames(pal, f, f + 1);
            ANIM->step = (pal ? word_step_pal : word_step_ntsc)[f];
        }
        ANIM->frame = f + 1;
        jingle_tick(f, frames + (pal ? HOLD_FRAMES_PAL : HOLD_FRAMES_NTSC));
    }
    return edge;
}

/* The animation's frame 0 is the empty ground. The ground takes most of a frame to copy, so the frames that pass while it goes up are counted
 * and what they changed is drawn on top of it afterwards: the animation keeps its time. */
static void animation_start(void)
{
    int pal = VDP2_TVSTAT & TVSTAT_PAL;
    u32 row;
    ANIM->frame = 2;
    ANIM->step = -1;
    ANIM->vblank = 1;
    ANIM->running = 0;
    for (row = 0; row < art_rects[art_finished[0]][3]; row += 8) {
        blit_rows(art_finished[0], row, row + 8);
        if (vblank_edge())
            ANIM->frame++;
    }
    anim_frames(pal, 0, ANIM->frame);
    ANIM->running = 1;
    jingle_start();
}

/* The rest of the animation and the hold after it, less whatever the disc read already took. */
static void animation_finish(void)
{
    int pal = VDP2_TVSTAT & TVSTAT_PAL;
    u32 end = pal ? ANIM_FRAMES_PAL + HOLD_FRAMES_PAL : ANIM_FRAMES_NTSC + HOLD_FRAMES_NTSC;
    while (ANIM->frame < end)
        poll_frame();
    ANIM->running = 0;
    jingle_end();
}

#include "screen.h"

extern void clear_blocks(u32 at, u32 blocks);

/* Both work RAMs above the system area, a piece at a time so that the animation runs meanwhile. */
static void clear_work_rams(void)
{
    u32 a;
    for (a = UNCACHED + LOW_RAM; a < UNCACHED + LOW_END; a += CLEAR_PIECE) {
        clear_blocks(a, CLEAR_PIECE / 16);
        poll_frame();
    }
    for (a = UNCACHED + SYSTEM_END; a < UNCACHED + WORK_END; a += CLEAR_PIECE) {
        clear_blocks(a, CLEAR_PIECE / 16);
        poll_frame();
    }
}

/* The system area below the stacks to zero, the power-on clear memory kept: what a reset keeps and a new start begins from. */
static void clear_system_area(void)
{
    u32 a;
    for (a = VEC_MASTER; a < SYSTEM_END - 0x1000; a += 4)
        if (a != PCLR_MEM && a != PCLR_MEM + 4)
            R32(a) = 0;
}

/* The checked disc's program: every SCU interrupt masked, the cache purged, entered at IP offset 0xE00. */
static __attribute__((noreturn)) void hand_off(const struct boot *b)
{
    sound_off();                    /* the player may have been sounding */
    text(176, "Starting disc", INK_TEXT);
    R32(MASK_WORD) = SCU_ALL_MASKED;
    SCU_IMS = SCU_ALL_MASKED;
    SCU_IST = 0;
    cache_purge();
    enter_program(IP_ADDR + 0xE00, b->stack);
}

#include "restart.h"

/* SYS_EXECDMP: the screen as at power-on, from any state; never returns. */
static void sys_cd_player(void)
{
    irq_off();
    restart_screen();
}

/* bios.S has set up the bus controller and the on-chip registers and, at power-on, cleared the system area: the picture comes first, then
 * the rest of work RAM. The reset button only raises an NMI: there what the program left running is stopped and the dot clock put back to 320
 * first, and only the system area is cleared, here, the power-on clear memory kept. */
__attribute__((used)) static void bios_main(u32 warm)
{
    u32 area;
    struct boot b;
    int state;
    smpc_now(SMPC_RESDISA);
    if (warm) {
        others_stop();
        jingle_end();               /* a reset pressed while it played: put the sound memory back first */
        clear_system_area();
    }
    install_system_area();
    if (warm) {
        dots_320();
        smpc_now(SMPC_RESDISA);     /* the clock change enabled the button again */
    }
    video_init();
    animation_start();
    if (!warm)
        clear_work_rams();          /* before the reset button is enabled: a reset must not leave it half done */
    hardware_init();
    area = smpc_area_code();
    state = disc_boot(area, &b);
    animation_finish();
    if (state == DISC_OK)
        hand_off(&b);
    screen(state, 1);
}
