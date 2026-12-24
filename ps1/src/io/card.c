/* SPDX-License-Identifier: MPL-2.0 */
/* Memory card sectors, the calls on them and their events (psx-spx, "BIOS Memory Card Functions", "BIOS Event Summary"). Asynchronous work
   moves one sector a vertical blank, the slots in turn. A card that answers with its "changed" flag is never written from a directory
   read before the change.

   A formatted card with the flag up is read so: its header first; then the documented write test (sector 3Fh, a copy of the header), which
   clears the flag; then the header and directory again with the flag as a guard. An unformatted card is not written. */
#include "../../include/kernel.h"
#include "card.h"

#define HARDWARE 0xf0000011u
#define SOFTWARE 0xf4000001u
#define DONE 0x0004u
#define TIMEOUT 0x0100u
#define CHANGED 0x2000u
#define FAILED 0x8000u

#define NOT_FORMATTED 4 /* beside the CARD_ codes */
#define TEST_SECTOR 63
#define LAST_SECTOR 0x400 /* accepted, as documented, though no card has it */

#define READY 0x01
#define BUSY_READ 0x02
#define BUSY_WRITE 0x04
#define BUSY_INFO 0x08
#define TIMED_OUT 0x11
#define BROKEN 0x21

enum { IDLE, RAW_READ, RAW_WRITE, INFO, LOAD, FILE_READ, FILE_WRITE };

typedef struct {
    volatile int kind; /* the vertical blank changes it under a waiting program */
    int port, allow_new;
    uint32_t sector, step, count;
    uint8_t *buffer;
    Fcb *file;
} Job;

BuCard card_directory[2];
uint32_t card_generation[2];

static Job jobs[2];
static volatile uint8_t status[2];
static int running, new_allowed, auto_format;
static uint32_t turn, channel;

static void forget(int slot) {
    card_directory[slot].loaded = 0;
    card_generation[slot]++;
}

int card_transfer(int port, uint32_t sector, uint8_t *data, int writing, int allow_new) {
    int result = CARD_FAILED, was_new = 0;
    for (int attempt = 0; attempt < 3 && result == CARD_FAILED; attempt++) {
        uint32_t sr = irq_off();
        result = writing ? wire_card_write(&sio_wire, port, sector, data, allow_new, &was_new)
                         : wire_card_read(&sio_wire, port, sector, data, allow_new, &was_new);
        irq_restore(sr);
        if (was_new) forget(SLOT(port));
    }
    return result;
}

static int probe(int port, int *was_new) {
    uint32_t sr = irq_off();
    int result = wire_card_probe(&sio_wire, port, was_new);
    irq_restore(sr);
    if (result == CARD_ABSENT || *was_new) forget(SLOT(port));
    return result;
}

/* ---- the directory ---- */
static struct {
    int port, allow_new, quiet;
} media_state[2];

static uint32_t media_read(void *ctx, uint32_t sector, uint8_t *to) {
    int slot = (int)(uintptr_t)ctx;
    int result = card_transfer(media_state[slot].port, sector, to, 0, 0);
    card_sector_event(media_state[slot].port, result);
    return (uint32_t)result;
}
static uint32_t media_write(void *ctx, uint32_t sector, const uint8_t *from) {
    int slot = (int)(uintptr_t)ctx;
    int result = card_transfer(media_state[slot].port, sector, (uint8_t *)from, 1, media_state[slot].allow_new);
    if (result == CARD_OK) media_state[slot].allow_new = 0;
    if (!media_state[slot].quiet) card_sector_event(media_state[slot].port, result);
    return (uint32_t)result;
}

Media card_media(int port) {
    int slot = SLOT(port);
    media_state[slot].port = port;
    media_state[slot].allow_new = 0;
    media_state[slot].quiet = 0;
    Media media = {media_read, media_write, (void *)(uintptr_t)slot};
    return media;
}

/* The header of a formatted card, and the flag down. */
static int prepare(int port) {
    uint8_t header[CARD_SECTOR];
    int was_new;
    int result = probe(port, &was_new);
    if (result != CARD_OK) return result;
    result = card_transfer(port, 0, header, 0, 1);
    card_sector_event(port, result);
    if (result != CARD_OK) return result;
    if (header[0] != 'M' || header[1] != 'C') return NOT_FORMATTED;
    if (!was_new) return CARD_OK;
    result = card_transfer(port, TEST_SECTOR, header, 1, 1);
    card_sector_event(port, result);
    return result;
}

/* A format reports the header, directory and broken sector frames, whatever else it writes. With no card all of them fail, and the call still
   counts as done, which programs expect. */
int card_format(int port) {
    int was_new, slot = SLOT(port);
    card_drain(slot);
    int result = probe(port, &was_new);
    if (result == CARD_FAILED) return ERR_IO;
    if (result == CARD_OK) {
        forget(slot);
        Media media = card_media(port);
        media_state[slot].allow_new = 1; /* the program asked: a card not yet written since it went in may be formatted */
        media_state[slot].quiet = 1;
        int error = bu_format(&card_directory[slot], &media);
        if (error) return error;
    }
    for (int n = 0; n < BU_FRAMES; n++) card_sector_event(port, result);
    return 0;
}

static int refresh(int port, int may_format) {
    int was_new, slot = SLOT(port);
    card_drain(slot);
    if (probe(port, &was_new) != CARD_OK) return ERR_IO;
    if (card_directory[slot].loaded) return 0;
    int result = prepare(port);
    if (result == NOT_FORMATTED && may_format && auto_format) return card_format(port);
    if (result != CARD_OK) return ERR_IO;
    Media media = card_media(port);
    return bu_load(&card_directory[slot], &media) ? ERR_IO : 0;
}

int card_refresh(int port) { return refresh(port, 0); }
int card_refresh_formatting(int port) { return refresh(port, 1); }

/* ---- the asynchronous work ---- */
static void undeliver(uint32_t cls) {
    UnDeliverEvent(cls, DONE);
    UnDeliverEvent(cls, TIMEOUT);
    UnDeliverEvent(cls, CHANGED);
    UnDeliverEvent(cls, FAILED);
}

static uint32_t spec_of(int result) {
    return result == CARD_OK ? DONE : result == CARD_ABSENT ? TIMEOUT : result == CARD_NEW || result == NOT_FORMATTED ? CHANGED : FAILED;
}

/* _card_chan names the port of the command whose event is going out. */
static void announce(int port, uint32_t cls, uint32_t spec) {
    channel = (uint32_t)port;
    DeliverEvent(cls, spec);
}

void card_sector_event(int port, int result) { announce(port, HARDWARE, spec_of(result)); }
void card_done_event(int port) { announce(port, SOFTWARE, DONE); }

/* The slot is free before the events go out, so that a callback can start the next piece of work. A changed card counts as ready. */
static void release(int slot, int result) {
    jobs[slot].kind = IDLE;
    status[slot] = result == CARD_ABSENT ? TIMED_OUT : result == CARD_FAILED ? BROKEN : READY;
}

/* _card_info, _card_load and a file transfer that failed: the same answer on both classes. */
static void finish_both(int slot, int result) {
    int port = jobs[slot].port;
    release(slot, result);
    announce(port, SOFTWARE, spec_of(result));
    announce(port, HARDWARE, spec_of(result));
}

static void raw_step(int slot) {
    Job *job = &jobs[slot];
    int writing = job->kind == RAW_WRITE, port = job->port;
    if (writing && job->sector < TEST_SECTOR) card_directory[slot].loaded = 0; /* from 3Fh on there is no directory */
    /* sector 400h is taken but never sent: a card that ignored the high bits would overwrite its header */
    int result = job->sector >= LAST_SECTOR ? CARD_FAILED : card_transfer(port, job->sector, job->buffer, writing, job->allow_new);
    release(slot, result);
    card_sector_event(port, result);
}

static void info_step(int slot) {
    int was_new, result = probe(jobs[slot].port, &was_new);
    finish_both(slot, result == CARD_OK && was_new ? CARD_NEW : result);
}

/* The flag first, then the header, directory and broken sector list, a frame a turn. A card with the flag up is left as it is. */
static void load_step(int slot) {
    Job *job = &jobs[slot];
    int port = job->port;
    if (!job->step) {
        int was_new, result = probe(port, &was_new);
        if (result == CARD_OK && was_new) result = CARD_NEW;
        if (result != CARD_OK) {
            finish_both(slot, result);
            return;
        }
        job->step = 1;
        return;
    }
    uint8_t frame[CARD_SECTOR];
    uint32_t number = job->step - 1;
    int result = card_transfer(port, number, frame, 0, 0);
    if (result != CARD_OK) {
        finish_both(slot, result);
        return;
    }
    int formatted = !bu_take(&card_directory[slot], number, frame);
    if (formatted && number < BU_FRAMES - 1) {
        job->step++;
        card_sector_event(port, CARD_OK);
        return;
    }
    release(slot, CARD_OK); /* the answer goes out before the last sector's own event */
    announce(port, SOFTWARE, spec_of(formatted ? CARD_OK : NOT_FORMATTED));
    card_sector_event(port, CARD_OK);
}

/* Whether the file's card is still the one in the slot. */
static int file_card(const Fcb *file) {
    int was_new, result = probe((int)file->port, &was_new);
    if (result != CARD_OK) return result;
    return was_new || file->device_flags != card_generation[SLOT(file->port)] ? CARD_NEW : CARD_OK;
}

/* A read leaves the position on its last sector, a write past it. */
static void file_step(int slot) {
    Job *job = &jobs[slot];
    Fcb *file = job->file;
    int writing = job->kind == FILE_WRITE, port = job->port;
    int result = file_card(file);
    if (result == CARD_OK) {
        int32_t sector = card_directory[slot].loaded ? bu_sector(&card_directory[slot], (int)file->lba, file->position / CARD_SECTOR) : -1;
        result = sector < 0 ? CARD_FAILED : card_transfer(port, (uint32_t)sector, job->buffer, writing, 0);
    }
    if (result != CARD_OK) {
        file->error = ERR_IO;
        finish_both(slot, result);
        return;
    }
    job->buffer += CARD_SECTOR;
    int last = !--job->count;
    if (!last || writing) file->position += CARD_SECTOR;
    if (!last) {
        card_sector_event(port, CARD_OK);
        return;
    }
    uint32_t handle = file->number;
    release(slot, CARD_OK);
    card_sector_event(port, CARD_OK);
    if (writing) card_sector_event(port, CARD_OK); /* a write reports once more than it has sectors */
    card_done_event(port);
    announce(port, handle, DONE);
}

static void step(int slot) {
    switch (jobs[slot].kind) {
    case RAW_READ:
    case RAW_WRITE: raw_step(slot); break;
    case INFO: info_step(slot); break;
    case LOAD: load_step(slot); break;
    case FILE_READ:
    case FILE_WRITE: file_step(slot); break;
    default: break;
    }
}

void card_vblank(void) {
    if (!running) return;
    step((int)(turn++ & 1));
}

int card_busy(int slot) { return jobs[slot].kind != IDLE; }

void card_drain(int slot) {
    while (jobs[slot].kind != IDLE) {
        uint32_t sr = irq_off(); /* or the vertical blank would take the same step */
        step(slot);
        irq_restore(sr);
    }
}

static int start(int kind, int port, uint32_t sector, void *buffer, int busy, int allow_new) {
    int slot = SLOT(port);
    if ((uint32_t)port > 0x13 || jobs[slot].kind != IDLE) return 0;
    uint32_t sr = irq_off();
    jobs[slot] = (Job){.kind = kind, .port = port, .sector = sector, .buffer = buffer, .allow_new = allow_new};
    status[slot] = (uint8_t)busy;
    undeliver(HARDWARE);
    if (kind != RAW_READ && kind != RAW_WRITE) undeliver(SOFTWARE);
    irq_restore(sr);
    return 1;
}

void card_queue_file(Fcb *file, void *buffer, uint32_t sectors, int writing) {
    int slot = SLOT(file->port);
    card_drain(slot);
    undeliver(file->number);
    if (!sectors) {
        card_done_event((int)file->port);
        return;
    }
    start(writing ? FILE_WRITE : FILE_READ, (int)file->port, 0, buffer, writing ? BUSY_WRITE : BUSY_READ, 0);
    jobs[slot].file = file;
    jobs[slot].count = sectors;
}

/* ---- the calls ---- */
static int raw(int kind, int port, uint32_t sector, void *buffer) {
    if (sector > LAST_SECTOR || !start(kind, port, sector, buffer, kind == RAW_READ ? BUSY_READ : BUSY_WRITE, new_allowed)) return 0;
    new_allowed = 0;
    return 1;
}
static int _card_read(int port, uint32_t sector, void *to) { return raw(RAW_READ, port, sector, to); }
static int _card_write(int port, uint32_t sector, void *from) { return raw(RAW_WRITE, port, sector, from); }
static void _new_card(void) { new_allowed = 1; }
static int _card_info(int port) { return start(INFO, port, 0, 0, BUSY_INFO, 0); }
static int _card_load(int port) { return start(LOAD, port, 0, 0, BUSY_READ, 0); }

/* Sector 3Fh is the documented write test sector: nothing is kept there. A request like any sector write, of a header frame ("MC", zeros,
   the checksum), and one that a card still flagged new takes. */
static int card_write_test(int port) {
    static uint8_t frame[CARD_SECTOR] = {'M', 'C', [CARD_SECTOR - 1] = 'M' ^ 'C'};
    return start(RAW_WRITE, port, TEST_SECTOR, frame, BUSY_WRITE, 1);
}

static int _card_status(int slot) { return status[slot & 1]; }

static int _card_wait(int slot) {
    slot &= 1;
    while (jobs[slot].kind != IDLE)
        if (!(cop0_status() & 1)) card_drain(slot); /* no vertical blank can do it */
    return status[slot];
}

static uint32_t _card_chan(void) { return channel; }

static int _card_info_subfunc(int port) {
    _card_info(port);
    return 1;
}

static int _card_auto(int flag) {
    int old = auto_format;
    auto_format = flag;
    return old;
}
void card_auto_reset(void) { auto_format = 0; }

static void quiet_slots(void) {
    for (int slot = 0; slot < 2; slot++) {
        jobs[slot].kind = IDLE;
        status[slot] = READY;
    }
}

static int InitCARD2(int pad_enable) {
    static int initialised; /* 0 the first time after hand-off */
    int before = initialised;
    initialised = 1;
    running = 0;
    new_allowed = 0;
    quiet_slots();
    pad_set_enabled(pad_enable);
    /* the slot whole, whatever it held: the two words that name X, for a program that took them out, and a no-op where a program's own jump may be */
    uint32_t sr = irq_off();
    exception_card_slot[0] = card_slot_template[0];
    exception_card_slot[1] = card_slot_template[1];
    exception_card_slot[2] = 0;
    irq_restore(sr);
    FlushCache();
    return before;
}
static int StartCARD2(void) {
    running = 1;
    pad_card_start();
    return 1;
}
/* The element it takes off is the pads' too. */
static int StopCARD2(void) {
    running = 0;
    quiet_slots();
    pad_card_stop();
    return 1;
}

void card_install(void) {
    quiet_slots();
    setB(0x4a, InitCARD2);
    setB(0x4b, StartCARD2);
    setB(0x4c, StopCARD2);
    setB(0x4d, _card_info_subfunc);
    setB(0x4e, _card_write);
    setB(0x4f, _card_read);
    setB(0x50, _new_card);
    setB(0x58, _card_chan);
    setB(0x5c, _card_status);
    setB(0x5d, _card_wait);
    setA(0xab, _card_info);
    setA(0xac, _card_load);
    setA(0xad, _card_auto);
    setA(0xaf, card_write_test);
}
