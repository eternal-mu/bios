/* SPDX-License-Identifier: MPL-2.0 */
/* Root counter calls (psx-spx, "BIOS Timer Functions"); 3 stands for vertical blank where a call takes it. */
#include "kernel.h"

static int init_timer(uint32_t t, uint32_t reload, uint32_t flags) {
    if (t > 2) return 0;
    uint32_t mode = flags & 0x10 ? 0x49 : 0x48;
    if (!(flags & 1)) mode |= 0x100;
    if (flags & 0x1000) mode |= 0x10;
    TIMER_MODE(t) = 0;
    TIMER_TARGET(t) = (uint16_t)reload;
    TIMER_MODE(t) = (uint16_t)mode;
    return 1;
}

static int get_timer(uint32_t t) { return t > 2 ? 0 : TIMER_VALUE(t); }

static int timer_irq_bit(uint32_t t) { return t == 3 ? IRQ_VBLANK : IRQ_TMR0 + (int)t; }

static int enable_timer_irq(uint32_t t) {
    if (t > 3) return 0;
    I_MASK = I_MASK | 1u << timer_irq_bit(t);
    return t < 3;
}

static int disable_timer_irq(uint32_t t) {
    if (t <= 3) I_MASK = I_MASK & ~(1u << timer_irq_bit(t));
    return 1;
}

static int restart_timer(uint32_t t) {
    if (t > 2) return 0;
    TIMER_VALUE(t) = 0;
    return 1;
}

void timers_install(void) {
    setB(0x02, init_timer);
    setB(0x03, get_timer);
    setB(0x04, enable_timer_irq);
    setB(0x05, disable_timer_irq);
    setB(0x06, restart_timer);
}
