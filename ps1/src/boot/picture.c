/* SPDX-License-Identifier: MPL-2.0 */
/* reliaBIOS's boot picture at 640 x 480 interlaced: a ground the GPU shades once, then each frame's finished rectangles, uploaded from a
   vertical blank element while the disc is read. The art is generated from branding/ by gen_boot.py. */
#include "../../include/boot.h"
#include "../../include/kernel.h"
#include "boot_art.h"

static ChainElement element;
static volatile uint32_t frame;
static int pal;
static uint32_t drawn; /* how many of the animation's rectangles are on screen */
static volatile int message_wanted;
static int quiet; /* a warm boot: a blank ground, and the message if it comes to that */

static void rectangle(int x, int y, int w, int h, uint32_t colour) {
    while (!(GPUSTAT & 1u << 26)) {}
    GP0 = 0x60000000u | colour;
    GP0 = (uint32_t)y << 16 | (uint32_t)x;
    GP0 = (uint32_t)h << 16 | (uint32_t)w;
}

/* The ground goes to the GPU as a linked list on DMA channel 2, so that the drive's start is not held up while it draws. The list stays in the
   free kernel RAM above the resident part (bios.ld) until video_stop clears it again. */
extern uint32_t __bss_end[];
#define GPU_DMA 2
#define CELL_WORDS 9 /* a list node's header and a shaded quad */
#define LIST_WORDS (ART_GRID_X * ART_GRID_Y * CELL_WORDS + 4)

static uint32_t *node(uint32_t *p, uint32_t words) {
    *p = words << 24 | ((uint32_t)(p + 1 + words) & 0x00ffffffu);
    return p + 1;
}

/* One dithered quad a grid cell, shaded between the grid's four colours. */
static void ground(void) {
    const uint32_t w = 640 / ART_GRID_X, h = 480 / ART_GRID_Y;
    uint32_t *p = node(__bss_end, 1);
    *p++ = 0xe1000600; /* dithered, as the rectangles uploaded over it are */
    for (uint32_t j = 0; j < ART_GRID_Y; j++)
        for (uint32_t i = 0; i < ART_GRID_X; i++) {
            const uint32_t *corner = &art_ground[j * (ART_GRID_X + 1) + i];
            uint32_t x = i * w, y = j * h;
            p = node(p, CELL_WORDS - 1);
            *p++ = 0x38000000u | corner[0];
            *p++ = y << 16 | x;
            *p++ = corner[1];
            *p++ = y << 16 | (x + w);
            *p++ = corner[ART_GRID_X + 1];
            *p++ = (y + h) << 16 | x;
            *p++ = corner[ART_GRID_X + 2];
            *p++ = (y + h) << 16 | (x + w);
        }
    *p = 1u << 24 | 0x00ffffffu; /* the last node */
    p[1] = 0xe1000400;
    DPCR = DPCR | 0x800;
    GP1 = 0x04000002;
    DMA_MADR(GPU_DMA) = (uint32_t)__bss_end;
    DMA_BCR(GPU_DMA) = 0;
    DMA_CHCR(GPU_DMA) = 0x01000401;
}

/* Bounded, like every wait of the boot on the hardware. */
static void ground_sent(void) {
    for (uint32_t n = 0x100000; (DMA_CHCR(GPU_DMA) & 1u << 24) && n; n--) {}
}

/* The channel, the GPU's DMA direction and the RAM as they were before ground(). */
static void ground_clear(void) {
    ground_sent();
    GP1 = 0x04000000;
    DPCR = DPCR & ~0x800u;
    for (uint32_t i = 0; i < LIST_WORDS; i++) __bss_end[i] = 0;
}

/* Upload one finished rectangle {x, y, width, height, first pixel}; the width is even. */
static void patch(const uint32_t *r) {
    const uint8_t *p = art_pixels + r[4];
    while (!(GPUSTAT & 1u << 26)) {}
    GP0 = 0xa0000000u;
    GP0 = r[1] << 16 | r[0];
    GP0 = r[3] << 16 | r[2];
    for (uint32_t n = r[2] * r[3] / 2; n; n--, p += 2) GP0 = art_clut[p[0]] | (uint32_t)art_clut[p[1]] << 16;
}

static void draw(uint32_t at) {
    uint32_t total = pal ? ART_FRAMES_PAL : ART_FRAMES_NTSC;
    if (!quiet) {
        uint32_t upto = (pal ? art_upto_pal : art_upto_ntsc)[(at < total ? at : total - 1) + 1];
        const uint16_t *list = pal ? art_draw_pal : art_draw_ntsc;
        ground_sent(); /* the rectangles go on top of it */
        for (; drawn < upto; drawn++) patch(art_rects[list[drawn]]);
    }
    if (message_wanted && at >= total) {
        for (uint32_t r = 0; r < sizeof art_message_runs / 3; r++)
            rectangle(ART_MESSAGE_X + art_message_runs[r][0] * ART_MESSAGE_PX, ART_MESSAGE_Y + art_message_runs[r][1] * ART_MESSAGE_PX,
                      art_message_runs[r][2] * ART_MESSAGE_PX, ART_MESSAGE_PX, ART_INK);
        message_wanted = 0;
    }
}

static int blank_pending(void) { return (int)(I_STAT & I_MASK & 1u << IRQ_VBLANK); }

static void blank(int unused) {
    (void)unused;
    I_STAT = ~(1u << IRQ_VBLANK);
    jingle_tick(frame, pal ? ART_FRAMES_PAL : ART_FRAMES_NTSC);
    draw(frame);
    frame = frame + 1;
}

void video_start(int is_pal, int no_picture) {
    pal = is_pal;
    quiet = no_picture;
    frame = quiet ? (pal ? ART_FRAMES_PAL : ART_FRAMES_NTSC) : 0; /* quiet: already over */
    drawn = 0;
    message_wanted = 0;
    uint32_t top = (pal ? 0xa3 : 0x88) - 120;
    GP1 = 0;
    GP1 = 0x08000027u | (pal ? 8 : 0); /* 640 x 480 interlaced */
    GP1 = 0x06000000u | 0x260 | (0x260 + 320 * 8) << 12;
    GP1 = 0x07000000u | top | (top + 240) << 10;
    GP1 = 0x05000000;
    GP0 = 0xe1000400; /* drawing into the displayed field is allowed, so both fields are drawn */
    GP0 = 0xe2000000;
    GP0 = 0xe3000000;
    GP0 = 0xe4000000u | 479 << 10 | 639;
    GP0 = 0xe5000000;
    GP0 = 0xe6000000;
    if (quiet)
        rectangle(0, 0, 640, 480, 0);
    else
        ground();
    GP1 = 0x03000000;
    element.handler = blank;
    element.verifier = blank_pending;
    SysEnqIntRP(1, &element);
    I_STAT = ~(1u << IRQ_VBLANK);
    I_MASK = I_MASK | 1u << IRQ_VBLANK;
    ExitCriticalSection();
}

int video_finished(void) { return frame >= (pal ? ART_FRAMES_PAL : ART_FRAMES_NTSC); }

void video_wait(int frames) {
    for (uint32_t until = frame + (uint32_t)frames; (int32_t)(until - frame) > 0;) {}
}

void video_no_disc(void) {
    while (!video_finished()) {}
    message_wanted = 1;
}

void video_stop(void) {
    EnterCriticalSection();
    SysDeqIntRP(1, &element);
    I_MASK = I_MASK & ~(1u << IRQ_VBLANK);
    if (!quiet) ground_clear();
}
