/* SPDX-License-Identifier: MPL-2.0 */
/* The audio CD player: the drive plays, the SCSP's CD input carries it to the output, and our own page shows the
 * track and the time. The sound CPU stays held. */

#define SCSP_SLOT(n, off) R16(0x25B00000 + (n) * 0x20 + (off))
#define SLOT_SEND 0x16                  /* direct and effect send levels and pans */
#define CD_LEFT_SLOT 16
#define CD_RIGHT_SLOT 17
#define CD_PLAY 3
#define FRAMES_A_SECOND 75              /* sectors */
#define SETTLE 20                       /* frames after a command before the drive's report is followed */

/* Silence, as a program that called the screen may not have left it: every slot keyed off and sent nowhere. */
static void sound_off(void)
{
    u32 n;
    SCSP_MVOL = SCSP_MEM4MB;            /* volume 0 */
    for (n = 0; n < 32; n++) {
        SCSP_SLOT(n, 0) = 0;
        SCSP_SLOT(n, SLOT_SEND) = 0;
    }
    SCSP_SLOT(0, 0) = 0x1000;           /* take the key bits */
}

static void sound_on(void)
{
    SCSP_SLOT(CD_LEFT_SLOT, SLOT_SEND) = 0x00FF;
    SCSP_SLOT(CD_RIGHT_SLOT, SLOT_SEND) = 0x00EF;
    SCSP_MVOL = SCSP_MEM4MB | 15;
}

static u32 toc_first(void)
{
    return R8(CD_TOC + TOC_FIRST * 4 + 1);
}

static u32 toc_fad(u32 entry)
{
    return R32(CD_TOC + entry * 4) & 0x00FFFFFF;
}

static u32 track_start(u32 track)
{
    return toc_fad(track - 1);
}

static u32 track_end(u32 track, u32 last)
{
    return toc_fad(track == last ? TOC_LEAD_OUT : track);
}

/* Where playing from `track` stops: the first data track after it, else the lead-out. */
static u32 play_end(u32 track, u32 last)
{
    for (; track <= last; track++)
        if (!toc_is_audio(track))
            return track_start(track);
    return toc_fad(TOC_LEAD_OUT);
}

static void play_track(u32 track, u32 last)
{
    u32 fad = track_start(track), count = play_end(track, last) - fad;
    CD_HIRQ = (u16)~HIRQ_PEND;
    cd_cmd(0x1080 | hi16(fad), fad & 0xFFFF, 0x0080 | hi16(count), count & 0xFFFF, 0, 0);
}

static char *put_time(char *p, u32 sectors)
{
    u32 seconds = udiv(sectors, FRAMES_A_SECOND), minutes = udiv(seconds, 60);
    p = put_number(p, minutes, 2);
    *p++ = ':';
    return put_number(p, seconds - minutes * 60, 2);
}

enum { PLAYER_STOPPED, PLAYER_PLAYING, PLAYER_PAUSED };

/* The time first: it is what changes while playing, and drawn at the start of V-Blank it is never seen half done. */
static void player_draw(u32 track, u32 last, u32 at, int mode)
{
    static const char *const states[3] = { "Stopped", "Playing", "Paused" };
    char line[32], *p = put_time(line, at);
    p = put_text(p, " / ");
    p = put_time(p, track_end(track, last) - track_start(track));
    *p = 0;
    wait_vblank_start();
    text(80, line, INK_TEXT);
    p = put_text(line, "Disc ");
    p = put_time(p, toc_fad(TOC_LEAD_OUT) - track_start(toc_first()));      /* every track, a data track included */
    *p = 0;
    text(44, line, INK_TEXT);
    p = put_text(line, "Track ");
    p = put_number(p, track, 2);
    p = put_text(p, " of ");
    p = put_number(p, last, 2);
    *p = 0;
    text(64, line, INK_TEXT);
    text(100, states[mode], INK_ACCENT);
}

/* The page, until B or until the disc is taken out. Leaving it stops the music. */
static void player_page(u32 held)
{
    u32 first = toc_first(), last = R8(CD_TOC + TOC_LAST * 4 + 1);
    u32 track = first, at = 0, f = 0, wait = 0, settle = 0;
    int mode = PLAYER_STOPPED;
    clear_screen();
    text(16, "Music disc", INK_TEXT);
    text(176, "A Play/Pause  C Stop  B Back", INK_TEXT);
    text(212, "Left Previous  Right Next", INK_TEXT);
    player_draw(track, last, at, mode);
    for (;;) {
        u32 fresh = page_input(&held, &f), redraw = 0;
        if (fresh & PAD_B)
            break;
        if (fresh & (PAD_A | PAD_START)) {
            if (mode == PLAYER_PLAYING) {
                cd_cmd(0x11FF, 0xFFFF, 0, 0, 0, 0);                     /* pause: a seek to nowhere */
                mode = PLAYER_PAUSED;
            } else {
                sound_on();
                if (mode == PLAYER_PAUSED)
                    cd_cmd(0x10FF, 0xFFFF, 0xFFFF, 0xFFFF, 0, 0);       /* resume */
                else
                    play_track(track, last);
                mode = PLAYER_PLAYING;
            }
            settle = SETTLE;
            redraw = 1;
        }
        if ((fresh & PAD_C) && mode != PLAYER_STOPPED) {
            cd_cmd(0x1100, 0, 0, 0, 0, 0);                              /* stop: a seek to 0 */
            mode = PLAYER_STOPPED;
            at = 0;
            redraw = 1;
        }
        if (fresh & (PAD_LEFT | PAD_RIGHT)) {
            u32 step = fresh & PAD_RIGHT ? 1 : 0, tries;
            for (tries = first; tries <= last; tries++) {               /* the next audio track round the disc */
                track = step ? (track >= last ? first : track + 1) : (track <= first ? last : track - 1);
                if (toc_is_audio(track))
                    break;
            }
            at = 0;
            if (mode != PLAYER_STOPPED) {
                sound_on();
                play_track(track, last);
                mode = PLAYER_PLAYING;
                settle = SETTLE;
            }
            redraw = 1;
        }
        if (settle)
            settle--;
        if (++wait >= 4) {
            struct cdr r;
            int s = cd_cmd(0x0000, 0, 0, 0, 0, &r);
            wait = 0;
            if (s >= 0 && ((s & 0x0F) == CD_OPEN || (s & 0x0F) == CD_NODISC))
                break;
            if (s >= 0 && mode == PLAYER_PLAYING && !settle) {
                if ((s & 0x0F) == CD_PLAY) {
                    u32 now = r.r2 & 0xFF, fad = (r.r3 & 0xFF) << 16 | r.r4;
                    if (now >= first && now <= last && fad >= track_start(now)) {
                        u32 t = fad - track_start(now);
                        redraw |= now != track || udiv(t, FRAMES_A_SECOND) != udiv(at, FRAMES_A_SECOND);   /* only what shows */
                        track = now;
                        at = t;
                    }
                } else if (CD_HIRQ & HIRQ_PEND) {                       /* the last track has ended */
                    mode = PLAYER_STOPPED;
                    track = first;
                    at = 0;
                    redraw = 1;
                }
            }
        }
        if (redraw)
            player_draw(track, last, at, mode);
    }
    if (mode != PLAYER_STOPPED)
        cd_cmd(0x1100, 0, 0, 0, 0, 0);
    sound_off();
}
