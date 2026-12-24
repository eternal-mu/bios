/* SPDX-License-Identifier: MPL-2.0 */
/* Names on an ISO 9660 disc (psx-spx, "CDROM File and Directory Descriptors"). The sector buffer is reused by every call, so nothing here
   holds on to a sector. */
#include "../../include/cd.h"

#define SECTOR 2048u
#define DESCRIPTOR 16u

static uint32_t word_at(const uint8_t *p) { return p[0] | p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24; }

static void entry_from(const uint8_t *record, IsoEntry *out) {
    uint32_t length = record[32], n = 0;
    out->lba = word_at(record + 2);
    out->size = word_at(record + 10);
    out->directory = record[25] >> 1 & 1;
    for (; n < length && n < sizeof out->name - 1; n++) out->name[n] = (char)record[33 + n];
    out->name[n] = 0;
}

int iso_root(SectorReader read, IsoEntry *out) {
    const uint8_t *sector = read(DESCRIPTOR);
    if (!sector || sector[0] != 1 || sector[1] != 'C' || sector[2] != 'D' || sector[3] != '0' || sector[4] != '0' || sector[5] != '1') return 0;
    entry_from(sector + 156, out);
    return out->directory;
}

/* The record at *cursor (a byte offset into the directory), past the one that stands for the directory itself; the parent's is the
   single byte 01h. */
int iso_next(SectorReader read, const IsoEntry *directory, uint32_t *cursor, IsoEntry *out) {
    while (*cursor < directory->size) {
        const uint8_t *sector = read(directory->lba + *cursor / SECTOR);
        if (!sector) return 0;
        const uint8_t *record = sector + *cursor % SECTOR;
        uint32_t length = record[0];
        if (!length || *cursor % SECTOR + length > SECTOR) { /* records do not cross sectors */
            *cursor = (*cursor / SECTOR + 1) * SECTOR;
            continue;
        }
        *cursor += length;
        if (record[32] == 1 && record[33] == 0) continue;
        entry_from(record, out);
        return 1;
    }
    return 0;
}

static char upper(char c) { return c >= 'a' && c <= 'z' ? (char)(c - 32) : c; }

/* A listing's pattern covers the whole name, ";version" included: '?' stands for one character or for the end, '*' for all that
   follows. */
int iso_match(const char *pattern, const char *name) {
    for (; *pattern; pattern++) {
        if (*pattern == '*') return 1;
        if (!*name && *pattern != '?') return 0;
        if (*pattern != '?' && upper(*pattern) != upper(*name)) return 0;
        if (*name) name++;
    }
    return !*name;
}

/* A name asked for by itself: '?' stands for one character or for the name's end, and the version may be left off. */
static int same_name(const char *part, const char *name) {
    for (; *part; part++) {
        if (*part != '?' && (!*name || upper(*part) != upper(*name))) return 0;
        if (*name) name++;
    }
    return !*name || *name == ';';
}

/* "\DIR\NAME.EXT;1": from the root with a leading backslash, else from `from`. */
int iso_find(SectorReader read, const IsoEntry *from, const char *path, IsoEntry *out) {
    IsoEntry at = *from;
    if (*path == '\\' && !iso_root(read, &at)) return 0;
    while (*path) {
        while (*path == '\\') path++;
        if (!*path) break;
        char part[32];
        uint32_t n = 0;
        for (; *path && *path != '\\'; path++)
            if (n < sizeof part - 1) part[n++] = *path;
        part[n] = 0;
        if (!at.directory) return 0;
        IsoEntry child;
        uint32_t cursor = 0;
        do
            if (!iso_next(read, &at, &cursor, &child)) return 0;
        while (!same_name(part, child.name));
        at = child;
    }
    *out = at;
    return 1;
}
