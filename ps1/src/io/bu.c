/* SPDX-License-Identifier: MPL-2.0 */
/* The files on a memory card (psx-spx, "Memory Card Data Format"). The order of the writes is what keeps a stopped call harmless:
   - a new file's later blocks are written first and its first entry last, so it exists whole or not at all;
   - erase writes the first entry first, undelete writes it last: the file is whole whenever it is listed;
   - taking a deleted file's block first ends that file for good, so undelete can never give it another file's data;
   - format spoils the header first and writes it last: a half done format is an unformatted card;
   - a rewritten directory frame keeps the XOR of its first half, by one byte in the unused area, so that a sector written only half way
     (the new first half, the old second half and checksum) is still a good frame, the new one, and never hides a file.
   A middle or last block no file leads to is free, unless a directory frame is damaged (it may be that file's). */
#include "../../include/files.h"
#include "../../include/io.h"

#define HEAD 0x51
#define MIDDLE 0x52
#define LAST 0x53
#define FREE 0xa0
#define GONE_HEAD 0xa1
#define GONE_MIDDLE 0xa2
#define GONE_LAST 0xa3
#define END 0xffff
#define BLOCK_SECTORS 64
#define BLOCK_BYTES 0x2000u
#define BROKEN_FRAME 16
#define REPLACEMENT_FRAME 36
#define TEST_FRAME 63
#define BALANCE 0x20 /* the unused byte of a directory frame that keeps the first half's XOR */

static uint8_t xor_of(const uint8_t *f, int n) {
    uint8_t x = 0;
    for (int i = 0; i < n; i++) x ^= f[i];
    return x;
}
static uint8_t checksum(const uint8_t *f) { return xor_of(f, CARD_SECTOR - 1); }
static uint32_t word(const uint8_t *f) { return (uint32_t)f[0] | (uint32_t)f[1] << 8 | (uint32_t)f[2] << 16 | (uint32_t)f[3] << 24; }
static void put_word(uint8_t *f, uint32_t v) {
    for (int i = 0; i < 4; i++) f[i] = (uint8_t)(v >> 8 * i);
}
static void fill(uint8_t *f, uint8_t with) {
    for (int i = 0; i < CARD_SECTOR; i++) f[i] = with;
}

static int same(const char *a, const char *b) {
    for (; *a && *a == *b; a++, b++) {}
    return *a == *b;
}

/* 1 to 20 characters, none of them a wildcard. */
static int usable(const char *name) {
    int n = 0;
    for (; name[n]; n++)
        if (n >= BU_NAME || name[n] == '*' || name[n] == '?') return 0;
    return n > 0;
}

int bu_match(const char *pattern, const char *name, int star) {
    for (; *pattern; pattern++, name++) {
        if (star && *pattern == '*') return 1;
        if (*pattern == '?') {
            if (!*name) return 1; /* the documented fault: the rest of the pattern is dropped */
            continue;
        }
        if (*pattern != *name) return 0;
    }
    return !*name;
}

/* ---- reading the directory ---- */
int bu_take(BuCard *c, uint32_t n, const uint8_t *f) {
    if (n == 0) {
        c->loaded = 0;
        c->damaged = 0;
        return f[0] == 'M' && f[1] == 'C' ? 0 : BU_UNFORMATTED;
    }
    int good = checksum(f) == f[CARD_SECTOR - 1];
    if (n <= BU_FILES) {
        BuEntry *e = &c->entry[n - 1];
        if (!good) c->damaged |= 1u << (n - 1);
        e->state = word(f);
        e->size = word(f + 4);
        e->next = (uint16_t)(f[8] | f[9] << 8);
        for (int i = 0; i < BU_NAME; i++) e->name[i] = (char)f[10 + i];
        e->name[BU_NAME] = 0;
        e->half = xor_of(f, CARD_SECTOR / 2);
    } else {
        c->broken[n - BROKEN_FRAME] = good ? word(f) : 0xffffffffu;
    }
    if (n == BU_FRAMES - 1) c->loaded = 1;
    return 0;
}

int bu_load(BuCard *c, const Media *m) {
    uint8_t f[CARD_SECTOR];
    c->loaded = 0;
    for (uint32_t n = 0; n < BU_FRAMES; n++) {
        if (m->read(m->ctx, n, f) != CARD_OK) return ERR_IO;
        int error = bu_take(c, n, f);
        if (error) return error;
    }
    return 0;
}

/* ---- writing ---- */
static int put(BuCard *c, const Media *m, uint32_t sector, const uint8_t *f) {
    if (m->write(m->ctx, sector, f) == CARD_OK) return 0;
    c->loaded = 0; /* what the card holds now is not known */
    return ERR_IO;
}

/* afresh: a format's frame, which owes nothing to what was there. */
static int save(BuCard *c, const Media *m, int i, int afresh) {
    BuEntry *e = &c->entry[i];
    uint8_t f[CARD_SECTOR];
    fill(f, 0);
    put_word(f, e->state);
    put_word(f + 4, e->size);
    f[8] = (uint8_t)e->next;
    f[9] = (uint8_t)(e->next >> 8);
    for (int k = 0; k < BU_NAME && e->name[k]; k++) f[10 + k] = (uint8_t)e->name[k];
    if (afresh) e->half = xor_of(f, CARD_SECTOR / 2);
    f[BALANCE] = (uint8_t)(xor_of(f, CARD_SECTOR / 2) ^ e->half);
    f[CARD_SECTOR - 1] = checksum(f);
    int error = put(c, m, (uint32_t)i + 1, f);
    if (!error) c->damaged &= ~(1u << i);
    return error;
}

static void set_entry(BuEntry *e, uint32_t state, uint32_t size, uint32_t next, const char *name) {
    int k = 0;
    e->state = state;
    e->size = size;
    e->next = (uint16_t)next;
    for (; name && k < BU_NAME && name[k]; k++) e->name[k] = name[k];
    for (; k <= BU_NAME; k++) e->name[k] = 0;
}

int bu_format(BuCard *c, const Media *m) {
    uint8_t f[CARD_SECTOR];
    c->loaded = 0;
    c->damaged = 0;
    fill(f, 0);
    if (put(c, m, 0, f)) return ERR_IO;
    for (int i = 0; i < BU_FILES; i++) {
        set_entry(&c->entry[i], FREE, 0, END, 0);
        if (save(c, m, i, 1)) return ERR_IO;
    }
    fill(f, 0);
    put_word(f, 0xffffffffu);
    f[8] = f[9] = 0xff;
    f[CARD_SECTOR - 1] = checksum(f);
    for (uint32_t n = 0; n < 20; n++) {
        c->broken[n] = 0xffffffffu;
        if (put(c, m, BROKEN_FRAME + n, f)) return ERR_IO;
    }
    fill(f, 0xff);
    for (uint32_t n = REPLACEMENT_FRAME; n < TEST_FRAME; n++)
        if (put(c, m, n, f)) return ERR_IO;
    fill(f, 0);
    f[0] = 'M';
    f[1] = 'C';
    f[CARD_SECTOR - 1] = checksum(f);
    if (put(c, m, TEST_FRAME, f) || put(c, m, 0, f)) return ERR_IO;
    c->loaded = 1;
    return 0;
}

/* ---- the chains ---- */
static int sound(const BuCard *c, int i) { return !(c->damaged >> i & 1); }

/* The blocks an entry leads to, itself first, as far as the links go. ended: the last link says it is the last. */
static int chain(const BuCard *c, int head, int *blocks, int *ended) {
    int n = 0;
    uint32_t seen = 0, i = (uint32_t)head;
    while (i < BU_FILES && !(seen >> i & 1)) {
        blocks[n++] = (int)i;
        seen |= 1u << i;
        i = c->entry[i].next;
    }
    *ended = i == END;
    return n;
}

static uint32_t mask_of(const int *blocks, int n) {
    uint32_t mask = 0;
    for (int i = 0; i < n; i++) mask |= 1u << blocks[i];
    return mask;
}

/* The blocks of every entry in `state`, but `except`. */
static uint32_t held_by(const BuCard *c, uint32_t state, int except) {
    uint32_t mask = 0;
    for (int i = 0; i < BU_FILES; i++) {
        int blocks[BU_FILES], ended;
        if (i == except || !sound(c, i) || c->entry[i].state != state) continue;
        mask |= mask_of(blocks, chain(c, i, blocks, &ended));
    }
    return mask;
}

static int linked_block(uint32_t state) { return state == MIDDLE || state == LAST; }
static int gone_block(uint32_t state) { return state >= GONE_HEAD && state <= GONE_LAST; }

/* How many blocks a file has, or 0 when its chain is not what its size says. */
static int whole(const BuCard *c, int head, int *blocks, int gone) {
    int ended, n = chain(c, head, blocks, &ended);
    if (!ended || c->entry[head].size % BLOCK_BYTES || (uint32_t)n != c->entry[head].size / BLOCK_BYTES) return 0;
    for (int k = 1; k < n; k++) {
        uint32_t state = c->entry[blocks[k]].state;
        if (!sound(c, blocks[k]) || !(linked_block(state) || (gone && (state == GONE_MIDDLE || state == GONE_LAST)))) return 0;
    }
    return n;
}

int bu_next(const BuCard *c, const char *pattern, int deleted, int *cursor) {
    for (int i = *cursor; i < BU_FILES; i++) {
        if (!sound(c, i) || c->entry[i].state != (deleted ? GONE_HEAD : HEAD) || !bu_match(pattern, c->entry[i].name, 1)) continue;
        *cursor = i + 1;
        return i;
    }
    *cursor = BU_FILES;
    return -1;
}

/* The first file of a name; "?" counts, "*" is an ordinary character. */
int bu_find(const BuCard *c, const char *name, int deleted) {
    if (!*name) return -1;
    for (int i = 0; i < BU_FILES; i++)
        if (sound(c, i) && c->entry[i].state == (deleted ? GONE_HEAD : HEAD) && bu_match(name, c->entry[i].name, 0)) return i;
    return -1;
}

/* ---- the changing calls ---- */
static int end_deleted(BuCard *c, const Media *m, uint32_t taken) {
    uint32_t live = held_by(c, HEAD, -1);
    for (int head = 0; head < BU_FILES; head++) {
        int blocks[BU_FILES], ended;
        if (!sound(c, head) || c->entry[head].state != GONE_HEAD) continue;
        int n = chain(c, head, blocks, &ended);
        if (!(mask_of(blocks, n) & taken)) continue;
        for (int k = 0; k < n; k++) { /* the first entry first: from then on nothing can bring the file back */
            int i = blocks[k];
            if (live >> i & 1 || !(gone_block(c->entry[i].state) || linked_block(c->entry[i].state))) continue;
            set_entry(&c->entry[i], FREE, 0, END, 0);
            if (save(c, m, i, 0)) return ERR_IO;
        }
    }
    return 0;
}

int bu_create(BuCard *c, const Media *m, const char *name, uint32_t count, int *entry) {
    if (!usable(name)) return ERR_NOT_FOUND;
    for (int i = 0; i < BU_FILES; i++)
        if (sound(c, i) && c->entry[i].state == HEAD && same(c->entry[i].name, name)) return ERR_EXISTS;
    if (count < 1 || count > BU_FILES) return ERR_FULL;

    int blocks[BU_FILES];
    uint32_t live = held_by(c, HEAD, -1), found = 0;
    for (int i = 0; i < BU_FILES && found < count; i++) {
        uint32_t state = c->entry[i].state;
        if (!sound(c, i) || live >> i & 1) continue;
        if (state == FREE || gone_block(state) || (linked_block(state) && !c->damaged)) blocks[found++] = i;
    }
    if (found < count) return ERR_FULL;
    if (end_deleted(c, m, mask_of(blocks, (int)count))) return ERR_IO;

    for (int k = (int)count - 1; k > 0; k--) {
        int last = k == (int)count - 1;
        set_entry(&c->entry[blocks[k]], last ? LAST : MIDDLE, 0, last ? END : (uint32_t)blocks[k + 1], 0);
        if (save(c, m, blocks[k], 0)) return ERR_IO;
    }
    set_entry(&c->entry[blocks[0]], HEAD, count * BLOCK_BYTES, count > 1 ? (uint32_t)blocks[1] : END, name);
    if (save(c, m, blocks[0], 0)) return ERR_IO;
    *entry = blocks[0];
    return 0;
}

int bu_erase(BuCard *c, const Media *m, const char *name) {
    int head = bu_find(c, name, 0);
    if (head < 0) return ERR_NOT_FOUND;
    int blocks[BU_FILES], ended, n = chain(c, head, blocks, &ended);
    uint32_t others = held_by(c, HEAD, head);
    c->entry[head].state = GONE_HEAD;
    if (save(c, m, head, 0)) return ERR_IO;
    for (int k = 1; k < n; k++) {
        int i = blocks[k];
        if (others >> i & 1 || !sound(c, i) || !linked_block(c->entry[i].state)) continue;
        c->entry[i].state = c->entry[i].state == MIDDLE ? GONE_MIDDLE : GONE_LAST;
        if (save(c, m, i, 0)) return ERR_IO;
    }
    return 0;
}

int bu_undelete(BuCard *c, const Media *m, const char *name) {
    int head = -1, n = 0, blocks[BU_FILES];
    if (bu_find(c, name, 0) >= 0) return ERR_EXISTS;
    for (int i = 0; i < BU_FILES && head < 0; i++) {
        if (!sound(c, i) || c->entry[i].state != GONE_HEAD || !bu_match(name, c->entry[i].name, 0) || !*name) continue;
        n = whole(c, i, blocks, 1);
        if (n && !(mask_of(blocks, n) & (held_by(c, HEAD, -1) | held_by(c, GONE_HEAD, i)))) head = i;
    }
    if (head < 0) return ERR_NOT_FOUND;
    for (int k = n - 1; k > 0; k--) {
        c->entry[blocks[k]].state = k == n - 1 ? LAST : MIDDLE;
        if (save(c, m, blocks[k], 0)) return ERR_IO;
    }
    c->entry[head].state = HEAD;
    return save(c, m, head, 0);
}

int bu_rename(BuCard *c, const Media *m, const char *from, const char *to) {
    int head = bu_find(c, from, 0);
    if (head < 0 || !usable(to)) return ERR_NOT_FOUND;
    if (bu_find(c, to, 0) >= 0) return ERR_EXISTS;
    BuEntry *e = &c->entry[head];
    set_entry(e, e->state, e->size, e->next, to);
    return save(c, m, head, 0);
}

int32_t bu_sector(const BuCard *c, int entry, uint32_t n) {
    int blocks[BU_FILES];
    if (entry < 0 || entry >= BU_FILES || !sound(c, entry) || c->entry[entry].state != HEAD) return -1;
    int count = whole(c, entry, blocks, 0);
    if (n / BLOCK_SECTORS >= (uint32_t)count) return -1;
    uint32_t sector = (uint32_t)(blocks[n / BLOCK_SECTORS] + 1) * BLOCK_SECTORS + n % BLOCK_SECTORS;
    for (uint32_t i = 0; i < 20; i++)
        if (c->broken[i] == sector) return (int32_t)(REPLACEMENT_FRAME + i);
    return (int32_t)sector;
}
