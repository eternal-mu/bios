/* SPDX-License-Identifier: MPL-2.0 */
/* The GPU calls (psx-spx, "BIOS GPU Functions"). */
#include "kernel.h"

#define D2 2
#define PATIENCE 0x01000000u

static int wait_status(uint32_t bit) {
    for (uint32_t n = PATIENCE; n; n--)
        if (GPUSTAT & bit) return 0;
    return -1;
}

static int gpu_sync(void) {
    if (!(GPUSTAT & 3u << 29)) return wait_status(1u << 28);
    for (uint32_t n = PATIENCE; DMA_CHCR(D2) & 1u << 24; n--)
        if (!n) return -1;
    while (!(GPUSTAT & 1u << 28)) {}
    GP1 = 0x04000000;
    return 0;
}

static void begin_upload(uint32_t x, uint32_t y, uint32_t w, uint32_t h) {
    GP0 = 0xa0000000;
    GP0 = y << 16 | (x & 0xffff);
    GP0 = h << 16 | (w & 0xffff);
}

static void gpu_dma(const void *from, uint32_t blocks, uint32_t control) {
    GP1 = 0x04000002;
    DPCR = DPCR | 0x800;
    DMA_MADR(D2) = (uint32_t)from;
    DMA_BCR(D2) = blocks;
    DMA_CHCR(D2) = control;
}

__attribute__((used)) uint32_t GPU_dw(uint32_t x, uint32_t y, uint32_t w, uint32_t h, const uint32_t *src) {
    wait_status(1u << 26);
    begin_upload(x, y, w, h);
    uint32_t words = w * h / 2;
    for (uint32_t i = 0; i < words; i++) GP0 = src[i];
    return words * 4;
}

__attribute__((used)) uint32_t gpu_send_dma(uint32_t x, uint32_t y, uint32_t w, uint32_t h, const uint32_t *src) {
    gpu_sync();
    begin_upload(x, y, w, h);
    gpu_dma(src, (w * h / 32) << 16 | 0x10, 0x01000201);
    return 0x1f801810;
}

/* psx-spx: both upload calls leave Ydst, Xsiz and Ysiz in the caller's argument slots, and GPU_dw the end of its data in the fifth. */
extern void GPU_dw_entry(void), gpu_send_dma_entry(void);
__asm__(".pushsection .text\n"
        ".set push\n"
        ".set noreorder\n"
        "GPU_dw_entry:\n"
        "    la    $t0, GPU_dw\n"
        "    b     1f\n"
        "    li    $t1, 1\n"
        "gpu_send_dma_entry:\n"
        "    la    $t0, gpu_send_dma\n"
        "    li    $t1, 0\n"
        "1:  addiu $sp, $sp, -32\n"
        "    sw    $ra, 28($sp)\n"
        "    sw    $t1, 24($sp)\n"
        "    sw    $a1, 36($sp)\n"
        "    sw    $a2, 40($sp)\n"
        "    sw    $a3, 44($sp)\n"
        "    lw    $t2, 48($sp)\n"
        "    nop\n"
        "    jalr  $t0\n"
        "    sw    $t2, 16($sp)\n"
        "    lw    $t1, 24($sp)\n"
        "    lw    $ra, 28($sp)\n"
        "    beqz  $t1, 2f\n"
        "    lw    $t2, 48($sp)\n"
        "    nop\n"
        "    addu  $t2, $t2, $v0\n"
        "    sw    $t2, 48($sp)\n"
        "2:  jr    $ra\n"
        "    addiu $sp, $sp, 32\n"
        ".set pop\n"
        ".popsection\n");

static void SendGP1Command(uint32_t command) { GP1 = command; }

static int GPU_cw(uint32_t command) {
    int state = gpu_sync();
    GP0 = command;
    return state;
}

static int GPU_cwp(const uint32_t *src, uint32_t count) {
    gpu_sync();
    for (uint32_t i = 0; i < count; i++) GP0 = src[i];
    return 0;
}

static void send_gpu_linked_list(const uint32_t *list) {
    gpu_sync();
    DICR = 0;
    gpu_dma(list, 0, 0x01000401);
}

static uint32_t gpu_abort_dma(void) {
    DMA_CHCR(D2) = 0x401;
    GP1 = 0x04000000;
    GP1 = 0x02000000;
    GP1 = 0x01000000;
    return 0x1f801814;
}

static uint32_t GetGPUStatus(void) { return GPUSTAT; }

void gpu_install(void) {
    setA(0x46, GPU_dw_entry);
    setA(0x47, gpu_send_dma_entry);
    setA(0x48, SendGP1Command);
    setA(0x49, GPU_cw);
    setA(0x4a, GPU_cwp);
    setA(0x4b, send_gpu_linked_list);
    setA(0x4c, gpu_abort_dma);
    setA(0x4d, GetGPUStatus);
    setA(0x4e, gpu_sync);
}
