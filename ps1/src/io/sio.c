/* SPDX-License-Identifier: MPL-2.0 */
/* The controller and memory card port, polled (psx-spx, "Serial Interfaces (SIO)"). /ACK is waited for through I_STAT bit 7, which is set
   whether or not the program has it unmasked. */
#include "../../include/hw.h"
#include "../../include/io.h"

#define JOY_DATA MMIO8(0x1f801040)
#define JOY_STAT MMIO16(0x1f801044)
#define JOY_MODE MMIO16(0x1f801048)
#define JOY_CTRL MMIO16(0x1f80104a)
#define JOY_BAUD MMIO16(0x1f80104e)

#define TX_READY 0x0001
#define RX_READY 0x0002
#define ACK_LOW 0x0080
#define CTRL_SELECT 0x1003 /* send, /CS low, interrupt on /ACK */
#define CTRL_ACKNOWLEDGE 0x0010
#define CTRL_RESET 0x0040
#define CTRL_SLOT2 0x2000

#define SHORT_WAIT 0x500   /* polls for the first /ACK: an empty port must not cost much of every frame */
#define LONG_WAIT 0x10000  /* a card takes about a millisecond after a read's address */
#define BYTE_WAIT 0x20     /* from the acknowledge to the byte being there */
#define LAST_WAIT 0x400    /* a whole byte and more, when no acknowledge follows */

static uint16_t control;
static uint32_t ack_wait;

static void pause(int n) {
    for (volatile int i = 0; i < n; i++) {}
}

static int status_becomes(uint16_t bit, uint16_t value, uint32_t polls) {
    for (uint32_t n = polls; n; n--)
        if ((JOY_STAT & bit) == value) return 1;
    return 0;
}

static void sio_select(void *ctx, int slot) {
    (void)ctx;
    JOY_CTRL = CTRL_RESET;
    JOY_MODE = 0x000d; /* 8 bits, no parity */
    JOY_BAUD = 0x0088; /* 250 kHz */
    control = (uint16_t)(CTRL_SELECT | (slot ? CTRL_SLOT2 : 0));
    JOY_CTRL = control;
    ack_wait = SHORT_WAIT;
    pause(100);
}

/* The acknowledge says the byte has gone both ways. The data register is then read whether or not the status shows a byte waiting: under the
   address byte nothing drives the line, one of the pinned cores does not keep that flag up, and an empty queue reads as the last byte or zero
   (psx-spx). A card's checksum and end byte catch a byte that did not come. */
static int sio_xfer(void *ctx, uint8_t out, int wait_ack) {
    (void)ctx;
    I_STAT = ~(1u << IRQ_PAD);
    JOY_CTRL = control | CTRL_ACKNOWLEDGE;
    if (!status_becomes(TX_READY, TX_READY, LONG_WAIT)) return -1;
    JOY_DATA = out;
    if (wait_ack) {
        uint32_t n = ack_wait;
        while (n && !(I_STAT & 1u << IRQ_PAD)) n--;
        if (!n) return -1;
        status_becomes(ACK_LOW, 0, LONG_WAIT);
        ack_wait = LONG_WAIT;
        status_becomes(RX_READY, RX_READY, BYTE_WAIT);
    } else {
        status_becomes(RX_READY, RX_READY, LAST_WAIT);
    }
    return JOY_DATA;
}

static void sio_deselect(void *ctx) {
    (void)ctx;
    JOY_CTRL = 0;
    I_STAT = ~(1u << IRQ_PAD);
    pause(100);
}

const Wire sio_wire = {sio_select, sio_xfer, sio_deselect, 0};
