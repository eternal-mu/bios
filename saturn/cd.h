/* SPDX-License-Identifier: MPL-2.0 */
/* The CD block: commands, the status report, sector reads and the block's own file system.
 * Every wait calls poll_frame() (bios.c), so the boot animation runs while the drive works and waits are bounded in frames. */

#define CD_HIRQ R16(0x25890008)
#define CD_HIRQMASK R16(0x2589000C)
#define CD_CR1 R16(0x25890018)
#define CD_CR2 R16(0x2589001C)
#define CD_CR3 R16(0x25890020)
#define CD_CR4 R16(0x25890024)
#define CD_DATA R32(0x25818000)
#define CD_DATA16 R16(0x25898000)     /* the same FIFO at its mirror, a word at a time */

#define HIRQ_CMOK 0x0001
#define HIRQ_DRDY 0x0002
#define HIRQ_CSCT 0x0004
#define HIRQ_BFUL 0x0008
#define HIRQ_PEND 0x0010
#define HIRQ_DCHG 0x0020
#define HIRQ_ESEL 0x0040
#define HIRQ_EHST 0x0080
#define HIRQ_EFLS 0x0200

#define CD_BUSY 0
#define CD_OPEN 6
#define CD_NODISC 7
#define CD_REJECTED 0xFF
#define CD_WAIT 0x80

#define FAD_BASE 150
#define CD_FRAMES 600          /* ten seconds: longer than a spin-up and a seek */

static int poll_frame(void);

struct cdr {
    u32 r1, r2, r3, r4;
};

static int cd_wait(u32 bits, u32 frames)
{
    u32 spins;
    for (spins = 0; spins < 0x2000000; spins++) {
        if ((CD_HIRQ & bits) == bits)
            return 1;
        if (poll_frame() && !--frames)
            return 0;
    }
    return 0;
}

/* One command: CR4 is written last and read last. `end` are the flags beyond CMOK to wait for. Returns the response's status byte, or -1. */
static int cd_cmd(u32 c1, u32 c2, u32 c3, u32 c4, u32 end, struct cdr *out)
{
    struct cdr r;
    u32 tries, status = CD_WAIT;
    for (tries = 0; tries < 60 && status != CD_REJECTED && (status & CD_WAIT); tries++) {
        if (tries)
            while (!poll_frame()) {}
        if (!cd_wait(HIRQ_CMOK, CD_FRAMES))
            return -1;
        CD_HIRQ = (u16)~(HIRQ_CMOK | end);
        CD_CR1 = c1;
        CD_CR2 = c2;
        CD_CR3 = c3;
        CD_CR4 = c4;
        if (!cd_wait(HIRQ_CMOK, CD_FRAMES))
            return -1;
        r.r1 = CD_CR1;
        r.r2 = CD_CR2;
        r.r3 = CD_CR3;
        r.r4 = CD_CR4;
        status = r.r1 >> 8;
    }
    if (out)
        *out = r;
    if (status == CD_REJECTED || (status & CD_WAIT))
        return -1;
    if (end && !cd_wait(end, CD_FRAMES))
        return -1;
    return (int)status;
}

/* Every command first waits for the previous one's CMOK. A program that cleared the flag with nothing outstanding would hold each of them
 * up for ten seconds, so a plain status request, written without that wait, raises it again. No CD interrupts, as at power-on. */
static void cd_recover(void)
{
    CD_HIRQMASK = 0;
    if (cd_wait(HIRQ_CMOK, 10))
        return;
    CD_CR1 = 0;
    CD_CR2 = 0;
    CD_CR3 = 0;
    CD_CR4 = 0;
    cd_wait(HIRQ_CMOK, CD_FRAMES);
    (void)CD_CR4;
}

/* The drive's state once it is no longer busy. */
static u32 cd_state(void)
{
    u32 frames = CD_FRAMES;
    struct cdr r;
    for (;;) {
        int s = cd_cmd(0x0000, 0, 0, 0, 0, &r);
        if (s >= 0 && (s & 0x0F) != CD_BUSY)
            return s & 0x0F;
        while (!poll_frame()) {}
        if (!--frames)
            return CD_NODISC;
    }
}

/* The table of contents: 99 track entries of a control byte and a FAD, then the first and last track numbers and the lead-out. */
#define TOC_FIRST 99
#define TOC_LAST 100
#define TOC_LEAD_OUT 101

static int toc_is_audio(u32 track)
{
    return !(R8(CD_TOC + (track - 1) * 4) & 0x40);
}

/* Takes `bytes` of an open transfer to dst (any alignment, none when bytes is 0) after reading `words` longwords from the port. */
static void cd_take(u32 words, u32 dst, u32 bytes)
{
    u32 i;
    for (i = 0; i < words; i++) {
        u32 v = CD_DATA;
        if (bytes >= 4 && !(dst & 3)) {
            R32(dst) = v;
            dst += 4;
            bytes -= 4;
        } else {
            u32 k;
            for (k = 0; k < 4 && bytes; k++, bytes--) {
                R8(dst++) = v >> 24;
                v <<= 8;
            }
        }
    }
}

/* `words` 16-bit words of an open transfer to dst (word aligned). The second core we run serves the table of contents and the file
 * information to no other width: read 32 bits at a time they come back as zeros, and a music disc is not seen as one. */
static void cd_take16(u32 dst, u32 words)
{
    u32 i;
    for (i = 0; i < words; i++)
        R16(dst + 2 * i) = CD_DATA16;
}

/* Closes a data transfer. */
static int cd_end(u32 end)
{
    return cd_cmd(0x0600, 0, 0, 0, end, 0) >= 0;
}

/* Before any read: the block is emptied, set to 2048-byte sectors, the disc authenticated and the drive connected. */
static int cd_prepare(void)
{
    struct cdr r;
    if (cd_cmd(0x7500, 0, 0, 0, HIRQ_EFLS, 0) < 0)
        return 0;
    cd_end(0);
    cd_cmd(0x0100, 0, 0, 0, 0, 0);
    cd_cmd(0x6700, 0, 0, 0, 0, 0);
    if (cd_cmd(0x48FC, 0, 0, 0, HIRQ_ESEL, 0) < 0 || cd_cmd(0x6000, 0, 0, 0, HIRQ_ESEL, 0) < 0)
        return 0;
    if (cd_cmd(0x0200, 0, 0, 0, HIRQ_DRDY, 0) < 0)
        return 0;
    cd_take16(CD_TOC, 204);
    cd_end(0);
    cd_cmd(0x0300, 0, 0, 0, 0, 0);
    cd_cmd(0x0301, 0, 0, 0, 0, 0);
    /* When the result is not 4, the header check decides. */
    cd_cmd(0xE000, 0, 0, 0, HIRQ_EFLS, 0);
    cd_cmd(0xE100, 0, 0, 0, 0, &r);
    cd_cmd(0x0400, 0, 0, 0x050F, 0, 0);
    if (cd_cmd(0x3000, 0, 0, 0, HIRQ_ESEL, 0) < 0)
        return 0;
    cd_cmd(0x0300, 0, 0, 0, 0, 0);
    cd_cmd(0x0301, 0, 0, 0, 0, 0);
    return 1;
}

static u32 cd_count(void)
{
    struct cdr r;
    return cd_cmd(0x5100, 0, 0, 0, 0, &r) < 0 ? 0 : r.r4;
}

/* Takes `n` sectors from partition 0, keeping the first `bytes` of them at dst. */
static int cd_fetch(u32 n, u32 dst, u32 bytes)
{
    u32 i;
    if (cd_cmd(0x6300, 0, 0, n, HIRQ_DRDY, 0) < 0)
        return 0;
    for (i = 0; i < n; i++) {
        u32 take = bytes > 2048 ? 2048 : bytes;
        cd_take(512, dst, take);
        dst += take;
        bytes -= take;
        poll_frame();
    }
    return cd_end(HIRQ_EHST);
}

/* Plays `count` sectors (at most 200, the block's buffer) from logical sector `lsn` into partition 0 and takes them. */
static int cd_read(u32 lsn, u32 count, u32 dst)
{
    u32 fad = lsn + FAD_BASE, frames = CD_FRAMES;
    if (cd_cmd(0x4800, 0, 0, 0, HIRQ_ESEL, 0) < 0)
        return 0;
    /* 0x80 in the high byte of a position marks it as a FAD; the end of a FAD play is a sector count. */
    if (cd_cmd(0x1080 | hi16(fad), fad & 0xFFFF, 0x0080, count, 0, 0) < 0)
        return 0;
    /* The count, not the play-end flag, says when the sectors are in: after a return from the screen one of the cores we run has been
     * seen never to raise the flag for this read. */
    while (cd_count() < count) {
        while (!poll_frame()) {}
        if (!--frames)
            return 0;
    }
    return cd_fetch(count, dst, shl11(count));
}

/* The 1st READ file through the block's file system: identifier 2, the first entry of the root directory. */
static int cd_load_first_file(u32 dst, u32 limit)
{
    struct cdr r;
    u32 size, attr, frames = CD_FRAMES, done = 0;
    u16 info[6];                                /* the position, the size, then unit, gap, number and attributes */
    if (cd_cmd(0x7000, 0, 0x00FF, 0xFFFF, HIRQ_EFLS, 0) < 0)
        return 0;
    cd_cmd(0x7200, 0, 0, 0, 0, 0);
    if (cd_cmd(0x7300, 0, 0, 2, HIRQ_DRDY, &r) < 0)
        return 0;
    cd_take16((u32)info, 6);
    size = (u32)info[2] << 16 | info[3];
    attr = info[5] & 0xFF;
    cd_end(0);
    if ((attr & 2) || size > limit)
        return 0;
    if (cd_cmd(0x4800, 0, 0, 0, HIRQ_ESEL, 0) < 0 || cd_cmd(0x7400, 0, 0, 2, 0, 0) < 0)
        return 0;
    while (done < size) {
        u32 n = cd_count(), bytes, left = size - done;
        if (!n) {
            while (!poll_frame()) {}
            if (!--frames)
                return 0;
            continue;
        }
        frames = CD_FRAMES;
        bytes = shl11(n);
        if (bytes > left)
            bytes = left;
        if (!cd_fetch(n, dst + done, bytes))
            return 0;
        done += bytes;
    }
    cd_cmd(0x7500, 0, 0, 0, HIRQ_EFLS, 0);
    return 1;
}

/* The last command before the program: a software reset of the block. */
static void cd_leave(void)
{
    cd_cmd(0x0401, 0, 0, 0, HIRQ_ESEL, 0);
}
