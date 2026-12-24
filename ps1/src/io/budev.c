/* SPDX-License-Identifier: MPL-2.0 */
/* The "bu" device: files on the memory cards (psx-spx, "BIOS File Functions", "BIOS Memory Card Functions"). */
#include "../../include/kernel.h"
#include "card.h"

#define OPEN_NEW 0x200u
#define OPEN_ASYNC 0x8000u
#define BLOCK_SECTORS 64

static uint32_t find_mode;
static char pattern[BU_NAME + 2];
static int cursor;

static int ready(Fcb *f) {
    f->error = (uint32_t)card_refresh((int)f->port);
    return !f->error;
}

/* open and firstfile: the two calls that _card_auto formats an unformatted card for. */
static int ready_to_list(Fcb *f) {
    f->error = (uint32_t)card_refresh_formatting((int)f->port);
    return !f->error;
}

static int done(Fcb *f, int error) {
    f->error = (uint32_t)error;
    return !error;
}

static int bu_open(Fcb *f, const char *path, uint32_t mode) {
    int slot = SLOT(f->port), entry = -1;
    BuCard *card = &card_directory[slot];
    if (!ready_to_list(f)) return 1;
    if (!(mode & OPEN_NEW)) card_sector_event((int)f->port, CARD_OK); /* reported as one sector, though none moves */
    if (mode & OPEN_NEW) {
        Media media = card_media((int)f->port);
        if (!done(f, bu_create(card, &media, path, mode >> 16, &entry))) return 1;
        card_done_event((int)f->port);
    } else {
        entry = bu_find(card, path, 0);
        if (entry < 0) return !done(f, ERR_NOT_FOUND);
    }
    f->lba = (uint32_t)entry;
    f->size = card->entry[entry].size;
    f->device_flags = card_generation[slot];
    return 0;
}

static int refused(Fcb *f, int error) {
    f->error = (uint32_t)error;
    return -1;
}

/* Reads and writes: whole sectors from a sector boundary, never past the file's end. A synchronous call of a length that is no multiple of 80h
   moves the whole sectors in it and returns 0; with none to move a write does nothing at all. A write reports once more than it has sectors.
   A handle opened with bit 15 gets 0 at once and its answer by event, and takes no such write of 80h bytes or more. */
static int transfer(Fcb *f, uint8_t *buffer, int length, int writing) {
    int slot = SLOT(f->port), later = (f->mode & OPEN_ASYNC) != 0;
    if (later && card_busy(slot)) return refused(f, ERR_IO);
    card_drain(slot);
    int ragged = length & (CARD_SECTOR - 1);
    if (length < 0 || (f->position & (CARD_SECTOR - 1)) || (writing && ragged && later && length >= CARD_SECTOR) ||
        (length && f->position >= f->size))
        return refused(f, ERR_ALIGNMENT);
    if (!later) {
        if (!ready(f)) return -1;
        if (f->device_flags != card_generation[slot]) return refused(f, ERR_IO); /* another card than the one it was opened on */
    }
    uint32_t bytes = (uint32_t)length;
    if (bytes > f->size - f->position) bytes = f->size - f->position;
    bytes &= ~(uint32_t)(CARD_SECTOR - 1);
    if (later) {
        card_queue_file(f, buffer, bytes / CARD_SECTOR, writing);
        return 0;
    }
    for (uint32_t at = 0; at < bytes; at += CARD_SECTOR, f->position += CARD_SECTOR) {
        int32_t sector = bu_sector(&card_directory[slot], (int)f->lba, f->position / CARD_SECTOR);
        int result = sector < 0 ? CARD_FAILED : card_transfer((int)f->port, (uint32_t)sector, buffer + at, writing, 0);
        card_sector_event((int)f->port, result);
        if (result != CARD_OK) return refused(f, ERR_IO);
    }
    if (writing && bytes) {
        card_sector_event((int)f->port, CARD_OK);
        card_done_event((int)f->port);
    }
    return ragged ? 0 : (int)bytes;
}

static int bu_read(Fcb *f, void *to, int length) { return transfer(f, to, length, 0); }
static int bu_write(Fcb *f, const void *from, int length) { return transfer(f, (uint8_t *)from, length, 1); }

static int bu_close(Fcb *f) {
    card_drain(SLOT(f->port));
    return 0;
}

/* erase, undelete and rename answer with F4000001h,4 once they have done it. */
static int changed(Fcb *f, int error) {
    if (!error) card_done_event((int)f->port);
    return !done(f, error); /* a driver's 0 is success */
}

static int changing(Fcb *f, const char *name, int (*call)(BuCard *, const Media *, const char *)) {
    if (!ready(f)) return 1;
    Media media = card_media((int)f->port);
    return changed(f, call(&card_directory[SLOT(f->port)], &media, name));
}
static int bu_dev_erase(Fcb *f, const char *path) { return changing(f, path, bu_erase); }
static int bu_dev_undelete(Fcb *f, const char *path) { return changing(f, path, bu_undelete); }

static int bu_dev_rename(Fcb *f, const char *from, Fcb *g, const char *to) {
    if (g->port != f->port) return !done(f, ERR_OTHER_DEVICE);
    if (!ready(f)) return 1;
    Media media = card_media((int)f->port);
    return changed(f, bu_rename(&card_directory[SLOT(f->port)], &media, from, to));
}

static int bu_dev_format(Fcb *f) { return !done(f, card_format((int)f->port)); }

/* The attribute is the block's state without its place in the file (50h, A0h); the first sector is the block's first. */
static void *bu_nextfile(Fcb *f, void *out) {
    const BuCard *card = &card_directory[SLOT(f->port)];
    DirEntry *entry = out;
    if (!card->loaded) return 0;
    int i = bu_next(card, pattern, (int)find_mode, &cursor);
    if (i < 0) return 0;
    size_t k = 0;
    for (; k < sizeof entry->name; k++) {
        entry->name[k] = card->entry[i].name[k];
        if (!entry->name[k]) break;
    }
    /* A 20 character name fills the field: its NUL is the attribute's first byte, and it wins */
    entry->attribute = k < sizeof entry->name ? card->entry[i].state & 0xf0 : 0;
    entry->size = card->entry[i].size;
    entry->lba = (uint32_t)(i + 1) * BLOCK_SECTORS; /* the words around it are the program's */
    return entry;
}

static void *bu_firstfile(Fcb *f, const char *name, void *out) {
    size_t n = 0;
    if (!ready_to_list(f)) return 0;
    card_sector_event((int)f->port, CARD_OK); /* as open of a file that is there */
    for (; n < sizeof pattern - 1 && name[n]; n++) pattern[n] = name[n];
    pattern[n] = 0;
    cursor = 0;
    return bu_nextfile(f, out);
}

static int bu_testdevice(Fcb *f, const char *path) {
    (void)f;
    (void)path;
    return 1;
}

static const Dcb bu_device = {.name = "bu", .flags = 0x14, .sector_size = CARD_SECTOR, .description = "memory card", .open = bu_open,
                              .close = bu_close, .read = bu_read, .write = bu_write, .erase = bu_dev_erase, .undelete = bu_dev_undelete,
                              .firstfile = bu_firstfile, .nextfile = bu_nextfile, .format = bu_dev_format, .rename = bu_dev_rename,
                              .testdevice = bu_testdevice};

void card_add_device(void) { ((int (*)(const Dcb *))kernel_b_table[0x47])(&bu_device); }

/* A(6Fh): psx-spx gives only "[r4+18h]=0", the file block's error word. */
static void clear_error(Fcb *f) { f->error = 0; }

static int _bu_init(void) {
    card_auto_reset();
    find_mode = 0;
    for (int port = 0; port <= 0x10; port += 0x10) {
        card_directory[SLOT(port)].loaded = 0;
        card_refresh(port);
    }
    return 0;
}

static void set_card_find_mode(uint32_t mode) { find_mode = mode; }
static uint32_t get_card_find_mode(void) { return find_mode; }

void bu_install(void) {
    setA(0x65, bu_device.open); /* psx-spx's dev_card entries: the device's own functions */
    setA(0x66, bu_device.read);
    setA(0x67, bu_device.write);
    setA(0x68, bu_device.close);
    setA(0x69, bu_device.firstfile);
    setA(0x6a, bu_device.nextfile);
    setA(0x6b, bu_device.erase);
    setA(0x6c, bu_device.undelete);
    setA(0x6d, bu_device.format);
    setA(0x6e, bu_device.rename);
    setA(0x6f, clear_error);
    setA(0x55, _bu_init);
    setA(0x70, _bu_init);
    setC(0x1a, set_card_find_mode);
    setC(0x1d, get_card_find_mode);
    ((void (*)(void))A_TABLE[0x97])(); /* AddMemCardDevice: the files layer is up by now */
}
