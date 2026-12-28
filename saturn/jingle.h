/* SPDX-License-Identifier: MPL-2.0 */
/* The boot jingle: the modern voicing on one SCSP slot a note, each looping one short sine wave, its level set once a frame (jingle_data.h, from
 * branding/jingles/). A frame costs a few register writes, so the disc is read as without it. What it borrows, the slots' registers and the wave's
 * sound RAM, is kept beside its state and put back before the hand-off: a reset may leave a program's sound data there. */
#include "jingle_data.h"

#define JINGLE_WAVE_AT 0x10000                          /* where the wave sits in sound RAM */
#define JINGLE_RAM ((volatile u16 *)(SOUND_RAM + JINGLE_WAVE_AT))
#define JINGLE_TAIL 3                                   /* frames before the hold's end at which the notes are keyed off */
#define JINGLE_REGS 12                                  /* a slot's registers, 0x00 to 0x16 */
#define JINGLE_MAGIC 0x4A4E4731                         /* the state is in use */
#define KEY_EXECUTE 0x1000
#define KEY_ON 0x0800
#define SLOT_LOOP 0x0020
#define SLOT_REG0 (SLOT_LOOP | JINGLE_WAVE_AT >> 16)    /* the address is under 64 KiB past that */

/* The slots are walked with a pointer: a slot number times its 0x20 bytes would be a shift the SH-2 lacks. Registers are words, by number. */
#define SLOTS ((volatile u16 *)0x25B00000)
#define SLOT_WORDS 16

struct jingle {
    u32 magic, frame, keyed_off;
    u16 ram[JINGLE_WAVE + 1];
    u16 slot[JINGLE_NOTES * JINGLE_REGS];               /* a slot's after another's */
};
#define JINGLE ((volatile struct jingle *)JINGLE_STATE)

static const volatile u32 jingle_on = 0x4A4E474C;       /* 0 silences the image and moves nothing else: tools/saturnrun/run_jingle.py */

static u32 jingle_volume(void)
{
    return JINGLE->magic == JINGLE_MAGIC && !JINGLE->keyed_off ? 15 : 0;
}

/* One frame of the score: the levels of the notes that have struck, then the key on for those that strike now (a sine from its zero: no click). */
static void jingle_play(void)
{
    int pal = VDP2_TVSTAT & TVSTAT_PAL;
    const unsigned char *start = pal ? jingle_start_pal : jingle_start_ntsc, *tl = pal ? jingle_tl_pal : jingle_tl_ntsc;
    volatile u16 *slot = SLOTS;
    u32 n, frame = JINGLE->frame;
    if (frame >= (pal ? JINGLE_FRAMES_PAL : JINGLE_FRAMES_NTSC))
        return;
    for (n = 0; n < frame; n++)
        tl += JINGLE_NOTES;
    for (n = 0; n < JINGLE_NOTES; n++, slot += SLOT_WORDS)
        if (start[n] <= frame) {
            slot[0x0C / 2] = tl[n];
            if (start[n] == frame)
                slot[0] = KEY_EXECUTE | KEY_ON | SLOT_REG0;
        }
}

static void jingle_start(void)
{
    volatile u16 *slot = SLOTS, *kept = JINGLE->slot;
    u32 n, r;
    if (!jingle_on)
        return;
    SCSP_MVOL = SCSP_MEM4MB;                            /* before the first word of sound RAM */
    for (n = 0; n <= JINGLE_WAVE; n++) {
        JINGLE->ram[n] = JINGLE_RAM[n];
        JINGLE_RAM[n] = jingle_wave[n];
    }
    for (n = 0; n < JINGLE_NOTES; n++, slot += SLOT_WORDS) {
        for (r = 0; r < JINGLE_REGS; r++)
            *kept++ = slot[r];
        slot[0x02 / 2] = JINGLE_WAVE_AT & 0xFFFF;
        slot[0x04 / 2] = 0;                             /* loop start */
        slot[0x06 / 2] = JINGLE_WAVE;                   /* loop end */
        slot[0x08 / 2] = 0x001F;                        /* attack at once, no decay: the levels do the shape */
        slot[0x0A / 2] = 0x001F;                        /* release at once */
        slot[0x0C / 2] = 0x00FF;                        /* silent until the first level */
        slot[0x0E / 2] = 0;                             /* no modulation */
        slot[0x10 / 2] = jingle_pitch[n];
        slot[0x12 / 2] = 0;
        slot[0x14 / 2] = 0;                             /* nothing to the DSP */
        slot[0x16 / 2] = 0xE000;                        /* direct send, centre */
    }
    JINGLE->frame = 0;
    JINGLE->keyed_off = 0;
    JINGLE->magic = JINGLE_MAGIC;
    SCSP_MVOL = SCSP_MEM4MB | 15;
    jingle_play();
}

static void jingle_key_off(void)
{
    volatile u16 *slot = SLOTS;
    u32 n;
    for (n = 0; n < JINGLE_NOTES; n++, slot += SLOT_WORDS)
        slot[0] = SLOT_REG0;
    SLOTS[0] = KEY_EXECUTE | SLOT_REG0;
    SCSP_MVOL = SCSP_MEM4MB;
    JINGLE->keyed_off = 1;
}

/* The slots and the sound RAM as they were, the state zero again. */
static void jingle_restore(void)
{
    volatile u16 *slot = SLOTS, *kept = JINGLE->slot;
    volatile u32 *state = (volatile u32 *)JINGLE_STATE;
    u32 n, r;
    for (n = 0; n < JINGLE_NOTES; n++, slot += SLOT_WORDS)
        for (r = 0; r < JINGLE_REGS; r++)
            slot[r] = *kept++;
    for (n = 0; n <= JINGLE_WAVE; n++)
        JINGLE_RAM[n] = JINGLE->ram[n];
    for (n = 0; n < sizeof(struct jingle) / 4; n++)
        state[n] = 0;
}

/* Once a frame of the animation: `frame` of the `end` it and its hold last. */
static void jingle_tick(u32 frame, u32 end)
{
    if (JINGLE->magic != JINGLE_MAGIC)
        return;
    if (JINGLE->keyed_off)
        jingle_restore();                               /* a frame after the key off: the release is over */
    else if (frame + JINGLE_TAIL >= end)
        jingle_key_off();
    else {
        JINGLE->frame++;
        jingle_play();
    }
}

/* Whatever is left, at once: before the hand-off, and when a reset cuts the startup short. */
static void jingle_end(void)
{
    if (JINGLE->magic != JINGLE_MAGIC)
        return;
    if (!JINGLE->keyed_off)
        jingle_key_off();
    jingle_restore();
}
