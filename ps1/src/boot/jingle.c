/* SPDX-License-Identifier: MPL-2.0 */
/* The boot jingle on the SPU: the modern voicing of branding/jingles/converge.json as one ADPCM sample on voice 0, synthesized and encoded at build time
   (jingle_data.h). The vertical blank element calls jingle_tick once a frame, before it draws.

   Frame 0 keeps what it is about to change, sends the first of the sample and keys the voice on; a piece more follows each frame, well ahead of the voice.
   Eight frames before the picture is over the voice is keyed off and its registers put back, and the sample's sound RAM is cleared a piece a frame, so
   the hand-off finds sound registers and sound RAM as they are without the sound. A warm boot shows no picture and so never reaches frame 0. */
#include "../../include/boot.h"
#include "../../include/hw.h"
#include "jingle_data.h"

#define SPU(at) MMIO16(0x1f801c00u + (at))
#define SAMPLE 0x1000u          /* its place in sound RAM, above the capture buffers */
#define PIECE 512u              /* halfwords a frame: 1 KiB, about five times what the voice plays in one */
#define OFF_BEFORE_END 8u       /* frames */
#define CLEAR_PIECES 6u
#define ON 0x4a4e474cu          /* the muted run of tools/ps1run/run_jingle.py writes 0 over this word */

static const volatile uint32_t enabled = ON;
static uint16_t kept[8];        /* voice 0's registers */
static uint16_t kept_address, kept_control;
static uint32_t sent, cleared;

/* `halves` halfwords from `from` (0: zeros) to sound RAM at `at`, through the FIFO, 32 at a time. */
static void send(uint32_t at, const uint16_t *from, uint32_t halves) {
    uint16_t control = SPU(0x1aa);
    SPU(0x1a6) = (uint16_t)(at >> 3);
    for (uint32_t done = 0; done < halves; done += 32) {
        for (uint32_t i = 0; i < 32; i++) SPU(0x1a8) = from && done + i < halves ? from[done + i] : 0;
        SPU(0x1aa) = (uint16_t)(control | 0x10); /* manual write */
        for (uint32_t n = 0x1000; (SPU(0x1ae) & 0x400) && n; n--) {}
        SPU(0x1aa) = control;
    }
}

static void next_piece(void) {
    uint32_t left = JINGLE_HALFWORDS - sent, now = left < PIECE ? left : PIECE;
    if (!now) return;
    send(SAMPLE + 2 * sent, jingle_adpcm + sent, now);
    sent += now;
}

static void start(void) {
    for (int r = 0; r < 8; r++) kept[r] = SPU(2 * r);
    kept_address = SPU(0x1a6);
    kept_control = SPU(0x1ac);
    SPU(0x1ac) = 4; /* normal transfer */
    next_piece();
    next_piece();
    SPU(0x00) = 0x3fff; /* volumes */
    SPU(0x02) = 0x3fff;
    SPU(0x04) = 0x0800; /* 22050 Hz */
    SPU(0x06) = SAMPLE >> 3;
    SPU(0x0e) = SAMPLE >> 3;
    SPU(0x08) = 0x000f; /* at full at once, and there until keyed off; off at once */
    SPU(0x0a) = 0x0000;
    SPU(0x188) = 1; /* key on */
}

static void stop(void) {
    SPU(0x18c) = 1; /* key off */
    for (int r = 0; r < 8; r++)
        if (r != 6) SPU(2 * r) = kept[r]; /* register 6 is the envelope's own level */
    SPU(0x188) = 0;
    SPU(0x18c) = 0xffff; /* as spu_start left it: every voice off */
}

static void clear_piece(void) {
    uint32_t piece = (JINGLE_HALFWORDS / CLEAR_PIECES + 32) & ~31u;
    if (cleared >= JINGLE_HALFWORDS) return;
    send(SAMPLE + 2 * cleared, 0, piece);
    cleared += piece;
    if (cleared < JINGLE_HALFWORDS) return;
    SPU(0x1a6) = kept_address;
    SPU(0x1ac) = kept_control;
    for (int r = 0; r < 8; r++) kept[r] = 0; /* RAM as the boot cleared it */
    kept_address = kept_control = 0;
    sent = 0;
}

void jingle_tick(uint32_t frame, uint32_t frames) {
    if (enabled != ON || frame >= frames) return;
    if (frame == 0) start();
    else if (frame < frames - OFF_BEFORE_END) next_piece();
    else if (frame == frames - OFF_BEFORE_END) stop();
    else clear_piece();
}
