/* SPDX-License-Identifier: MPL-2.0
 *
 * Open Neo Geo BIOS: register, memory and variable names. Written from the public Neo Geo development wiki and
 * Public documentation facts only; no vendor BIOS code or data.
 */
/* 68000 map */
	.equ WORKRAM,        0x100000
	.equ STACKTOP,       0x10F300
	.equ BACKUP,         0xD00000
	.equ PALRAM,         0x400000

/* hardware registers */
	.equ REG_P1CNT,      0x300000      /* P1 buttons (active low) */
	.equ REG_WATCHDOG,   0x300001      /* any byte write kicks the watchdog */
	.equ REG_SOUND,      0x320000      /* sound command out / reply in */
	.equ REG_STATUS_A,   0x320001      /* coin, service, RTC bits (active low) */
	.equ REG_P2CNT,      0x340000
	.equ REG_STATUS_B,   0x380000      /* start/select (active low), memory card status */
	.equ REG_POUTPUT,    0x380001
	.equ REG_CRDBANK,    0x380011
	.equ REG_SLOT,       0x380021
	.equ REG_LEDLATCH,   0x380031
	.equ REG_LEDDATA,    0x380041
	.equ REG_RTCCTRL,    0x380051
	.equ REG_RESETCC1,   0x380065
	.equ REG_RESETCC2,   0x380067
	.equ REG_VRAMADDR,   0x3C0000
	.equ REG_VRAMRW,     0x3C0002
	.equ REG_VRAMMOD,    0x3C0004
	.equ REG_LSPCMODE,   0x3C0006
	.equ REG_IRQACK,     0x3C000C

/* system latches (a write to either side of a pair flips it; data ignored) */
	.equ LATCH_SWPBIOS,  0x3A0003
	.equ LATCH_SWPROM,   0x3A0013
	.equ LATCH_CRDUNLK1, 0x3A0005     /* pair 05/15 */
	.equ LATCH_CRDLOCK1, 0x3A0015
	.equ LATCH_CRDLOCK2, 0x3A0007     /* pair 07/17 */
	.equ LATCH_CRDUNLK2, 0x3A0017
	.equ LATCH_CRDREGSEL,0x3A0009     /* pair 09/19 */
	.equ LATCH_CRDNORMAL,0x3A0019
	.equ LATCH_BRDFIX,   0x3A000B     /* pair 0B/1B: board (BIOS) fix ROM / cartridge fix ROM */
	.equ LATCH_CRTFIX,   0x3A001B
	.equ LATCH_SRAMLOCK, 0x3A000D     /* pair 0D/1D: backup RAM lock / unlock */
	.equ LATCH_SRAMUNLK, 0x3A001D
	.equ LATCH_PALBANK1, 0x3A000F     /* pair 0F/1F */
	.equ LATCH_PALBANK0, 0x3A001F

/* cartridge header */
	.equ HDR_MAGIC,      0x000100
	.equ HDR_NGH,        0x000108
	.equ HDR_BKPTR,      0x00010E
	.equ HDR_BKSIZE,     0x000112
	.equ HDR_EYECATCH,   0x000114
	.equ HDR_DIP_JP,     0x000116
	.equ HDR_DIP_US,     0x00011A
	.equ HDR_DIP_EU,     0x00011E
	.equ HDR_USER,       0x000122
	.equ SECURITY_LEN,   122          /* bytes summed at HDR_SECURITY */
	.equ HDR_SUM,        0xE5A9949D   /* the sum the cart header check expects: per 16-bit word, rol.l #5 then add */
	.equ HDR_SECURITY,   0x000182   /* long: address of the cartridge's header block that SECURITY_LEN bytes are summed from */
	.equ HDR_PLAYER_START, 0x000128
	.equ HDR_DEMO_END,   0x00012E
	.equ HDR_COIN_SOUND, 0x000134

/* BIOS RAM: interface variables (wiki names) */
	.equ BIOS_SYSTEM_MODE,  0x10FD80
	.equ BIOS_SYSRET_STATUS,0x10FD81
	.equ BIOS_MVS_FLAG,     0x10FD82
	.equ BIOS_COUNTRY_CODE, 0x10FD83
	.equ BIOS_GAME_DIP,     0x10FD84
	.equ BIOS_P1STATUS,     0x10FD94
	.equ BIOS_STATCURNT,    0x10FDAC
	.equ BIOS_STATCHANGE,   0x10FDAD
	.equ BIOS_USER_REQUEST, 0x10FDAE
	.equ BIOS_USER_MODE,    0x10FDAF
	.equ BIOS_CREDIT_DEC1,  0x10FDB0
	.equ BIOS_CREDIT_DEC2,  0x10FDB1
	.equ BIOS_START_FLAG,   0x10FDB4
	.equ BIOS_MESS_POINT,   0x10FDBE
	.equ BIOS_MESS_BUSY,    0x10FDC2
	.equ BIOS_CARD_COMMAND, 0x10FDC4
	.equ BIOS_CARD_ANSWER,  0x10FDC6
	.equ BIOS_CARD_START,   0x10FDC8
	.equ BIOS_CARD_SIZE,    0x10FDCC
	.equ BIOS_CARD_FCB,     0x10FDCE
	.equ BIOS_CARD_SUB,     0x10FDD0
	.equ BIOS_YEAR,         0x10FDD2
	.equ BIOS_MONTH,        0x10FDD3
	.equ BIOS_DAY,          0x10FDD4
	.equ BIOS_WEEKDAY,      0x10FDD5
	.equ BIOS_HOUR,         0x10FDD6
	.equ BIOS_MINUTE,       0x10FDD7
	.equ BIOS_SECOND,       0x10FDD8
	.equ BIOS_DEVMODE,      0x10FE80
	.equ BIOS_FRAME_COUNTER,0x10FE88
	.equ BIOS_TITLE_MODE,   0x10FEC5
	.equ BIOS_MESS_SP,      0x10FEC6   /* long: MESS_OUT call-stack pointer */
	.equ MESS_STACK,        0x10FECA   /* MESS_OUT call stack: eight return longs */
	.equ BIOS_TIMER_SEC,    0x10FDDA   /* start-compulsion timer: BCD seconds, then frames (binary, 0-59) */
	.equ BIOS_TIMER_FRM,    0x10FDDB
	.equ BIOS_CFLAG,        0x10FEE0   /* cleared by CREDIT_DOWN */
	.equ BIOS_GATE,         0x10FEE1   /* SYSTEM_IO calls left before coins and Start are processed ($FF: not yet) */
	.equ MESS_BUFFER,       0x10FF00

/* private variables (this BIOS only; $10FE90-$10FEBE is free in the wiki's table) */
	.equ V_TICK,            0x10FE90   /* long: vblank ticks counted by the boot vblank routine */
	.equ V_STATE,           0x10FE94   /* byte: USER sequence state */
	.equ V_BKENT,           0x10FE96   /* long: address of this game's backup RAM directory entry, 0 if none */
	.equ V_NEWGAME,         0x10FE9A   /* byte: 1 when the directory entry was just created (request 0 needed) */
	.equ V_COIN,            0x10FE9C   /* byte: coin switch levels seen by the last SYSTEM_IO */
	.equ V_MADDR,           0x10FEA0   /* word: MESS_OUT's remembered VRAM address */
	.equ V_STARTED,         0x10FEA2   /* byte: MVS, user mode 2 or 3: a Start was already accepted (later presses are ignored) */
	.equ V_PLAYERS,         0x10FEA3   /* byte: the players of the Start being handled (kept across the cartridge's callback) */
	.equ V_SIOTICK,         0x10FEA4   /* byte: SYSTEM_IO calls since the last tick term (every ninth call is longer) */
	.equ V_COINCALL,        0x10FEA5   /* byte: MVS, a coin was taken in this SYSTEM_IO call: it returns Z */
	.equ V_TICKPEND,        0x10FEA6   /* byte: MVS, a tick wrap computed the seconds and compulsion_commit has not written them yet */
	.equ V_TICKSEC,         0x10FEA7   /* byte: the seconds that compulsion_commit writes */
	.equ V_ABORT,           0x10FEA8   /* byte: MVS, the title abort is pending: the next SYSTEM_INT1 does the whole clear and enters request 3 */
	.equ V_PULSE,           0x10FEA9   /* byte: MVS, the coin-pulse byte: $1F from the coin call, one less per SYSTEM_IO body run */
	.equ V_PENTRY,          0x10FEAA   /* byte: MVS, V_PULSE as this SYSTEM_IO run was entered with (the length terms read it after the body) */
	.equ V_CLK,             0x10FEAB   /* byte: the play clock's frame counter less one: 59 down to 0, then the 60-run tick */
	.equ V_HANDSHORT,       0x10FEAC   /* byte: the next launch skips its hand-off spin (the title abort) */
	.equ V_INT1_BUSY,       0x10FE8C   /* byte: SYSTEM_INT1's work flag, cleared at the end of every run that did the work */
	.equ BIOS_INT1_SKIP,    0x10FEE3   /* byte: non-zero makes SYSTEM_INT1 skip MESS_OUT and the SYSTEM_IO body (wiki) */
	.equ V_INT1_TICK,       0x10FEE4   /* byte: +1 at the end of every SYSTEM_INT1 */
	.equ V_SAVE,            0x10F400   /* 48 bytes: the registers a call keeps for its caller. BIOS RAM, never the cartridge's stack */
	.equ V_SAVE2,           0x10F430   /* 8 bytes: a second, nested save */

/* tuning (a build define overrides each) */
	/* SYSTEM_IO's length is a sum of terms, one spin pass = 10 cycles: SIO_PAD passes in the steady state,
	 * SIO_SKIP fewer while the countdown byte runs (the coin and Start handlers are skipped), SIO_ODD fewer on a call
	 * of odd parity, SIO_CREDIT more with a credit held in attract mode (long block only), SIO_TICK more on every ninth call (MVS only). */
	.ifndef SIO_PAD
	.ifdef MVS
	.equ SIO_PAD,           239        /* the pulse, clock and credit tests of the run cost 70 cycles net; this is the pad after them */
	.else
	.equ SIO_PAD,           119
	.endif
	.endif
	.ifndef PULSE_LOW
	.equ PULSE_LOW,         6          /* MVS: a pulse byte below $10: a fixed term (the term's own tests cost 48 cycles) */
	.endif
	.ifndef PULSE_SKIP
	.equ PULSE_SKIP,        19         /* MVS: bit 4 of the pulse byte set: a fixed term, and at status 2 PULSE_SKIP2 more */
	.endif
	.ifndef PULSE_SKIP2
	.equ PULSE_SKIP2,       7
	.endif
	.ifndef CLK_TICK
	.equ CLK_TICK,          3          /* MVS: the 60-run clock tick, with its tests and a nop (the call length stays fixed) */
	.endif
	.ifndef CLK_INIT
	.equ CLK_INIT,          59         /* MVS: the counter's value at reset */
	.endif
	.ifndef SIO_NEG
	.equ SIO_NEG,           3          /* MVS: a negative countdown skips the short path too (26 cycles) */
	.endif
	/* MVS: the spin is split around the timer's commit: SIO_TAIL passes (10 cycles each) after it.
	 * SIO_PAD is 8 passes less than before the split: the commit and the split cost 80 cycles. */
	.ifndef SIO_TAIL
	.equ SIO_TAIL,          30
	.endif
	.ifndef SIO_SKIP
	.ifdef MVS
	.equ SIO_SKIP,          31
	.else
	.equ SIO_SKIP,          9
	.endif
	.endif
	.ifndef SIO_ODD
	.equ SIO_ODD,           2
	.endif
	.ifndef SIO_CREDIT
	.equ SIO_CREDIT,        -2         /* with a credit held the run is 20 cycles shorter than the path without one: the credit term's own tests cost 68 cycles and the long block is fixed, so the pad is negative */
	.endif
	.ifndef START_TAIL
	.equ START_TAIL,        6          /* AES: spin passes after the PLAYER_START callback (the call's tail is 112 cycles) */
	.endif
	.ifndef SIO_TICK
	.equ SIO_TICK,          3          /* +60 with the tests and a nop */
	.endif
	/* SYSTEM_INT1 = the SYSTEM_IO body plus the rest of the handler; INT1_PAD spin
	 * passes (10 cycles each) make up what the handler's own instructions do not spend */
	.ifndef INT1_PAD
	.ifdef MVS
	.equ INT1_PAD,          12
	.else
	.equ INT1_PAD,          15
	.endif
	.endif
	/* MESS_OUT: nops (4 cycles each) that bring the per-command segments to the specified lengths: MO_INL_PAD in front of an
	 * end-code data group (code 7 and 4), MO_GAP_PAD between two records, MO_EMPTY_PAD in the empty call (210 cycles), MO_TEXT_PAD in
	 * the two-row text (320 + 84 a character) */
	.ifndef MO_INL_PAD
	.equ MO_INL_PAD,        6
	.endif
	.ifndef MO_BUSY_PAD
	.equ MO_BUSY_PAD,       0          /* nops (4 cycles each) at the end of a busy MESS_OUT call */
	.endif
	.ifndef MO_GAP_PAD
	.equ MO_GAP_PAD,        3
	.endif
	.ifndef MO_EMPTY_PAD
	.equ MO_EMPTY_PAD,      14          /* 14 nops and one 6-cycle exchange: 210 cycles */
	.endif
	.ifndef MO_TEXT_PAD
	.equ MO_TEXT_PAD,       16
	.endif
	/* the title abort's lead-in: spin passes (10 cycles each, 22 over the lot) before the tick and between the tick and the commit */
	.ifndef LEADIN_SPIN1
	.equ LEADIN_SPIN1,      178        /* 189 before the lead-in's own terms (parity, nine-call timers, clock) took 110 cycles of tests */
	.endif
	.ifndef LEADIN_TICK
	.equ LEADIN_TICK,       5          /* +60 cycles with the nine-call term, the passes of the spin before the tick */
	.endif
	.ifndef LEADIN_SPIN2
	.equ LEADIN_SPIN2,      17
	.endif
	.ifndef CAL_PAD
	.equ CAL_PAD,           780        /* READ_CALENDAR: spin count that brings the call to 12766 cycles */
	.endif
	.ifndef CARD_PAD
	.equ CARD_PAD,          286        /* CARD: spin count that brings the call to 3150 cycles */
	.endif

/* backup RAM */
	.equ BK_MARKER,         0xD00010   /* 16 bytes: validity marker */
	.equ BK_CREDITS,        0xD00034   /* BCD credits, then a reserved byte */
	.equ BK_COMPULSE,       0xD00043   /* non-zero: no start-compulsion timer, no request 3 */
	.equ BK_TIMER,          0xD00044   /* word: compulsion timer reload (BCD seconds, frames) */
	.equ BK_SLOTS,          0xD00047   /* byte: the machine's slot count (2 on a fresh backup RAM) */
	.equ BK_FIRST_EC,       0xD00058   /* byte: index of the first slot whose header flag $114 is 0, or $FF */
	.equ BK_D5E,            0xD0005E   /* byte: $FF on a fresh backup RAM */
	.equ BK_SLOT,           0xD00108   /* byte: the current slot index */
	.equ BK_DIR,            0xD00200   /* game directory: 8 entries of 8 bytes: NGH.w size.w offset.l */
	.equ BK_DIR_COUNT,      8
	.equ BK_DATA,           0xD00320   /* game blocks are allocated from here up to BK_DATA_END */
	.equ BK_DATA_END,       0xD08300
