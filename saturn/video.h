/* SPDX-License-Identifier: MPL-2.0 */
/* The boot picture and the screen's text: VDP2 NBG0 as a 512x256, 16-colour bitmap over the back screen, 320x224 shown.
 * Colour indexes: 0 clear (back screen), 3 text, 4 accent; the rest of the 16 hold the boot picture, which gen_boot.py bakes from branding/ as
 * rectangles of this bitmap. */

#define INK_TEXT 3
#define INK_ACCENT 4

#define BACK_COLOUR_AT 0x1FFFE

/* The waits below poll the frame, so a running boot animation goes on through them. */
static int poll_frame(void);

static void wait_vblank_start(void)
{
    u32 i;
    for (i = 0; i < 0x200000 && (VDP2_TVSTAT & TVSTAT_VBLANK); i++)
        poll_frame();
    for (i = 0; i < 0x200000 && !(VDP2_TVSTAT & TVSTAT_VBLANK); i++)
        poll_frame();
}

static void wait_display(void)
{
    u32 i;
    wait_vblank_start();
    for (i = 0; i < 0x200000 && (VDP2_TVSTAT & TVSTAT_VBLANK); i++)
        poll_frame();
}

static void pixel(u32 x, u32 y, u32 ink)
{
    volatile u16 *p = (volatile u16 *)(VDP2_VRAM + y * 256 + ((x >> 1) & ~1u));
    u16 v = *p;
    switch (x & 3) {                 /* four dots a word, the left one on top; no variable shifts on the SH-2 */
    case 0: v = (v & 0x0FFF) | (ink << 12); break;
    case 1: v = (v & 0xF0FF) | (ink << 8); break;
    case 2: v = (v & 0xFF0F) | (ink << 4); break;
    default: v = (v & 0xFFF0) | ink; break;
    }
    *p = v;
}

static void fill(u32 x, u32 y, u32 w, u32 h, u32 ink)
{
    u32 i, j;
    for (j = 0; j < h; j++)
        for (i = 0; i < w; i++)
            pixel(x + i, y + j, ink);
}

/* Copies rows of one rectangle of the picture, {x, y, width, height, first word}: x and width are multiples of 4 dots, so whole words. */
static void blit_rows(u32 id, u32 row, u32 end)
{
    const unsigned int *r = art_rects[id];
    const u16 *from = art_pixels + r[4] + row * (r[2] >> 2);
    u32 i;
    for (; row < end && row < r[3]; row++) {
        volatile u16 *to = (volatile u16 *)(VDP2_VRAM + (r[1] + row) * 256 + (r[0] >> 1));
        for (i = 0; i < r[2] >> 2; i++)
            *to++ = *from++;
    }
}

static void blit(u32 id)
{
    blit_rows(id, 0, art_rects[id][3]);
}

static void video_init(void)
{
    u32 i;
    VDP2(0x00) = 0x0000;                               /* TVMD: display off while setting up */
    VDP2(0x02) = 0;                                    /* EXTEN */
    VDP2(0x06) = 0;                                    /* VRSIZE */
    VDP2(0x0E) = 0;                                    /* RAMCTL: colour RAM mode 0 */
    VDP2(0x10) = 0x44EE;                               /* CYCA0: NBG0 dot reads, the rest free for the CPU */
    VDP2(0x12) = 0xEEEE;
    for (i = 0x14; i <= 0x1E; i += 2)
        VDP2(i) = 0xEEEE;
    VDP2(0x20) = 0;
    VDP2(0x22) = 0;                                    /* MZCTL */
    VDP2(0x28) = 0x0002;                               /* CHCTLA: NBG0 bitmap, 512x256, 16 colours */
    VDP2(0x2A) = 0;
    VDP2(0x2C) = 0;                                    /* BMPNA */
    VDP2(0x3C) = 0;                                    /* MPOFN */
    VDP2(0x70) = 0; VDP2(0x72) = 0;                    /* NBG0 scroll */
    VDP2(0x74) = 0; VDP2(0x76) = 0;
    VDP2(0x78) = 1; VDP2(0x7A) = 0;                    /* NBG0 zoom 1.0 */
    VDP2(0x7C) = 1; VDP2(0x7E) = 0;
    VDP2(0x88) = 1; VDP2(0x8A) = 0;                    /* NBG1 zoom 1.0, for programs that do not set it */
    VDP2(0x8C) = 1; VDP2(0x8E) = 0;
    VDP2(0x9A) = 0;                                    /* SCRCTL */
    VDP2(0xD0) = 0;                                    /* windows off */
    VDP2(0xD2) = 0; VDP2(0xD4) = 0; VDP2(0xD6) = 0;
    VDP2(0xE0) = 0;                                    /* SPCTL */
    VDP2(0xE2) = 0;
    VDP2(0xE4) = 0;                                    /* CRAOFA */
    VDP2(0xE8) = 0; VDP2(0xEA) = 0; VDP2(0xEC) = 0;    /* no line colour, no colour calculation */
    VDP2(0xF0) = 0; VDP2(0xF2) = 0; VDP2(0xF4) = 0; VDP2(0xF6) = 0;   /* sprites: priority 0, not shown */
    VDP2(0xF8) = 0x0006;                               /* NBG0 priority */
    VDP2(0xFA) = 0; VDP2(0xFC) = 0;
    VDP2(0x110) = 0;                                   /* CLOFEN: no colour offset */
    for (i = 0; i < 0x10000; i += 4)
        R32(VDP2_VRAM + i) = 0;
    R16(VDP2_VRAM + BACK_COLOUR_AT) = COL_BACK;
    VDP2(0xAC) = (BACK_COLOUR_AT >> 17) & 7;           /* BKTAU, single colour */
    VDP2(0xAE) = (BACK_COLOUR_AT >> 1) & 0xFFFF;
    for (i = 0; i < 16; i++)
        R16(VDP2_CRAM + 2 * i) = art_palette[i];
    VDP2(0x20) = 0x0001;                               /* BGON: NBG0, colour 0 clear */
    for (i = 0; i < 0x200000 && !(VDP2_TVSTAT & TVSTAT_VBLANK); i++) {}   /* the display bit goes on in V-blank */
    VDP2(0x00) = 0x8000;                               /* display on, 320x224 non-interlace */
}

/* The rectangles that change in the startup's frames `from` to `to` - 1. */
static void anim_frames(int pal, u32 from, u32 to)
{
    const u16 *upto = pal ? art_upto_pal : art_upto_ntsc, *draw = pal ? art_draw_pal : art_draw_ntsc;
    u32 i;
    for (i = upto[from]; i < upto[to]; i++)
        blit(draw[i]);
}

/* The finished picture at once: the ground, then the bars and the word on it. */
static void draw_finished(void)
{
    u32 i;
    for (i = 0; i < ART_FINISHED; i++)
        blit(art_finished[i]);
}

static void text(u32 y, const char *s, u32 ink)
{
    u32 n = 0, r, x, left;
    while (s[n])
        n++;
    left = (320 - n * 8) / 2;          /* a multiple of 4: four dots make a word, the left one on top */
    /* Each word is written once, with what it ends as: a line drawn again never shows a blank one, and it is quick enough for V-Blank. */
    for (r = 0; r < 8; r++) {
        volatile u16 *p = (volatile u16 *)(VDP2_VRAM + (y + r) * 256);
        for (x = 0; x < 320; x += 4) {
            u32 at = x - left, dots = 0;
            if (at < n * 8) {
                u32 ch = (u8)s[at >> 3];
                if (ch >= FONT_FIRST && ch <= FONT_LAST)
                    dots = font[(ch - FONT_FIRST) * 8 + r];
                dots = at & 4 ? dots & 15 : dots >> 4;
            }
            *p++ = (dots & 8 ? ink << 12 : 0) | (dots & 4 ? ink << 8 : 0) | (dots & 2 ? ink << 4 : 0) | (dots & 1 ? ink : 0);
        }
    }
}
