/* SPDX-License-Identifier: MPL-2.0 */
/* The pad calls (psx-spx, "BIOS Joypad Functions") and the vertical blank element that serves pads and memory cards.
   It sits on the priority 2 chain, which a blank reaches only with the timer handler's own acknowledge off. */
#include "../../include/io.h"
#include "../../include/kernel.h"

static uint8_t *buffers[2];
static uint8_t own[2][PAD_BYTES]; /* PAD_init2's hidden buffers */
static uint32_t destination;      /* PAD_init2's button_dest */
int pad_enabled;     /* also written by the functions at P+884h and P+894h (src/kernel/patch.s) */
int pad_acknowledge; /* ChangeClearPAD's flag */
const uint8_t *pad_output[2]; /* SetPadOutput's buffers, written by the function at P+7A0h */
static ChainElement element;

static uint32_t PAD_dr(void) {
    uint32_t held = pad_buttons(own[0]) | pad_buttons(own[1]) << 16;
    *(volatile uint32_t *)destination = held; /* with no button_dest this writes address 0, as documented */
    return held;
}

static int blank_pending(void) { return (int)(I_STAT & I_MASK & 1u << IRQ_VBLANK); }

static void blank(int unused) {
    (void)unused;
    static const PadFilter filters[2] = {patch_filter_first, patch_filter_second}; /* in RAM, where a program changes them */
    if (pad_enabled)
        for (int slot = 0; slot < 2; slot++)
            if (buffers[slot]) wire_pad(&sio_wire, slot, buffers[slot], pad_output[slot], filters);
    if (pad_enabled && destination) PAD_dr();
    card_vblank();
    patch_acknowledge(); /* in RAM, where a program can take it out */
}

/* What StartPAD2 and StartCARD2 have in common, and the two stops: all of them leave interrupts on. */
void pad_card_start(void) {
    element.handler = blank;
    element.verifier = blank_pending;
    SysEnqIntRP(2, &element); /* an element that is already there moves, never doubles */
    ChangeClearRCnt(3, 0);
    pad_acknowledge = 1;
    I_MASK = I_MASK | 1u << IRQ_VBLANK;
    ExitCriticalSection();
}

void pad_card_stop(void) {
    SysDeqIntRP(2, &element);
    ChangeClearRCnt(3, 1);
    ExitCriticalSection();
}

void pad_set_enabled(int enabled) { pad_enabled = enabled; }

/* StopPAD2 has no value a program can use. */
static int InitPAD2(uint8_t *one, int size_one, uint8_t *two, int size_two) {
    buffers[0] = one;
    buffers[1] = two;
    pad_output[0] = pad_output[1] = 0;
    if (one && size_one > 0) memset(one, 0, (size_t)size_one);
    if (two && size_two > 0) memset(two, 0, (size_t)size_two);
    pad_enabled = 1;
    return 1;
}

static int StartPAD2(void) {
    pad_card_start();
    return 1;
}

static int StopPAD2(void) {
    pad_card_stop();
    return 1;
}

static int PAD_init2(uint32_t type, uint32_t button_dest) {
    if (type != 0x20000000u && type != 0x20000001u) return 0;
    destination = 0;
    memset(own, 0xff, sizeof own);
    InitPAD2(own[0], PAD_BYTES, own[1], PAD_BYTES);
    StartPAD2();
    destination = button_dest;
    return 2;
}

void io_install(void) {
    setB(0x12, InitPAD2);
    setB(0x13, StartPAD2);
    setB(0x14, StopPAD2);
    setB(0x15, PAD_init2);
    setB(0x16, PAD_dr);
    setB(0x5b, ChangeClearPAD);
    card_install();
    bu_install();
}
