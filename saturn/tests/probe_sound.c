/* SPDX-License-Identifier: MPL-2.0 */
/* A first-read program for test_player.py: it leaves a looping 441 Hz tone on slot 0, then calls SYS_EXECDMP. */
#define R16(a) (*(volatile unsigned short *)(a))
#define TVSTAT R16(0x25F80004)
#define SLOT0(off) R16(0x25B00000 + (off))

void probe_main(void)
{
    unsigned int i;
    for (i = 0; i < 100; i++)
        R16(0x25A10000 + 2 * i) = i < 50 ? 0x3000 : 0xD000;
    SLOT0(0x02) = 0;                    /* the samples at 0x10000 of sound RAM */
    SLOT0(0x04) = 0;
    SLOT0(0x06) = 99;
    SLOT0(0x08) = 0x001F;               /* full attack at once */
    SLOT0(0x0A) = 0x001F;
    SLOT0(0x0C) = 0;
    SLOT0(0x0E) = 0;
    SLOT0(0x10) = 0;
    SLOT0(0x12) = 0;
    SLOT0(0x16) = 0xE000;               /* direct output */
    R16(0x25B00400) = 0x020F;
    SLOT0(0x00) = 0x1821;               /* key on, looping, sample address bit 16 */
    for (i = 0; i < 200; i++) {
        while (TVSTAT & 8) {}
        while (!(TVSTAT & 8)) {}
    }
    (*(void (**)(void))0x0600026C)();
}
