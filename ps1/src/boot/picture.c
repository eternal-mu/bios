/* SPDX-License-Identifier: MPL-2.0 */
/* reliaBIOS's boot picture at 640 x 480 interlaced, drawn from a vertical blank element while the disc is read. The art is generated from
   branding/ by gen_boot.py. */
#include "../../include/boot.h"
#include "../../include/kernel.h"
#include "boot_art.h"

static ChainElement element;
static volatile uint32_t frame;
static int pal;
static uint32_t word_drawn;
static volatile int message_wanted;
static int quiet; /* a warm boot: a blank ground, and the message if it comes to that */

static void rectangle(int x, int y, int w, int h, uint32_t colour) {
    while (!(GPUSTAT & 1u << 26)) {}
    GP0 = 0x60000000u | colour;
    GP0 = (uint32_t)y << 16 | (uint32_t)x;
    GP0 = (uint32_t)h << 16 | (uint32_t)w;
}

static void draw(uint32_t at) {
    uint32_t total = pal ? ART_FRAMES_PAL : ART_FRAMES_NTSC;
    uint32_t i = at < total ? at : total - 1;
    if (quiet) goto message;
    const uint16_t *widths = pal ? art_bars_pal[i] : art_bars_ntsc[i];
    for (int bar = 0; bar < 4; bar++)
        if (widths[bar])
            rectangle(ART_MARK_X + art_bar_boxes[bar][0], ART_MARK_Y + art_bar_boxes[bar][1], widths[bar], art_bar_boxes[bar][2], ART_MARK);
    uint32_t step = pal ? art_word_pal[i] : art_word_ntsc[i];
    if (step != word_drawn) { /* the word rises a font pixel and brightens at each step */
        word_drawn = step;
        rectangle(ART_WORD_X, ART_WORD_Y, ART_WORD_WIDTH * ART_WORD_PX, 10 * ART_WORD_PX, ART_GROUND);
        for (uint32_t r = 0; r < sizeof art_word_runs / 3; r++)
            rectangle(ART_WORD_X + art_word_runs[r][0] * ART_WORD_PX, ART_WORD_Y + (int)(4 - step + art_word_runs[r][1]) * ART_WORD_PX,
                      art_word_runs[r][2] * ART_WORD_PX, ART_WORD_PX, art_fades[step - 1]);
    }
message:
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
    draw(frame);
    frame = frame + 1;
}

void video_start(int is_pal, int no_picture) {
    pal = is_pal;
    quiet = no_picture;
    frame = quiet ? (pal ? ART_FRAMES_PAL : ART_FRAMES_NTSC) : 0; /* quiet: already over */
    word_drawn = 0;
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
    rectangle(0, 0, 640, 480, quiet ? 0 : ART_GROUND);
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
}
