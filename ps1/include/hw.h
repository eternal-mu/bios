/* SPDX-License-Identifier: MPL-2.0 */
/* The machine: I/O ports and the system control coprocessor (psx-spx). */
#ifndef HW_H
#define HW_H

#include <stddef.h>
#include <stdint.h>

#define MMIO8(a) (*(volatile uint8_t *)(a))
#define MMIO16(a) (*(volatile uint16_t *)(a))
#define MMIO32(a) (*(volatile uint32_t *)(a))

#define I_STAT MMIO32(0x1f801070)
#define I_MASK MMIO32(0x1f801074)
#define IRQ_VBLANK 0
#define IRQ_GPU 1
#define IRQ_CDROM 2
#define IRQ_DMA 3
#define IRQ_TMR0 4
#define IRQ_PAD 7
#define IRQ_COUNT 11

#define DPCR MMIO32(0x1f8010f0)
#define DICR MMIO32(0x1f8010f4)
#define DMA_MADR(n) MMIO32(0x1f801080 + 16 * (n))
#define DMA_BCR(n) MMIO32(0x1f801084 + 16 * (n))
#define DMA_CHCR(n) MMIO32(0x1f801088 + 16 * (n))

#define TIMER_VALUE(t) MMIO16(0x1f801100 + 16 * (t))
#define TIMER_MODE(t) MMIO16(0x1f801104 + 16 * (t))
#define TIMER_TARGET(t) MMIO16(0x1f801108 + 16 * (t))

#define GP0 MMIO32(0x1f801810)
#define GP1 MMIO32(0x1f801814)
#define GPUREAD MMIO32(0x1f801810)
#define GPUSTAT MMIO32(0x1f801814)

#define RAM_SIZE_REG MMIO32(0x1f801060)

static inline uint32_t cop0_status(void) {
    uint32_t v;
    __asm__ volatile("mfc0 %0, $12\n nop" : "=r"(v));
    return v;
}
static inline void cop0_set_status(uint32_t v) { __asm__ volatile("mtc0 %0, $12\n nop\n nop" ::"r"(v) : "memory"); }

/* Turns interrupts off and returns what to hand to irq_restore. */
static inline uint32_t irq_off(void) {
    uint32_t sr = cop0_status();
    cop0_set_status(sr & ~1u);
    return sr;
}
static inline void irq_restore(uint32_t sr) { cop0_set_status(sr); }

#endif
