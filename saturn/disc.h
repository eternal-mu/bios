/* SPDX-License-Identifier: MPL-2.0 */
/* The disc check and the loads, over the CD block (cd.h). */

enum { DISC_NONE, DISC_OK, DISC_NOT_SATURN, DISC_WRONG_AREA, DISC_UNREADABLE, DISC_IN_DRIVE, DISC_OPEN, DISC_MUSIC };

struct boot {
    u32 stack;
};

#define SECTOR 2048
#define SYSTEM_AREA_SECTORS 16

static u32 be32(const u8 *p)
{
    return ((u32)p[0] << 24) | ((u32)p[1] << 16) | ((u32)p[2] << 8) | p[3];
}

static int has_identifier(const u8 *h)
{
    static const char id[16] = "SEGA SEGASATURN ";
    u32 i;
    for (i = 0; i < 16; i++)
        if (h[i] != (u8)id[i])
            return 0;
    return 1;
}

/* Any word-aligned address a push from lands in work RAM, through the cache or past it. The format asks for narrower ranges; a disc that
 * ignores them still runs. */
static int stack_ok(u32 sp)
{
    u32 a = sp & ~UNCACHED;
    return sp == 0 || (sp % 4 == 0 && ((a > LOW_RAM && a <= LOW_END) || (a > VEC_MASTER && a <= WORK_END)));
}

static int lists_area(const u8 *h, char letter)
{
    u32 i;
    for (i = 0x40; i < 0x4A; i++)
        if (letter && h[i] == (u8)letter)
            return 1;
    return 0;
}

static int names_an_area(const u8 *h)
{
    const char *p;
    for (p = "JTUEKBAL"; *p; p++)           /* the four areas and the retired letters */
        if (lists_area(h, *p))
            return 1;
    return 0;
}

/* The first file is written where the header says: anywhere in the low work RAM, or in the high one above the initial program, whose declared
 * size counts between the format's least and what was loaded. Elsewhere it would overwrite what is running. */
static int first_file_ok(u32 first, u32 ip)
{
    if (ip < 0x1000)
        ip = 0x1000;
    if (ip > SYSTEM_AREA_SECTORS * SECTOR)
        ip = SYSTEM_AREA_SECTORS * SECTOR;
    return first == 0 || (first >= LOW_RAM && first < LOW_END) || (first >= IP_ADDR + ip && first < WORK_END);
}

/* A header naming no area, with a stack that cannot work or a first file that cannot be loaded is damaged. The format's other rules are not
 * held against a disc, nor are the reserved bytes. */
static int header_ok(const u8 *h)
{
    return names_an_area(h) && stack_ok(be32(h + 0xE8)) && stack_ok(be32(h + 0xEC)) && first_file_ok(be32(h + 0xF0), be32(h + 0xE0));
}

/* The console's area letter from the SMPC's area code, 0 for a code with none. */
static char area_letter(u32 code)
{
    switch (code) {
    case 0x1: return 'J';
    case 0x2: return 'T';
    case 0x4: return 'U';
    case 0xC: return 'E';
    default: return 0;
    }
}

static int has_area_group(const u8 *h)
{
    u32 i;
    for (i = 0xE00; i < 0xF00; i++)
        if (h[i])
            return 1;
    return 0;
}

/* The system area into IP_ADDR, all 16 sectors; when that read fails, sector by sector, so a bad first copy of a short IP is not the end.
 * Returns the sector the header was found at, 16 for none, -1 for nothing readable. */
static int read_system_area(void)
{
    u32 i, readable = 16;
    if (!cd_read(0, SYSTEM_AREA_SECTORS, IP_ADDR)) {
        readable = 0;
        for (i = 0; i < SYSTEM_AREA_SECTORS; i++)
            if (cd_read(i, 1, IP_ADDR + shl11(i)))
                readable++;
        if (!readable)
            return -1;
    }
    for (i = 0; i < SYSTEM_AREA_SECTORS; i++)
        if (has_identifier((const u8 *)IP_ADDR + shl11(i)))
            return (int)i;
    return 16;
}

/* A music disc starts with an audio track; whatever data follows is not started. */
static int toc_is_music(void)
{
    u32 first = R8(CD_TOC + TOC_FIRST * 4 + 1);
    return first >= 1 && first <= 99 && toc_is_audio(first);
}

/* What the drive holds, without checking or starting it. */
static int disc_contents(void)
{
    u32 state = cd_state();
    if (state == CD_OPEN)
        return DISC_OPEN;
    if (state == CD_NODISC)
        return DISC_NONE;
    return cd_prepare() && toc_is_music() ? DISC_MUSIC : DISC_IN_DRIVE;
}

/* Checks the disc and, when it is this console's Saturn disc, loads the initial program and the 1st READ file. */
static int disc_boot(u32 area_code, struct boot *b)
{
    const u8 *h = (const u8 *)IP_ADDR;
    u32 first, sp, stack_s, state, i;
    int at;
    char letter = area_letter(area_code);

    CD_HIRQ = (u16)~HIRQ_DCHG;
    state = cd_state();
    if (state == CD_OPEN)
        return DISC_OPEN;
    if (state == CD_NODISC)
        return DISC_NONE;
    if (!cd_prepare())
        return DISC_UNREADABLE;
    if (toc_is_music())
        return DISC_MUSIC;
    at = read_system_area();
    if (at < 0)
        return DISC_UNREADABLE;
    if (at == 16)
        return DISC_NOT_SATURN;
    if (at)
        for (i = 0; i < shl11(16 - (u32)at); i += 4)
            R32(IP_ADDR + i) = R32(IP_ADDR + shl11((u32)at) + i);
    if (!header_ok(h) || !has_area_group(h))
        return DISC_NOT_SATURN;
    if (!lists_area(h, letter))
        return DISC_WRONG_AREA;
    sp = be32(h + 0xE8);
    stack_s = be32(h + 0xEC);
    first = be32(h + 0xF0);          /* all 16 sectors are loaded, which holds the largest IP */
    if (first && !cd_load_first_file(first, (first < LOW_END ? LOW_END : WORK_END) - first))
        return DISC_UNREADABLE;
    cd_leave();
    for (i = 0; i < 256; i += 4)
        R32(HEADER_COPY + i) = R32(IP_ADDR + i);
    CD_HIRQ = (u16)~(HIRQ_DRDY | HIRQ_CSCT | HIRQ_BFUL | HIRQ_PEND | HIRQ_DCHG);
    R32(SLAVE_SP_WORD) = stack_s ? stack_s : DEFAULT_SLAVE_SP;
    b->stack = sp ? sp : DEFAULT_MASTER_SP;
    return DISC_OK;
}
