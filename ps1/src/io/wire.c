/* SPDX-License-Identifier: MPL-2.0 */
/* What goes over the serial port (psx-spx, "Controller Communication Sequence", "Memory Card Read/Write Commands"). */
#include "../../include/io.h"

#define ADDRESS_PAD 0x01
#define ADDRESS_CARD 0x81
#define FLAG_NEW 0x08

void wire_pad(const Wire *w, int slot, uint8_t *buffer, const uint8_t *output, const PadFilter filter[2]) {
    uint8_t data[PAD_BYTES - 2];
    int ident = -1, count = 0, good = 0;
    w->select(w->ctx, slot);
    if (w->xfer(w->ctx, ADDRESS_PAD, 1) >= 0 && (ident = w->xfer(w->ctx, 0x42, 1)) >= 0 && w->xfer(w->ctx, 0, 1) == 0x5a) {
        count = ((ident & 15) ? (ident & 15) : 16) * 2;
        good = 1;
        for (int i = 0; i < count && good; i++) {
            /* byte i here is byte i + 3 of the exchange and byte i + 1 of the output buffer */
            uint8_t out = output ? filter[i & 1](output[i + 1], output[0] ? 0xffffffffu : 0) : 0;
            int b = w->xfer(w->ctx, out, i + 1 < count); /* the last byte is not acknowledged */
            if (b < 0) good = 0;
            data[i] = (uint8_t)b;
        }
    }
    w->deselect(w->ctx);
    if (!good) {
        buffer[0] = 0xff;
        return;
    }
    for (int i = 0; i < count; i++) buffer[2 + i] = data[i];
    buffer[1] = (uint8_t)ident;
    buffer[0] = 0;
}

uint32_t pad_buttons(const uint8_t *b) {
    if (b[0] || (b[1] != 0x41 && b[1] != 0x23)) return 0xffff;
    uint32_t held = (uint32_t)b[2] << 8 | b[3];
    if (b[1] == 0x41) return held;
    held |= 0x07c7; /* a twist pad: its I and II buttons are analog (bytes 5 and 6) */
    if (b[5] > 0x10) held &= ~0x40u;
    if (b[6] > 0x10) held &= ~0x80u;
    return held;
}

/* The address, the command and the flag; then the two ID bytes. Leaves the card selected. */
static int card_begin(const Wire *w, int port, uint8_t command, int allow_new, int *was_new) {
    *was_new = 0;
    w->select(w->ctx, port >> 4 & 1);
    if (w->xfer(w->ctx, (uint8_t)(ADDRESS_CARD + (port & 3)), 1) < 0) return CARD_ABSENT;
    int flag = w->xfer(w->ctx, command, 1);
    if (flag < 0) return CARD_ABSENT;
    *was_new = (flag & FLAG_NEW) != 0;
    if (*was_new && !allow_new) return CARD_NEW;
    int first = w->xfer(w->ctx, 0, 1), second = w->xfer(w->ctx, 0, 1);
    return first == 0x5a && second == 0x5d ? CARD_OK : CARD_FAILED;
}

static int end(const Wire *w, int result) {
    w->deselect(w->ctx);
    return result;
}

int wire_card_probe(const Wire *w, int port, int *was_new) { return end(w, card_begin(w, port, 0x52, 1, was_new)); }

/* A byte that must be acknowledged; one that is not marks the whole transfer bad. */
static uint8_t swap(const Wire *w, uint8_t out, int *good) {
    int in = w->xfer(w->ctx, out, 1);
    if (in < 0) *good = 0;
    return (uint8_t)in;
}

int wire_card_read(const Wire *w, int port, uint32_t sector, uint8_t *to, int allow_new, int *was_new) {
    int result = card_begin(w, port, 0x52, allow_new, was_new), good = 1;
    if (result != CARD_OK) return end(w, result);
    uint8_t msb = (uint8_t)(sector >> 8), lsb = (uint8_t)sector, sum = (uint8_t)(msb ^ lsb);
    swap(w, msb, &good);
    swap(w, lsb, &good);
    good &= swap(w, 0, &good) == 0x5c;
    good &= swap(w, 0, &good) == 0x5d;
    good &= swap(w, 0, &good) == msb;
    good &= swap(w, 0, &good) == lsb;
    for (int i = 0; i < CARD_SECTOR && good; i++) sum ^= to[i] = swap(w, 0, &good);
    if (good) good = swap(w, 0, &good) == sum;
    if (good) good = w->xfer(w->ctx, 0, 0) == 0x47;
    return end(w, good ? CARD_OK : CARD_FAILED);
}

int wire_card_write(const Wire *w, int port, uint32_t sector, const uint8_t *from, int allow_new, int *was_new) {
    int result = card_begin(w, port, 0x57, allow_new, was_new), good = 1;
    if (result != CARD_OK) return end(w, result);
    uint8_t msb = (uint8_t)(sector >> 8), lsb = (uint8_t)sector, sum = (uint8_t)(msb ^ lsb);
    swap(w, msb, &good);
    swap(w, lsb, &good);
    for (int i = 0; i < CARD_SECTOR && good; i++) {
        sum ^= from[i];
        swap(w, from[i], &good);
    }
    if (good) swap(w, sum, &good);
    if (good) good = swap(w, 0, &good) == 0x5c;
    if (good) good = swap(w, 0, &good) == 0x5d;
    if (good) good = w->xfer(w->ctx, 0, 0) == 0x47;
    return end(w, good ? CARD_OK : CARD_FAILED);
}
