/* SPDX-License-Identifier: MPL-2.0 */
/* The backup library over the 32 KB internal memory: 512 blocks of 64 bytes on the odd addresses.
 * A program reaches it through BUP_Init's slot and then the table of addresses that call leaves at BUP_TABLE_WORD. Cartridge and serial
 * devices are not connected. */

#define BUP_BYTES 0x8000
#define BUP_BLOCKS 512
#define BUP_FIRST 2                 /* block 0 marks the format, block 1 is unused */
#ifndef BUP_BYTE                    /* test_bup.py builds this file on the host over an array, counting the writes */
#define BUP_BYTE(i) R8(0x20180001 + 2 * (i))
#define BUP_SET(i, v) (BUP_BYTE(i) = (v))
#endif
#define BUP_NAME 11
#define BUP_COMMENT 10
#define BUP_HEAD 34                 /* tag, name, language, comment, date, size; the stream starts here */

enum { BUP_OK, BUP_NON, BUP_UNFORMAT, BUP_WRITE_PROTECT, BUP_NOT_ENOUGH, BUP_NOT_FOUND, BUP_FOUND, BUP_NO_MATCH, BUP_BROKEN };

struct bup_dir {
    u8 name[12];
    u8 comment[11];
    u8 language;
    u32 date;
    u32 size;
    u16 blocks;
    u16 pad;
};

/* A file's stream: the block list, then the data, from the first block and on into the listed blocks. */
struct bup_stream {
    u32 block, off, next, named;
    u16 list[BUP_BLOCKS];
};

static u32 udiv(u32 n, u32 d)
{
    u32 q = 0, r = 0, i;
    for (i = 0; i < 32; i++) {
        r += r;
        if (n & 0x80000000u)
            r++;
        n += n;
        q += q;
        if (r >= d) {
            r -= d;
            q++;
        }
    }
    return q;
}

static u32 bup_get(u32 at, u32 bytes)
{
    u32 v = 0, i;
    for (i = 0; i < bytes; i++)
        v = v * 256 + BUP_BYTE(at + i);
    return v;
}

static void bup_put32(u32 at, u32 v)
{
    BUP_SET(at, udiv(v, 0x1000000));
    BUP_SET(at + 1, udiv(v, 0x10000));
    BUP_SET(at + 2, udiv(v, 0x100));
    BUP_SET(at + 3, v);
}

static int bup_formatted(void)
{
    static const char mark[16] = "BackUpRam Format";
    u32 copy, i;
    for (copy = 0; copy < 4; copy++) {
        for (i = 0; i < 16 && BUP_BYTE(copy * 16 + i) == (u8)mark[i]; i++) {}
        if (i == 16)
            return 1;
    }
    return 0;
}

static int bup_is_first(u32 block)
{
    return bup_get(shl6(block), 4) == 0x80000000u;
}

/* The stream's next byte's address, or 0 when the list it names runs out. */
static u32 bup_step(struct bup_stream *s)
{
    if (s->off == 64) {
        if (s->next >= s->named)
            return 0;
        s->block = s->list[s->next++];
        s->off = 4;
    }
    return shl6(s->block) + s->off++;
}

/* Reads the block list of the file starting at `first`; the stream then stands at the data. 0 for a list that makes no sense. */
static int bup_open(struct bup_stream *s, u32 first)
{
    s->block = first;
    s->off = BUP_HEAD;
    s->next = s->named = 0;
    for (;;) {
        u32 a = bup_step(s), b, n;
        if (!a)
            return 0;
        n = BUP_BYTE(a) * 256;
        if (!(b = bup_step(s)))
            return 0;
        n += BUP_BYTE(b);
        if (!n)
            return 1;
        if (n < BUP_FIRST || n >= BUP_BLOCKS || s->named >= BUP_BLOCKS - 1)
            return 0;
        s->list[s->named++] = n;
    }
}

/* Marks the blocks in use in `used` (one byte a block) and returns how many are free. `except` is a first block counted as free. */
static u32 bup_map(u8 *used, u32 except)
{
    struct bup_stream s;
    u32 i, k, free = 0;
    for (i = 0; i < BUP_BLOCKS; i++)
        used[i] = i < BUP_FIRST;
    for (i = BUP_FIRST; i < BUP_BLOCKS; i++) {
        if (i == except || !bup_is_first(i))
            continue;
        used[i] = 1;
        if (bup_open(&s, i))
            for (k = 0; k < s.named; k++)
                used[s.list[k]] = 1;
    }
    for (i = BUP_FIRST; i < BUP_BLOCKS; i++)
        free += !used[i];
    return free;
}

static int bup_name_matches(u32 first, const u8 *name, int prefix)
{
    u32 i;
    for (i = 0; i < BUP_NAME; i++) {
        if (!name[i])
            return prefix || !BUP_BYTE(shl6(first) + 4 + i);
        if (BUP_BYTE(shl6(first) + 4 + i) != name[i])
            return 0;
    }
    return 1;
}

static u32 bup_find(const u8 *name)
{
    u32 i;
    for (i = BUP_FIRST; i < BUP_BLOCKS; i++)
        if (bup_is_first(i) && bup_name_matches(i, name, 0))
            return i;
    return 0;
}

static u32 bup_blocks_for(u32 size)
{
    return size > BUP_BYTES ? BUP_BLOCKS : udiv(size + 30 + 57, 58);
}

static int bup_ready(u32 device)
{
    if (device != 0)
        return BUP_NON;
    return bup_formatted() ? BUP_OK : BUP_UNFORMAT;
}

static int bup_select(u32 device, u32 partition)
{
    (void)partition;
    return device ? BUP_NON : BUP_OK;
}

static int bup_format(u32 device)
{
    static const char mark[16] = "BackUpRam Format";
    u32 i;
    if (device)
        return BUP_NON;
    for (i = 0; i < BUP_BYTES; i++)             /* the mark goes first and comes back last: a power cut leaves no half-cleared directory */
        BUP_SET(i, 0);
    for (i = 0; i < 64; i++)
        BUP_SET(i, mark[i & 15]);
    return BUP_OK;
}

static int bup_stat(u32 device, u32 size, u32 *out)
{
    u8 used[BUP_BLOCKS];
    u32 free;
    int code = bup_ready(device);
    if (code)
        return code;
    free = bup_map(used, 0);
    out[0] = BUP_BYTES;
    out[1] = BUP_BLOCKS;
    out[2] = 64;
    out[3] = free ? 58 * free - 30 : 0;
    out[4] = free;
    out[5] = udiv(free, bup_blocks_for(size));
    return BUP_OK;
}

static int bup_write(u32 device, const struct bup_dir *e, const u8 *data, u32 mode)
{
    u8 used[BUP_BLOCKS];
    struct bup_stream s;
    u32 i, need, old, first, at, left;
    int code = bup_ready(device);
    if (code)
        return code;
    old = bup_find(e->name);
    if (old && mode)
        return BUP_FOUND;
    need = bup_blocks_for(e->size);
    if (need > bup_map(used, old))
        return BUP_NOT_ENOUGH;
    if (old)
        bup_put32(shl6(old), 0);
    bup_map(used, 0);
    /* The lowest free blocks, the first of them the file's first block; its tag is written last. */
    for (i = BUP_FIRST; used[i]; i++) {}
    first = i;
    s.named = 0;
    for (i = first + 1; s.named + 1 < need; i++)
        if (!used[i])
            s.list[s.named++] = i;
    for (i = 0; i < s.named; i++)
        bup_put32(shl6(s.list[i]), 0);
    at = shl6(first);
    for (i = 0; i < BUP_NAME; i++)
        BUP_SET(at + 4 + i, e->name[i]);
    BUP_SET(at + 15, e->language);
    for (i = 0; i < BUP_COMMENT; i++)
        BUP_SET(at + 16 + i, e->comment[i]);
    bup_put32(at + 26, e->date);
    bup_put32(at + 30, e->size);
    s.block = first;
    s.off = BUP_HEAD;
    s.next = 0;
    for (i = 0; i <= s.named; i++) {
        u32 n = i < s.named ? s.list[i] : 0;
        BUP_SET(bup_step(&s), n >= 256);
        BUP_SET(bup_step(&s), n);
    }
    for (left = e->size; left; left--)
        BUP_SET(bup_step(&s), *data++);
    bup_put32(at, 0x80000000u);
    return BUP_OK;
}

/* Walks a file's data: into `out`, or with `out` 0 compares it with `with`. */
static int bup_data(u32 device, const u8 *name, u8 *out, const u8 *with)
{
    struct bup_stream s;
    u32 first, left;
    int code = bup_ready(device);
    if (code)
        return code;
    first = bup_find(name);
    if (!first)
        return BUP_NOT_FOUND;
    if (!bup_open(&s, first))
        return BUP_BROKEN;
    for (left = bup_get(shl6(first) + 30, 4); left; left--) {
        u32 a = bup_step(&s);
        if (!a)
            return BUP_BROKEN;
        if (out)
            *out++ = BUP_BYTE(a);
        else if (BUP_BYTE(a) != *with++)
            return BUP_NO_MATCH;
    }
    return BUP_OK;
}

static int bup_read(u32 device, const u8 *name, u8 *out)
{
    return bup_data(device, name, out, 0);
}

static int bup_verify(u32 device, const u8 *name, const u8 *with)
{
    return bup_data(device, name, 0, with);
}

static int bup_delete(u32 device, const u8 *name)
{
    u32 first;
    int code = bup_ready(device);
    if (code)
        return code;
    first = bup_find(name);
    if (!first)
        return BUP_NOT_FOUND;
    bup_put32(shl6(first), 0);
    return BUP_OK;
}

static int bup_directory(u32 device, const u8 *name, u32 room, struct bup_dir *out)
{
    struct bup_stream s;
    u32 i, k, found = 0;
    if (bup_ready(device))
        return 0;
    for (i = BUP_FIRST; i < BUP_BLOCKS; i++) {
        u32 at = shl6(i);
        if (!bup_is_first(i) || !bup_name_matches(i, name, 1))
            continue;
        if (found < room) {
            struct bup_dir *e = &out[found];
            for (k = 0; k < 12; k++)
                e->name[k] = k < BUP_NAME ? BUP_BYTE(at + 4 + k) : 0;
            for (k = 0; k < 11; k++)
                e->comment[k] = k < BUP_COMMENT ? BUP_BYTE(at + 16 + k) : 0;
            e->language = BUP_BYTE(at + 15);
            e->date = bup_get(at + 26, 4);
            e->size = bup_get(at + 30, 4);
            e->blocks = bup_open(&s, i) ? s.named + 1 : 1;
            e->pad = 0;
        }
        found++;
    }
    return found > room ? -(int)found : (int)found;
}

/* Dates: minutes since 1980-01-01 00:00, and year - 1980, month, day, hour, minute, weekday (0 = Sunday; 1980-01-01 was a Tuesday). */
static u32 month_days(u32 year, u32 month)
{
    static const u8 days[12] = { 31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31 };
    return days[month - 1] + (month == 2 && !(year & 3));      /* every fourth year from 1980 to 2099 */
}

static void bup_get_date(u32 minutes, u8 *out)
{
    u32 days = udiv(minutes, 1440), rest = minutes - days * 1440, hour = udiv(rest, 60), year = 0, month = 1;
    out[5] = days + 2 - udiv(days + 2, 7) * 7;
    while (days >= (year & 3 ? 365u : 366u)) {
        days -= year & 3 ? 365 : 366;
        year++;
    }
    while (days >= month_days(year, month))
        days -= month_days(year, month++);
    out[0] = year;
    out[1] = month;
    out[2] = days + 1;
    out[3] = hour;
    out[4] = rest - hour * 60;
}

static u32 bup_set_date(const u8 *d)
{
    u32 days = 0, y, m;
    for (y = 0; y < d[0]; y++)
        days += y & 3 ? 365 : 366;
    for (m = 1; m < d[1] && m <= 12; m++)
        days += month_days(d[0], m);
    days += d[2] ? d[2] - 1 : 0;
    return days * 1440 + d[3] * 60 + d[4];
}

static const void *const bup_table[11] = {
    0, (void *)bup_select, (void *)bup_format, (void *)bup_stat, (void *)bup_write, (void *)bup_read, (void *)bup_delete,
    (void *)bup_directory, (void *)bup_verify, (void *)bup_get_date, (void *)bup_set_date,
};

/* BUP_Init: the library is in the ROM, so the program's 16 KB area and work buffer are not needed. */
static u32 bup_init(u32 area, u32 work, u32 devices)
{
    u32 i;
    (void)area;
    (void)work;
    for (i = 0; i < 6; i++)
        R16(devices + 2 * i) = i < 2;
    R32(BUP_TABLE_WORD) = (u32)bup_table;
    return 0;
}
