/* SPDX-License-Identifier: MPL-2.0 */
/* Events (psx-spx, "BIOS Event Functions"). Handles are F1000000h plus the block's number. */
#include "kernel.h"

static Evcb *blocks(void) { return (Evcb *)LOW32(0x120); }
static uint32_t block_count(void) { return LOW32(0x124) / sizeof(Evcb); }

static Evcb *block_of(uint32_t event) {
    uint32_t i = event & 0xffff;
    return i < block_count() ? &blocks()[i] : 0;
}

static int get_free_EvCB_slot(void) {
    for (uint32_t i = 0; i < block_count(); i++)
        if (blocks()[i].status == EV_FREE) return (int)i;
    return -1;
}

int OpenEvent(uint32_t cls, uint32_t spec, uint32_t mode, void (*func)(void)) {
    int i = get_free_EvCB_slot();
    if (i < 0) return -1;
    Evcb *e = &blocks()[i];
    e->cls = cls;
    e->spec = spec;
    e->mode = mode;
    e->func = func;
    e->status = EV_DISABLED;
    return (int)(0xf1000000u | (uint32_t)i);
}

static int set_status(uint32_t event, uint32_t status) {
    Evcb *e = block_of(event);
    if (e && e->status != EV_FREE) e->status = status;
    return 1;
}
int CloseEvent(uint32_t event) { return set_status(event, EV_FREE); }
int EnableEvent(uint32_t event) { return set_status(event, EV_BUSY); }
static int DisableEvent(uint32_t event) { return set_status(event, EV_DISABLED); }

static int TestEvent(uint32_t event) {
    Evcb *e = block_of(event);
    if (!e || e->status != EV_READY) return 0;
    e->status = EV_BUSY;
    return 1;
}

static int WaitEvent(uint32_t event) {
    volatile Evcb *e = block_of(event);
    if (!e) return 0;
    while (e->status == EV_BUSY) {}
    if (e->status != EV_READY) return 0;
    e->status = EV_BUSY;
    return 1;
}

void DeliverEvent(uint32_t cls, uint32_t spec) {
    Evcb *e = blocks();
    for (uint32_t n = block_count(); n; n--, e++) {
        if (e->status != EV_BUSY || e->cls != cls || e->spec != spec) continue;
        if (e->mode == EV_MARK)
            e->status = EV_READY;
        else if (e->mode == EV_CALLBACK && e->func)
            e->func();
    }
}

void UnDeliverEvent(uint32_t cls, uint32_t spec) {
    Evcb *e = blocks();
    for (uint32_t n = block_count(); n; n--, e++)
        if (e->status == EV_READY && e->mode == EV_MARK && e->cls == cls && e->spec == spec) e->status = EV_BUSY;
}

void events_install(void) {
    setB(0x07, DeliverEvent);
    setB(0x08, OpenEvent);
    setB(0x09, CloseEvent);
    setB(0x0a, WaitEvent);
    setB(0x0b, TestEvent);
    setB(0x0c, EnableEvent);
    setB(0x0d, DisableEvent);
    setB(0x20, UnDeliverEvent);
    setC(0x04, get_free_EvCB_slot);
}
