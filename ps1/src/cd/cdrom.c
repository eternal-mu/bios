/* SPDX-License-Identifier: MPL-2.0 */
/* The CD drive (psx-spx, "CDROM Drive"). A command the caller waits for is polled, with the drive's interrupt lines masked while it runs
   and acknowledged afterwards. A request nobody waits for is finished by cd_service from the drive's interrupt. */
#include "../../include/cd.h"
#include "../../include/hw.h"
#include "../../include/kernel.h"

#define CD0 MMIO8(0x1f801800)
#define CD1 MMIO8(0x1f801801)
#define CD2 MMIO8(0x1f801802)
#define CD3 MMIO8(0x1f801803)
#define COM_DELAY MMIO32(0x1f801020)

#define PATIENCE 0x00600000u /* polls: a few seconds, longer than any seek */
#define CD_LINES (1u << IRQ_CDROM | 1u << IRQ_DMA)

#define CMD_NOP 0x01
#define CMD_SETLOC 0x02
#define CMD_READN 0x06
#define CMD_PAUSE 0x09
#define CMD_INIT 0x0a
#define CMD_DEMUTE 0x0c
#define CMD_SETMODE 0x0e
#define CMD_SEEKL 0x15
#define CMD_TEST 0x19

#define INT_DATA 1
#define INT_DONE 2
#define INT_ACK 3
#define INT_ERROR 5

uint8_t cd_error[2]; /* status and error code of the last INT5 */

enum { IDLE, ASKING, SEEKING, READING, PAUSING };
static struct {
    uint32_t state, left, words, *to;
} request;

static void settle(void);

static uint32_t quiet(void) {
    uint32_t mask = I_MASK;
    I_MASK = mask & ~CD_LINES;
    return mask;
}

static void heard(uint32_t mask) {
    I_STAT = ~CD_LINES;
    I_MASK = mask;
}

/* The next response: its type, or 0 after a long silence. The result bytes are read and the flag acknowledged. */
static int response(uint8_t *out) {
    CD0 = 1;
    for (uint32_t n = PATIENCE; n; n--) {
        if (!(CD3 & 7)) continue;
        int type = CD3 & 7; /* read again: the flags are not synchronous with the CPU */
        uint8_t result[16] = {0};
        for (int i = 0; CD0 & 0x20; i++) {
            uint8_t b = CD1;
            if (i < 16) result[i] = b;
        }
        if (type == INT_ERROR) {
            cd_error[0] = result[0];
            cd_error[1] = result[1];
        }
        if (out)
            for (int i = 0; i < 16; i++) out[i] = result[i];
        if (type != INT_DATA) {
            CD0 = 1;
            CD3 = 0x07;
        }
        return type;
    }
    return 0;
}

/* The answer of the wanted type, stepping over sectors that were still arriving. */
static int wait_for(int wanted, uint8_t *out) {
    for (int skipped = 0; skipped < 8; skipped++) {
        int type = response(out);
        if (type != INT_DATA || wanted == INT_DATA) return type;
        CD0 = 1;
        CD3 = 0x07;
    }
    return 0;
}

static void send(uint8_t command, const uint8_t *params, int count) {
    for (uint32_t n = PATIENCE; (CD0 & 0x80) && n; n--) {}
    CD0 = 1;
    CD3 = 0x5f; /* acknowledge what is left and empty the parameter queue */
    CD0 = 0;
    for (int i = 0; i < count; i++) CD2 = params[i];
    CD1 = command;
}

static int command(uint8_t number, const uint8_t *params, int count, uint8_t *out) {
    send(number, params, count);
    return wait_for(INT_ACK, out);
}

int cd_command(uint8_t number, const uint8_t *params, int count, uint8_t *out) {
    uint32_t mask = quiet();
    settle();
    int type = command(number, params, count, out);
    if (type == INT_ACK && (number == CMD_INIT || number == CMD_PAUSE || number == CMD_SEEKL)) {
        type = wait_for(INT_DONE, 0);
        if (type == INT_DONE) type = INT_ACK;
    }
    heard(mask);
    return type;
}

int cd_status(void) {
    uint8_t result[16];
    return cd_command(CMD_NOP, 0, 0, result) == INT_ACK ? result[0] : -1;
}

/* The controller's own registers: enough to ask it things. */
void cd_reset(void) {
    request.state = IDLE;
    CD0 = 1;
    CD3 = 0x1f;
    CD2 = 0x1f; /* HINTMSK */
    CD0 = 0;
    CD3 = 0; /* HCHPCTL */
    COM_DELAY = 0x132c; /* what a program finds */
}

/* The drive itself; Init takes a while. */
void cd_init(void) {
    cd_reset();
    cd_status();
    cd_status();
    cd_command(CMD_INIT, 0, 0, 0);
    cd_command(CMD_DEMUTE, 0, 0, 0);
}

int cd_region_is_pal(void) {
    uint8_t sub = 0x22, result[17];
    result[16] = 0;
    if (cd_command(CMD_TEST, &sub, 1, result) != INT_ACK) return 0;
    for (int i = 0; i < 12; i++)
        if (result[i] == 'E' && result[i + 1] == 'u' && result[i + 2] == 'r') return 1;
    return 0;
}

static uint8_t bcd(uint32_t n) { return (uint8_t)((n / 10) << 4 | n % 10); }

static void position(uint32_t lba, uint8_t msf[3]) {
    uint32_t frame = lba + 150;
    msf[0] = bcd(frame / 4500);
    msf[1] = bcd(frame / 75 % 60);
    msf[2] = bcd(frame % 75);
}

/* One sector from the drive's buffer by DMA channel 3. */
static int transfer(uint32_t *to, uint32_t words) {
    CD0 = 0;
    CD3 = 0;
    CD3 = 0x80; /* BFRD */
    for (uint32_t n = PATIENCE; !(CD0 & 0x40); n--)
        if (!n) return 0;
    DPCR = DPCR | 0x8000;
    DMA_MADR(3) = (uint32_t)to;
    DMA_BCR(3) = 0x00010000u | words;
    DMA_CHCR(3) = 0x11000000;
    for (uint32_t n = PATIENCE; DMA_CHCR(3) & 1u << 24; n--)
        if (!n) return 0;
    CD0 = 0;
    CD3 = 0;
    return 1;
}

static uint32_t words_of(uint8_t mode) { return mode & 0x10 ? 0x918 / 4 : mode & 0x20 ? 0x924 / 4 : 2048 / 4; }

static int start_read(uint32_t lba, uint8_t mode) {
    uint8_t msf[3];
    position(lba, msf);
    return command(CMD_SETMODE, &mode, 1, 0) == INT_ACK && command(CMD_SETLOC, msf, 3, 0) == INT_ACK &&
           command(CMD_READN, 0, 0, 0) == INT_ACK;
}

static int read_once(uint32_t lba, uint32_t count, uint32_t *to, uint8_t mode) {
    uint32_t words = words_of(mode);
    if (!start_read(lba, mode)) return 0;
    int good = 1;
    for (uint32_t i = 0; i < count && good; i++, to += words) {
        good = wait_for(INT_DATA, 0) == INT_DATA && transfer(to, words);
        CD0 = 1;
        CD3 = 0x07;
    }
    if (command(CMD_PAUSE, 0, 0, 0) == INT_ACK) wait_for(INT_DONE, 0);
    return good;
}

int cd_read(uint32_t lba, uint32_t count, void *destination, uint8_t mode) {
    uint32_t mask = quiet();
    settle();
    int good = 0;
    for (int attempt = 0; attempt < 3 && !good; attempt++) good = read_once(lba, count, destination, mode);
    heard(mask);
    return good;
}

/* ---- requests nobody waits for ---- */
static void finish(int good) {
    request.state = IDLE;
    DeliverEvent(CD_CLASS, good ? CD_COMPLETE : CD_FAILED);
}

/* One response. With nothing under way it is nobody's: reading it has acknowledged it. */
static void serve(void) {
    int type = response(0);
    if (type == INT_DATA) {
        int good = request.state != READING || transfer(request.to, request.words);
        CD0 = 1;
        CD3 = 0x07;
        if (request.state != READING) return;
        request.to += request.words;
        if (good && --request.left) return;
        request.state = PAUSING; /* its second answer finishes the request */
        if (command(CMD_PAUSE, 0, 0, 0) != INT_ACK || !good) finish(0);
    } else if (request.state == ASKING && type == INT_ACK) {
        finish(1); /* a request whose first answer is all there is */
    } else if (request.state != IDLE && (type == INT_ERROR || type == INT_DONE)) {
        finish(type == INT_DONE);
    }
}

void cd_service(void) {
    for (int i = 0; i < 8; i++) {
        CD0 = 1;
        if (!(CD3 & 7)) return;
        serve();
    }
}

static void settle(void) {
    for (uint32_t n = PATIENCE; n && request.state != IDLE; n--) cd_service();
    if (request.state != IDLE) finish(0);
}

/* With interrupts off nothing else collects a first answer. */
int cd_busy(void) {
    if (request.state == ASKING && !(cop0_status() & 1)) cd_service();
    return request.state != IDLE;
}

/* The interrupt line is left as it is: the handler finds nothing where the acknowledgement was, and an answer that has come since is
   not lost. */
int cd_begin_seek(const uint8_t msf[3]) {
    if (cd_busy()) return 0;
    uint32_t mask = quiet();
    if (command(CMD_SETLOC, msf, 3, 0) == INT_ACK && command(CMD_SEEKL, 0, 0, 0) == INT_ACK)
        request.state = SEEKING;
    else
        finish(0);
    I_MASK = mask;
    return 1;
}

/* The command goes out and its answer comes by the drive's interrupt, after this has returned. */
void cd_ask(uint8_t number, const uint8_t *params, int count) {
    uint32_t mask = quiet();
    request.state = ASKING;
    send(number, params, count);
    I_MASK = mask;
}

int cd_begin_read(uint32_t lba, uint32_t count, void *destination, uint8_t mode) {
    if (cd_busy()) return 0;
    uint32_t mask = quiet();
    request.to = destination;
    request.left = count;
    request.words = words_of(mode);
    if (start_read(lba, mode))
        request.state = READING;
    else
        finish(0);
    I_MASK = mask;
    return 1;
}

/* The last sector read through here, for walking directories. */
static uint32_t cached[2048 / 4];
static uint32_t cached_lba = 0xffffffffu;

void cd_forget(void) { cached_lba = 0xffffffffu; }

const uint8_t *cd_sector(uint32_t lba) {
    if (lba != cached_lba) {
        cd_forget();
        if (!cd_read(lba, 1, cached, 0x80)) return 0;
        cached_lba = lba;
    }
    return (const uint8_t *)cached;
}
