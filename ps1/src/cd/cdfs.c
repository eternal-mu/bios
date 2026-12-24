/* SPDX-License-Identifier: MPL-2.0 */
/* The "cdrom" device, the CD calls and their events. */
#include "../../include/cd.h"
#include "../../include/files.h"
#include "../../include/hw.h"
#include "../../include/kernel.h"

#define SECTOR 2048u
#define STATUS_LID 0x10

static char directory[96]; /* cd's path from the root */
static IsoEntry listing;   /* the directory firstfile is in */
static uint32_t listing_cursor;
static char listing_pattern[32];
static int handed;          /* a program is running: what it asks of the drive needs interrupts */

static void report(int good) { DeliverEvent(CD_CLASS, good ? CD_COMPLETE : CD_FAILED); }

static void hang(void) {
    for (;;) __asm__ volatile("");
}

static void needs_interrupts(void) {
    if (handed && !(cop0_status() & 1)) hang();
}

/* Whether to try again for ever: the lid is open under a program. */
static int lid_open(void) {
    int status = handed ? cd_status() : 0;
    return status >= 0 && status & STATUS_LID;
}

/* The entry a path names, from the current directory unless it starts at the root. */
static int lookup(const char *path, IsoEntry *out) {
    IsoEntry from;
    cd_forget();
    if (!iso_root(cd_sector, &from)) {
        report(0);
        return 0;
    }
    int found = (*path == '\\' || !directory[0] || iso_find(cd_sector, &from, directory, &from)) && iso_find(cd_sector, &from, path, out);
    report(1); /* the disc was read, whatever was on it */
    return found;
}

static int cd_open(Fcb *f, const char *path, uint32_t mode) {
    IsoEntry entry;
    (void)mode;
    needs_interrupts();
    int found = lookup(path, &entry);
    while (!found && lid_open()) found = lookup(path, &entry);
    if (!found || entry.directory) {
        f->error = ERR_NOT_FOUND;
        return 1;
    }
    f->lba = entry.lba;
    f->size = entry.size;
    return 0;
}

static int cd_file_read(Fcb *f, void *to, int length) {
    if (!length) hang();
    if (length < 0 || ((f->position | (uint32_t)length) & (SECTOR - 1)) || f->position >= f->size) {
        f->error = ERR_ALIGNMENT;
        return -1;
    }
    /* whole sectors as asked, past the file's end too; the count given back stops at its end */
    uint32_t sector = f->lba + f->position / SECTOR, count = (uint32_t)length / SECTOR, left = f->size - f->position;
    int good = 1;
    if ((uint32_t)to & 3 || ((uint32_t)to & 0x1fffffffu) >= 0x1f000000u) { /* the DMA cannot write there */
        uint8_t *out = to;
        for (uint32_t i = 0; i < count && good; i++, out += SECTOR) {
            const uint8_t *from = cd_sector(sector + i);
            good = from != 0;
            if (good) memcpy(out, from, SECTOR);
        }
    } else {
        good = cd_read(sector, count, to, 0x80);
    }
    report(good);
    if (!good) {
        f->error = ERR_IO;
        return -1;
    }
    uint32_t got = (uint32_t)length < left ? (uint32_t)length : left;
    f->position += got;
    return (int)got;
}

static int cd_file_write(Fcb *f, const void *from, int length) {
    (void)f;
    (void)from;
    (void)length;
    return 0;
}

/* Only "\DIR" and "\" itself name a directory; another form leaves no name relative to it openable. */
static int cd_change(Fcb *f, const char *path) {
    size_t n = 0;
    (void)f;
    for (; n < sizeof directory - 1 && path[n]; n++) directory[n] = path[n];
    directory[n] = 0;
    if (n && (directory[0] != '\\' || (n > 1 && directory[n - 1] == '\\'))) {
        directory[0] = '?'; /* no disc has a directory of this name */
        directory[1] = 0;
    }
    return 1;
}

static void *cd_next(Fcb *f, void *out) {
    IsoEntry found;
    DirEntry *entry = out;
    (void)f;
    cd_forget();
    while (iso_next(cd_sector, &listing, &listing_cursor, &found)) {
        if (!iso_match(listing_pattern, found.name)) continue;
        memset(entry->name, 0, sizeof entry->name);
        for (int i = 0; i < 19 && found.name[i]; i++) entry->name[i] = found.name[i];
        entry->attribute = 0;
        entry->size = found.size;
        entry->next = 0;
        entry->lba = found.lba;
        entry->reserved = 0;
        return entry;
    }
    return 0;
}

static void *cd_first(Fcb *f, const char *pattern, void *out) {
    char path[96];
    size_t split = 0, n = 0;
    for (; pattern[n]; n++)
        if (pattern[n] == '\\') split = n + 1;
    if (split >= sizeof path) return 0;
    memcpy(path, pattern, split);
    path[split] = 0;
    if (!lookup(split ? path : "", &listing) || !listing.directory) return 0;
    listing_cursor = 0;
    for (n = 0; n < sizeof listing_pattern - 1 && pattern[split + n]; n++) listing_pattern[n] = pattern[split + n];
    listing_pattern[n] = 0;
    return cd_next(f, out);
}

/* testdevice; and erase, undelete, rename and format, which are accepted and do nothing: a driver's 0 is success. */
static int cd_test(Fcb *f, const char *path) {
    (void)f;
    (void)path;
    return 0;
}
static int cd_ioctl(Fcb *f, int command, int argument) {
    (void)f;
    (void)command;
    (void)argument;
    return 0;
}
static int cd_format(Fcb *f) {
    (void)f;
    return 0;
}
static int cd_rename(Fcb *f, const char *from, Fcb *g, const char *to) {
    (void)f;
    (void)from;
    (void)g;
    (void)to;
    return 0;
}

const Dcb cdrom_device = {.name = "cdrom", .flags = 0x14, .sector_size = SECTOR, .description = "CD drive", .open = cd_open, .read = cd_file_read,
                          .write = cd_file_write, .firstfile = cd_first, .nextfile = cd_next, .cd = cd_change, .testdevice = cd_test,
                          .ioctl = cd_ioctl, .erase = cd_test, .undelete = cd_test, .format = cd_format, .rename = cd_rename};

/* ---- the CD calls (psx-spx, "BIOS CDROM Functions") ---- */
static int CdGetLbn(const char *path) {
    IsoEntry entry;
    if (!path) return 0;
    if (!memcmp_exact(path, "cdrom:", 6)) path += 6;
    return lookup(path, &entry) && !entry.directory ? (int)entry.lba : 0;
}

static int CdReadSector(uint32_t count, uint32_t sector, void *to) {
    needs_interrupts();
    if (!count) hang();
    for (;;) {
        int good = cd_read(sector, count, to, 0x80);
        report(good);
        if (good) return (int)count;
        if (!lid_open()) return -1;
    }
}

static int CdGetStatus(void) {
    needs_interrupts();
    int status = cd_status();
    if (status >= 0) report(1);
    return status;
}

static uint32_t seek_target;

static int unbcd(uint8_t v) { return (v >> 4) * 10 + (v & 15); }

static int CdAsyncSeekL(const uint8_t *msf) {
    if (cd_busy()) return 0;
    seek_target = (uint32_t)((unbcd(msf[0]) * 60 + unbcd(msf[1])) * 75 + unbcd(msf[2]) - 150);
    return cd_begin_seek(msf);
}

static int CdAsyncGetStatus(uint8_t *to) {
    if (cd_busy()) return 0;
    int status = cd_status();
    if (status >= 0) *to = (uint8_t)status; /* the answer is there on return, its event is not */
    cd_ask(0x01, 0, 0);
    return 1;
}

static int CdAsyncReadSector(int count, void *to, uint32_t mode) {
    if (count <= 0 || !cd_begin_read(seek_target, (uint32_t)count, to, (uint8_t)mode)) return 0;
    seek_target += (uint32_t)count;
    return 1;
}

static int CdAsyncSetMode(uint32_t mode) {
    uint8_t byte = (uint8_t)mode;
    if (cd_busy()) return 0;
    cd_ask(0x0e, &byte, 1);
    return 1;
}

static void CdromGetInt5errCode(uint8_t *status, uint8_t *error) {
    *status = cd_error[0];
    *error = cd_error[1];
}

static uint32_t auto_abort[3];

static uint32_t SetCdromIrqAutoAbort(uint32_t type, uint32_t value) {
    if (type > 2) return 0;
    uint32_t old = auto_abort[type];
    auto_abort[type] = value;
    return old;
}

/* ---- the drive's place in the exception chains and its five events (psx-spx, "BIOS Event Summary", "BIOS Interrupt/Exception
   Handling") ---- */
static int drive_raised(void) { return (int)(I_STAT & I_MASK & 1u << IRQ_CDROM); }
static void drive_answered(int raised) {
    (void)raised;
    I_STAT = ~(1u << IRQ_CDROM); /* first, so that an answer arriving meanwhile raises it again */
    cd_service();
}
static int nothing_raised(void) { return 0; }

/* The second element holds the drive's place for its DMA; the transfer is polled, so it claims nothing. */
static ChainElement drive_elements[2] = {{.verifier = drive_raised, .handler = drive_answered},
                                         {.verifier = nothing_raised, .handler = drive_answered}};
static int events[5];

static void DequeueCdIntr(void) {
    SysDeqIntRP(0, &drive_elements[0]);
    SysDeqIntRP(0, &drive_elements[1]);
}

static int EnqueueCdIntr(void) {
    DequeueCdIntr(); /* never linked twice */
    SysEnqIntRP(0, &drive_elements[1]);
    SysEnqIntRP(0, &drive_elements[0]);
    return 0;
}

static void events_open(void) {
    static const uint16_t specs[] = {0x10, 0x20, 0x40, 0x80, 0x8000};
    for (int i = 0; i < 5; i++) {
        events[i] = OpenEvent(CD_CLASS, specs[i], EV_MARK, 0);
        EnableEvent((uint32_t)events[i]);
    }
}

static void events_close(void) {
    for (int i = 0; i < 5; i++) {
        if (events[i]) CloseEvent((uint32_t)events[i]);
        events[i] = 0;
    }
}

/* SetConf has built the event table and the chains anew. */
void cd_after_setconf(void) {
    events_open();
    EnqueueCdIntr();
    handed = 1;
}

/* _96_init: does not return while the lid is open. */
static int cd_setup(void) {
    EnterCriticalSection();
    do cd_init();
    while (cd_status() & STATUS_LID);
    events_close();
    events_open();
    EnqueueCdIntr();
    I_MASK |= 1u << IRQ_CDROM;
    ExitCriticalSection();
    return 1;
}

static void cd_remove(void) { /* returns with interrupts off */
    EnterCriticalSection();
    events_close();
    DequeueCdIntr();
}

static int drive_only(void) {
    cd_init();
    return 0;
}

static int internal_only(void) { return 0; }

void cdfs_install(void) {
    directory[0] = 0;
    handed = 0;
    auto_abort[0] = auto_abort[1] = 1;
    auto_abort[2] = 4;
    setA(0x54, cd_setup);
    setA(0x56, cd_remove);
    setA(0x71, cd_setup);
    setA(0x72, cd_remove);
    setA(0x78, CdAsyncSeekL);
    setA(0x7c, CdAsyncGetStatus);
    setA(0x7e, CdAsyncReadSector);
    setA(0x81, CdAsyncSetMode);
    for (int number = 0x90; number <= 0x93; number++) setA(number, internal_only);
    setA(0x94, CdromGetInt5errCode);
    setA(0x95, drive_only);
    setA(0x9e, SetCdromIrqAutoAbort);
    setA(0xa2, EnqueueCdIntr);
    setA(0xa3, DequeueCdIntr);
    setA(0xa4, CdGetLbn);
    setA(0xa5, CdReadSector);
    setA(0xa6, CdGetStatus);
}
