/* SPDX-License-Identifier: MPL-2.0 */
/* What a program finds in the sound, DMA, counter and geometry hardware. */
#include "../../include/boot.h"
#include "../../include/hw.h"

#define SPU(at) MMIO16(0x1f801c00u + (at))

static void spu_start(void) {
    SPU(0x1aa) = 0;
    SPU(0x18c) = 0xffff; /* every voice off */
    SPU(0x18e) = 0xffff;
    for (uint32_t at = 0x190; at <= 0x19a; at += 2) SPU(at) = 0; /* no modulation, noise or voice reverb */
    for (uint32_t at = 0x1c0; at < 0x200; at += 2) SPU(at) = 0; /* reverb setup: silent */
    SPU(0x1a2) = 0xfffe; /* its work area: the last bytes of sound RAM */
    SPU(0x1b0) = 0;      /* CD and external input volumes */
    SPU(0x1b2) = 0;
    SPU(0x1b4) = 0;
    SPU(0x1b6) = 0;
    SPU(0x180) = 0x3fff;
    SPU(0x182) = 0x37ef;
    SPU(0x184) = 0x5ebc;
    SPU(0x186) = 0x5ebc;
    SPU(0x1aa) = 0xc085;
}

/* Channels 2 and 3 are left with their interrupt enabled and their completion flag standing: one empty list to the GPU, and the disc reads. */
static void dma_start(void) {
    static uint32_t empty_list;
    DICR = 0x008c0000;
    DPCR = 0x9099 | 0x800;
    empty_list = 0x00ffffff;
    GP1 = 0x04000002;
    DMA_MADR(2) = (uint32_t)&empty_list;
    DMA_BCR(2) = 0;
    DMA_CHCR(2) = 0x01000401;
    for (uint32_t n = 0x100000; (DMA_CHCR(2) & 1u << 24) && n; n--) {}
    GP1 = 0x04000000;
    DPCR = 0x9099;
}

/* Every counter counts, on the system clock, with no target: one whose mode was never written may stand still. */
static void counters_start(void) {
    for (int t = 0; t < 3; t++) {
        TIMER_MODE(t) = 0;
        TIMER_TARGET(t) = 0;
    }
}

/* Waits for counter 1 to count a scanline on. Bounded: a counter that stands still must not hold up the boot. */
static int next_line(void) {
    uint16_t at = TIMER_VALUE(1);
    for (uint32_t n = 0x10000; n; n--)
        if (TIMER_VALUE(1) != at) return 1;
    return 0;
}

/* 200 scanlines in the PAL mode: counter 1 counts them, counter 2 the CPU clock / 8 meanwhile (region.c has the figures). One field goes by
   first, so that the change of mode has taken hold wherever it waits for a field's end. */
int console_is_pal(void) {
    uint32_t ticks = 0;
    GP1 = 0;
    GP1 = 0x08000008u;
    TIMER_MODE(1) = 0x100;
    TIMER_MODE(2) = 0x200;
    int line = 0;
    while (line < 314 && next_line()) line++;
    if (line == 314) {
        uint16_t lines = TIMER_VALUE(1), from = TIMER_VALUE(2);
        while ((uint16_t)(TIMER_VALUE(1) - lines) < 200 && next_line()) {}
        if ((uint16_t)(TIMER_VALUE(1) - lines) >= 200) ticks = (uint16_t)(TIMER_VALUE(2) - from);
    }
    TIMER_MODE(1) = 0; /* as counters_start left them */
    TIMER_MODE(2) = 0;
    GP1 = 0;
    return clock_is_pal(ticks);
}

void hardware_start(void) {
    gte_start();
    spu_start();
    dma_start();
    counters_start();
}
