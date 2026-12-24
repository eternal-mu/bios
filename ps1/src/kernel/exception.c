/* SPDX-License-Identifier: MPL-2.0 */
/* Exceptions (psx-spx, "BIOS Interrupt/Exception Handling"): the four priority chains, the syscalls, the exit hook,
   and the kernel's own chain elements for root counters, vertical blank and the default interrupt events. */
#include "kernel.h"

extern char __exception_stack[];
void bios_longjmp(const JmpBuf *buf, int value) __attribute__((noreturn));

static JmpBuf default_exit;
static const JmpBuf *exit_hook;
static uint32_t rcnt_clear[4];
static uint32_t irq_auto_ack[IRQ_COUNT];

static Excb *chains(void) { return (Excb *)LOW32(0x100); }
static Tcb **pcb(void) { return (Tcb **)LOW32(0x108); }

ChainElement *SysDeqIntRP(uint32_t priority, ChainElement *element) {
    ChainElement **link = &chains()[priority & 3].first;
    for (; *link; link = &(*link)->next)
        if (*link == element) {
            *link = element->next;
            return element;
        }
    return 0;
}

int SysEnqIntRP(uint32_t priority, ChainElement *element) {
    uint32_t sr = irq_off();
    SysDeqIntRP(priority, element); /* the same element twice would close the chain on itself */
    element->next = chains()[priority & 3].first;
    chains()[priority & 3].first = element;
    irq_restore(sr);
    return 0;
}

/* What follows the chains (vectors.s walks them): an exception nothing took, then the exit hook. */
void exception_finish(uint32_t cause) {
    uint32_t code = (cause >> 2) & 31;
    if (code != 0 && code != 8) {
        DeliverEvent(0xf0000010, 0x1000);
        ((void (*)(void))A_TABLE[0x40])(); /* SystemErrorUnresolvedException, or what a program put there */
    }
    bios_longjmp(exit_hook, 1);
}

/* ---- syscalls: a chain element ---- */
static int syscall_pending(void) { return (((*pcb())->cause >> 2) & 31) == 8; }

static void syscall_handler(int unused) {
    (void)unused;
    Tcb *t = *pcb();
    uint32_t number = t->reg[4];
    t->epc += 4;
    if (number == 1) {
        t->reg[2] = (t->sr & 0x404) == 0x404;
        t->sr &= ~0x404u;
    } else if (number == 2) {
        t->sr |= 0x404;
    } else if (number == 3) {
        t->reg[2] = 1;
        *pcb() = (Tcb *)t->reg[5];
    } else if (number != 0) {
        DeliverEvent(0xf0000010, 0x4000);
    }
    ReturnFromException();
}

static ChainElement syscall_element = {0, syscall_handler, syscall_pending, 0};
static void EnqueueSyscallHandler(uint32_t priority) { SysEnqIntRP(priority, &syscall_element); }

/* ---- root counters and vertical blank ---- */
static int raised(int irq) { return (I_STAT & I_MASK) >> irq & 1; }
static int timer0_pending(void) { return raised(IRQ_TMR0); }
static int timer1_pending(void) { return raised(IRQ_TMR0 + 1); }
static int timer2_pending(void) { return raised(IRQ_TMR0 + 2); }
static int vblank_pending(void) { return raised(IRQ_VBLANK); }

static void counter_interrupt(int counter, int irq) {
    DeliverEvent(0xf2000000u | counter, 2);
    if (rcnt_clear[counter]) {
        I_STAT = ~(1u << irq);
        ReturnFromException();
    }
}
static void timer0_handler(int v) { (void)v; counter_interrupt(0, IRQ_TMR0); }
static void timer1_handler(int v) { (void)v; counter_interrupt(1, IRQ_TMR0 + 1); }
static void timer2_handler(int v) { (void)v; counter_interrupt(2, IRQ_TMR0 + 2); }
static void vblank_handler(int v) { (void)v; counter_interrupt(3, IRQ_VBLANK); }

static ChainElement counter_elements[4] = {
    {0, timer0_handler, timer0_pending, 0},
    {0, timer1_handler, timer1_pending, 0},
    {0, timer2_handler, timer2_pending, 0},
    {0, vblank_handler, vblank_pending, 0},
};
static void EnqueueTimerAndVblankIrqs(uint32_t priority) {
    for (int i = 0; i < 4; i++) SysEnqIntRP(priority, &counter_elements[i]); /* each in front: vertical blank is asked first */
}

uint32_t ChangeClearRCnt(uint32_t counter, uint32_t flag) {
    if (counter > 3) return 0;
    uint32_t old = rcnt_clear[counter];
    rcnt_clear[counter] = flag;
    return old;
}

/* ---- the default interrupt events ---- */
static int any_pending(void) { return I_STAT & I_MASK & 0x7ff; }

static void default_handler(int pending) {
    static const uint8_t classes[IRQ_COUNT] = {1, 2, 3, 4, 5, 6, 6, 8, 0xb, 9, 0xa};
    for (int irq = 0; irq < IRQ_COUNT; irq++) {
        if (!(pending >> irq & 1)) continue;
        DeliverEvent(0xf0000000u | classes[irq], 0x1000);
        if (irq_auto_ack[irq]) I_STAT = ~(1u << irq);
    }
}
static ChainElement default_element = {0, default_handler, any_pending, 0};
static void InitDefInt(uint32_t priority) { SysEnqIntRP(priority, &default_element); }
static void SetIrqAutoAck(uint32_t irq, uint32_t flag) {
    if (irq < IRQ_COUNT) irq_auto_ack[irq] = flag;
}

/* ---- the exit hook ---- */
static JmpBuf *ResetEntryInt(void) {
    memset(&default_exit, 0, sizeof default_exit);
    default_exit.ra = (uint32_t)ReturnFromException;
    default_exit.sp = (uint32_t)__exception_stack - 4;
    exit_hook = &default_exit;
    return &default_exit;
}
static void HookEntryInt(const JmpBuf *buf) { exit_hook = buf; }

void default_handlers_install(void) {
    InitDefInt(3);
    EnqueueTimerAndVblankIrqs(1);
    EnqueueSyscallHandler(0);
}

void exceptions_install(void) {
    for (int i = 0; i < 4; i++) rcnt_clear[i] = 1;
    memset(irq_auto_ack, 0, sizeof irq_auto_ack);
    ResetEntryInt();
    default_handlers_install();
    setB(0x17, ReturnFromException);
    setB(0x18, ResetEntryInt);
    setB(0x19, HookEntryInt);
    setC(0x00, EnqueueTimerAndVblankIrqs);
    setC(0x01, EnqueueSyscallHandler);
    setC(0x02, SysEnqIntRP);
    setC(0x03, SysDeqIntRP);
    setC(0x06, exception_entry);
    setC(0x0a, ChangeClearRCnt);
    setC(0x0c, InitDefInt);
    setC(0x0d, SetIrqAutoAck);
}
