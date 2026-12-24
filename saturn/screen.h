/* SPDX-License-Identifier: MPL-2.0 */
/* The screen without a disc and its two pages: settings (date, time, language, audio output) and the
 * saved-data manager. The controller in port 1, the clock and the settings bytes go through the SMPC. Wording is our own. */

#define PAD_UP 0x1000
#define PAD_DOWN 0x2000
#define PAD_LEFT 0x4000
#define PAD_RIGHT 0x8000
#define PAD_START 0x0800
#define PAD_A 0x0400
#define PAD_C 0x0200
#define PAD_B 0x0100

#define PAD_NO_READING 0xFFFFFFFF

/* The standard pad's buttons, a set bit for a pressed one: peripheral data only, 15-byte mode. PAD_NO_READING when no pad answered. */
static u32 pad_read(void)
{
    u32 id;
    if (!smpc_idle())
        return PAD_NO_READING;
    wait_display();
    SMPC_IREG0 = 0x00;
    SMPC_IREG1 = 0x08;
    SMPC_IREG2 = 0xF0;
    SMPC_SF = 1;
    SMPC_COMREG = SMPC_INTBACK;
    if (!smpc_idle())
        return PAD_NO_READING;
    if (SMPC_OREG(0) != 0xF1)           /* one peripheral, directly in the port */
        return PAD_NO_READING;
    id = SMPC_OREG(1);
    if ((id >> 4) > 1 || !(id & 0x0F))  /* a digital or analogue pad: both start with the same two bytes */
        return PAD_NO_READING;
    return ~(((u32)SMPC_OREG(2) << 8) | SMPC_OREG(3)) & 0xFFFF;
}

struct clock {
    u32 set;                            /* the clock has been set since its battery was new */
    u32 year, month, day, hour, minute, second;
    u8 smem[4];
};

static u32 bcd(u32 v)
{
    return (v >> 4) * 10 + (v & 15);
}

static u32 to_bcd(u32 v)
{
    u32 tens = udiv(v, 10);
    return tens * 16 + v - tens * 10;
}

/* INTBACK status: the date and time in OREG1-7, the settings bytes in OREG12-15. */
static void clock_read(struct clock *c)
{
    u32 i;
    if (!smpc_idle())
        return;
    wait_display();
    SMPC_IREG0 = 0x01;
    SMPC_IREG1 = 0x00;
    SMPC_IREG2 = 0xF0;
    SMPC_SF = 1;
    SMPC_COMREG = SMPC_INTBACK;
    if (!smpc_idle())
        return;
    c->set = SMPC_OREG(0) >> 7;
    c->year = bcd(SMPC_OREG(1)) * 100 + bcd(SMPC_OREG(2));
    c->month = SMPC_OREG(3) & 0x0F;
    c->day = bcd(SMPC_OREG(4));
    c->hour = bcd(SMPC_OREG(5));
    c->minute = bcd(SMPC_OREG(6));
    c->second = bcd(SMPC_OREG(7));
    for (i = 0; i < 4; i++)
        c->smem[i] = SMPC_OREG(12 + i);
}

static void clock_write(const struct clock *c)
{
    u8 d[6];
    u32 century = udiv(c->year, 100);
    d[0] = c->year - 1980;
    d[1] = c->month;
    d[2] = c->day;
    d[3] = d[4] = 0;
    bup_get_date(bup_set_date(d), d);    /* for the day of the week */
    if (!smpc_idle())
        return;
    wait_display();
    SMPC_IREG0 = to_bcd(century);
    SMPC_IREG1 = to_bcd(c->year - century * 100);
    SMPC_IREG2 = d[5] * 16 + c->month;
    SMPC_IREG3 = to_bcd(c->day);
    SMPC_IREG4 = to_bcd(c->hour);
    SMPC_IREG5 = to_bcd(c->minute);
    SMPC_IREG6 = to_bcd(c->second);
    SMPC_SF = 1;
    SMPC_COMREG = SMPC_SETTIME;
    smpc_idle();
}

static void smem_write(const struct clock *c)
{
    if (!smpc_idle())
        return;
    wait_display();
    SMPC_IREG0 = c->smem[0];
    SMPC_IREG1 = c->smem[1];
    SMPC_IREG2 = c->smem[2];
    SMPC_IREG3 = c->smem[3];
    SMPC_SF = 1;
    SMPC_COMREG = SMPC_SETSMEM;
    smpc_idle();
}

/* ---- drawing --------------------------------------------------------------------------------------------------------------------------- */
static void clear_screen(void)
{
    fill(0, 0, 320, 224, 0);
}

static char *put_text(char *p, const char *s)
{
    while (*s)
        *p++ = *s++;
    return p;
}

static char *put_number(char *p, u32 v, u32 digits)
{
    u32 i;
    for (i = digits; i; i--) {
        u32 q = udiv(v, 10);
        p[i - 1] = '0' + v - q * 10;
        v = q;
    }
    return p + digits;
}

/* The marker that shows the screen is alive: three dots, stepping every half second. */
static void tick_marker(u32 *f)
{
    u32 dot;
    if (++*f >= 90)
        *f = 0;
    dot = *f < 30 ? 0 : *f < 60 ? 1 : 2;
    fill(148, 196, 20, 4, 0);
    fill(148 + dot * 8, 196, 4, 4, INK_ACCENT);
}

/* One frame of a page: the buttons newly pressed. Without a reading nothing counts as let go. */
static u32 page_input(u32 *held, u32 *f)
{
    u32 now = pad_read(), fresh = 0;
    if (now != PAD_NO_READING) {
        fresh = now & ~*held;
        *held = now;
    }
    tick_marker(f);
    return fresh;
}

/* ---- settings -------------------------------------------------------------------------------------------------------------------------- */
enum { ROW_LANGUAGE, ROW_AUDIO, ROW_YEAR, ROW_MONTH, ROW_DAY, ROW_HOUR, ROW_MINUTE, ROW_SAVE, ROWS };

static void settings_line(const struct clock *c, u32 row, u32 at)
{
    static const char *const names[ROWS] = { "Language  ", "Audio     ", "Year      ", "Month     ", "Day       ", "Hour      ",
                                             "Minute    ", "Save" };
    static const char *const languages[6] = { "English ", "German  ", "French  ", "Spanish ", "Italian ", "Japanese" };
    char line[32], *p = put_text(line, names[row]);
    switch (row) {
    case ROW_LANGUAGE: p = put_text(p, languages[(c->smem[3] & 15) < 6 ? c->smem[3] & 15 : 0]); break;
    case ROW_AUDIO: p = put_text(p, c->smem[2] & 2 ? "Mono    " : "Stereo  "); break;
    case ROW_YEAR: p = put_number(p, c->year, 4); break;
    case ROW_MONTH: p = put_number(p, c->month, 2); break;
    case ROW_DAY: p = put_number(p, c->day, 2); break;
    case ROW_HOUR: p = put_number(p, c->hour, 2); break;
    case ROW_MINUTE: p = put_number(p, c->minute, 2); break;
    default: break;
    }
    while (p < line + 18)               /* one width, so the rows line up */
        *p++ = ' ';
    *p = 0;
    text(48 + row * 14, line, row == at ? INK_ACCENT : INK_TEXT);
}

static u32 wrap(u32 v, u32 low, u32 high, int step)
{
    if (step > 0)
        return v >= high ? low : v + 1;
    return v <= low || v > high ? high : v - 1;
}

static void settings_change(struct clock *c, u32 row, int step)
{
    u32 v, days;
    switch (row) {
    case ROW_LANGUAGE:
        v = wrap(c->smem[3] & 15, 0, 5, step);
        c->smem[3] = (c->smem[3] & 0xF0) | v;
        break;
    case ROW_AUDIO: c->smem[2] ^= 2; break;
    case ROW_YEAR: c->year = wrap(c->year, 1994, 2099, step); break;
    case ROW_MONTH: c->month = wrap(c->month, 1, 12, step); break;
    case ROW_DAY: c->day = wrap(c->day, 1, month_days(c->year - 1980, c->month), step); break;
    case ROW_HOUR: c->hour = wrap(c->hour, 0, 23, step); break;
    case ROW_MINUTE: c->minute = wrap(c->minute, 0, 59, step); break;
    default: break;
    }
    days = month_days(c->year - 1980, c->month);
    if (c->day > days)
        c->day = days;
}

/* The clock is written only when a date or time row was changed, the settings bytes only when one of them was. */
static void settings_page(u32 held)
{
    struct clock c;
    u32 at = 0, f = 0, i, time_changed = 0, smem_changed = 0;
    c.set = c.year = 0;
    c.smem[0] = c.smem[1] = c.smem[2] = c.smem[3] = 0;
    clock_read(&c);
    if (c.year < 1994 || c.year > 2099 || c.month < 1 || c.month > 12 || c.day < 1 || c.day > 31) {
        c.year = 1994;
        c.month = c.day = 1;
        c.hour = c.minute = c.second = 0;
    }
    clear_screen();
    text(16, "Settings", INK_TEXT);
    text(208, "A Save   B Back", INK_TEXT);
    for (i = 0; i < ROWS; i++)
        settings_line(&c, i, at);
    for (;;) {
        u32 fresh = page_input(&held, &f), was = at;
        if (fresh & PAD_B)
            return;
        if (fresh & (PAD_A | PAD_C))
            break;
        if (fresh & PAD_UP)
            at = at ? at - 1 : ROWS - 1;
        if (fresh & PAD_DOWN)
            at = at + 1 < ROWS ? at + 1 : 0;
        if (fresh & (PAD_LEFT | PAD_RIGHT)) {
            settings_change(&c, at, fresh & PAD_RIGHT ? 1 : -1);
            if (at >= ROW_YEAR && at <= ROW_MINUTE) {
                time_changed = 1;
                c.second = 0;
            }
            if (at <= ROW_AUDIO)
                smem_changed = 1;
            for (i = 0; i < ROWS; i++)
                settings_line(&c, i, at);
        }
        if (at != was) {
            settings_line(&c, was, at);
            settings_line(&c, at, at);
        }
    }
    if (time_changed || !c.set)
        clock_write(&c);
    if (smem_changed)
        smem_write(&c);
}

/* ---- saved data ------------------------------------------------------------------------------------------------------------------------ */
#define SAVES_SHOWN 10

/* One page of the directory from `top`: name, comment and blocks; returns the number of files. */
static u32 saves_draw(u32 at, u32 top)
{
    u8 used[BUP_BLOCKS];
    u32 i, k, n = 0, free = bup_formatted() ? bup_map(used, 0) : 0;
    char line[40], *p;
    fill(0, 32, 320, 160, 0);
    for (i = BUP_FIRST; bup_formatted() && i < BUP_BLOCKS; i++) {
        struct bup_stream s;
        if (!bup_is_first(i))
            continue;
        if (n >= top && n < top + SAVES_SHOWN) {
            p = line;
            for (k = 0; k < BUP_NAME; k++)
                *p++ = BUP_BYTE(shl6(i) + 4 + k) ? BUP_BYTE(shl6(i) + 4 + k) : ' ';
            *p++ = ' ';
            for (k = 0; k < BUP_COMMENT; k++)
                *p++ = BUP_BYTE(shl6(i) + 16 + k) ? BUP_BYTE(shl6(i) + 16 + k) : ' ';
            *p++ = ' ';
            p = put_number(p, bup_open(&s, i) ? s.named + 1 : 1, 3);
            *p = 0;
            text(48 + (n - top) * 12, line, n == at ? INK_ACCENT : INK_TEXT);
        }
        n++;
    }
    p = put_number(line, free, 3);
    p = put_text(p, " blocks free");
    *p = 0;
    text(32, bup_formatted() ? line : "Not formatted", INK_TEXT);
    if (!n && bup_formatted())
        text(96, "No saved data", INK_TEXT);
    return n;
}

/* The `at`th file's first block. */
static u32 save_block(u32 at)
{
    u32 i;
    for (i = BUP_FIRST; i < BUP_BLOCKS; i++)
        if (bup_is_first(i) && !at--)
            return i;
    return 0;
}

/* A erases the selected file (or formats an unformatted memory), after a second press to confirm. */
static void saves_page(u32 held)
{
    u32 at = 0, top = 0, f = 0, n, confirm = 0;
    clear_screen();
    text(16, "Saved data", INK_TEXT);
    text(208, "A Erase   B Back", INK_TEXT);
    n = saves_draw(at, top);
    for (;;) {
        u32 fresh = page_input(&held, &f), redraw = 0;
        if (fresh & PAD_B) {
            if (!confirm)
                return;
            confirm = 0;
            redraw = 1;
        }
        if (fresh & (PAD_A | PAD_C)) {
            if (!confirm && (n || !bup_formatted())) {
                confirm = 1;
                fill(0, 180, 320, 8, 0);
                text(180, bup_formatted() ? "Press A again to erase" : "Press A again to format", INK_ACCENT);
            } else if (confirm) {
                if (!bup_formatted())
                    bup_format(0);
                else
                    bup_put32(shl6(save_block(at)), 0);
                confirm = 0;
                at = top = 0;
                redraw = 1;
            }
        }
        if (!confirm && (fresh & PAD_UP) && at) {
            at--;
            redraw = 1;
        }
        if (!confirm && (fresh & PAD_DOWN) && at + 1 < n) {
            at++;
            redraw = 1;
        }
        if (redraw) {
            if (at < top)
                top = at;
            if (at >= top + SAVES_SHOWN)
                top = at - SAVES_SHOWN + 1;
            n = saves_draw(at, top);
        }
    }
}

#include "player.h"

/* ---- the screen itself ----------------------------------------------------------------------------------------------------------------- */
static const char *message_for(int state)
{
    switch (state) {
    case DISC_NOT_SATURN: return "This disc cannot be played";
    case DISC_WRONG_AREA: return "This disc is for another region";
    case DISC_UNREADABLE: return "The disc cannot be read";
    case DISC_IN_DRIVE: return "Disc in the drive";
    case DISC_OPEN: return "The lid is open";
    case DISC_MUSIC: return "Music disc";
    default: return "No disc";
    }
}

static int start_disc(void);    /* restart.h */

static void screen_draw(int state)
{
    text(160, state == DISC_MUSIC ? "Start Play music" : "", INK_ACCENT);
    text(176, message_for(state), INK_TEXT);
    text(212, "A Settings   C Saved data", INK_TEXT);
}

static void screen_again(int state)
{
    clear_screen();
    draw_finished();
    screen_draw(state);
}

/* The mark, one line of status and the pages. Start starts the Saturn disc in the drive. With `boot` set a disc that appears is checked and
 * started too; SYS_EXECDMP clears it, so a program that asked for this screen stays here until the player says otherwise. */
static __attribute__((noreturn)) void screen(int state, int boot)
{
    u32 f = 0, held = 0xFFFF, wait = 0;
    screen_draw(state);
    for (;;) {
        u32 fresh = page_input(&held, &f), start = fresh & PAD_START;
        if (start && state == DISC_MUSIC) {
            player_page(held);
            held = 0xFFFF;
            screen_again(state);
        } else if (start) {
            u32 cd = cd_state();
            if (cd != CD_OPEN && cd != CD_NODISC) {
                state = start_disc();
                held = 0xFFFF;
                screen_again(state);
            }
        } else if (fresh & (PAD_A | PAD_C)) {
            if (fresh & PAD_A)
                settings_page(held);
            else
                saves_page(held);
            held = 0xFFFF;
            screen_again(state);
        }
        if (++wait < 30)
            continue;
        wait = 0;
        {
            u32 cd = cd_state();
            int now = cd == CD_OPEN ? DISC_OPEN : cd == CD_NODISC ? DISC_NONE : DISC_IN_DRIVE;
            int had = state != DISC_NONE && state != DISC_OPEN;
            if ((now == DISC_IN_DRIVE) != had || (!had && now != state) || (had && (CD_HIRQ & HIRQ_DCHG))) {
                CD_HIRQ = (u16)~HIRQ_DCHG;
                if (now == DISC_IN_DRIVE && boot) {
                    state = start_disc();
                    held = 0xFFFF;
                    screen_again(state);
                } else {
                    state = now == DISC_IN_DRIVE ? disc_contents() : now;
                    screen_draw(state);
                }
            }
        }
    }
}
