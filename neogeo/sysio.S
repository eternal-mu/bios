/* SPDX-License-Identifier: MPL-2.0
 *
 * SYSTEM_IO (joypad block, coin and start callbacks), SYSTEM_INT1, SYSTEM_INT2.
 */

/* Per player: previous, current, change, repeat, timer. a0 = player's status byte, d0.b = new positive-logic buttons. Clobbers d1.
 * With no button down (the common call) the change and repeat bytes are cleared without the edge arithmetic. */
pad_update:
	cmp.b	#4,(%a0)
	bne.s	0f
	clr.b	(%a0)                      /* the boot default is not a detection */
0:	tst.b	%d0
	beq.s	3f                         /* idle */
	tst.b	(%a0)
	bne.s	1f
	move.b	#1,(%a0)                   /* a joypad answered: normal joypad */
1:	move.b	2(%a0),1(%a0)              /* previous = old current */
	move.b	%d0,2(%a0)                 /* current */
	move.b	1(%a0),%d1
	not.b	%d1
	and.b	%d0,%d1
	move.b	%d1,3(%a0)                 /* change: buttons that went down */
	beq.s	2f
	move.b	%d1,4(%a0)                 /* repeat = change, first repeat after 16 frames */
	move.b	#16,5(%a0)
	rts
2:	subq.b	#1,5(%a0)
	bne.s	4f
	move.b	#8,5(%a0)
	move.b	%d0,4(%a0)
	rts
4:	clr.b	4(%a0)
	rts
3:	move.b	2(%a0),1(%a0)              /* idle: previous = old current, current and change 0 */
	clr.b	2(%a0)
	clr.b	3(%a0)
	clr.b	4(%a0)
	tst.b	5(%a0)                     /* the timer runs 6 down to 0 and reloads */
	bne.s	5f
	move.b	#7,5(%a0)
5:	subq.b	#1,5(%a0)
	rts

/* Instructions spent before the PLAYER_START callback so that its entry lies at a fixed cycle (MVS 360, AES 223 cycles from
 * the call's entry; the count is of instructions, one per pass of the loop). */
.ifndef START_PAD
.ifdef MVS
	.equ START_PAD,      262
.else
	.equ START_PAD,      124          /* AES: the pad that puts the callback at 223 cycles from the call's entry */
.endif
.endif

/* SYSTEM_IO keeps no register and writes no more than three return addresses below the caller's stack pointer: system_io, io_body,
 * io_events; the cartridge's callbacks are entered from io_events with A7 = entry - 12. It clobbers what it likes (the
 * cartridge saves its registers around the call). */
system_io:
.ifdef MVS
	move.b	V_PULSE,%d0                /* the coin-pulse byte: its entry value is kept for the length terms, and it counts down once per run */
	move.b	%d0,V_PENTRY
	beq.s	0f
	subq.b	#1,V_PULSE
0:
.endif
	tst.b	BIOS_GATE                  /* the countdown byte is tested at the entry: non-zero (1 too) is a short call */
	bne.s	sio_short
	bsr	io_body
	move.w	#SIO_PAD,%d0               /* the call's length: the steady state, then the terms */
.ifdef MVS
	tst.b	BK_CREDITS                 /* the credit term is in the long block only (the countdown at 0), with a credit, $D00043 = 0 and the mode 1 */
	beq.s	2f
	tst.b	BK_COMPULSE
	bne.s	2f
	cmp.b	#1,BIOS_USER_MODE
	bne.s	2f
	add.w	#SIO_CREDIT,%d0
.endif
	bra.s	2f
sio_short:
.ifdef MVS
	bmi.s	sio_neg
.endif
	bsr	io_body
	move.w	#SIO_PAD-SIO_SKIP,%d0      /* the handlers were skipped (a positive countdown: the short path) */
.ifdef MVS
	bra.s	2f
sio_neg:
	bsr	io_body
	move.w	#SIO_PAD-SIO_SKIP-SIO_NEG,%d0 /* a negative countdown skips the short path too: 26 cycles less */
.endif
2:	btst	#0,BIOS_FRAME_COUNTER+3
	beq.s	3f
	subq.w	#SIO_ODD,%d0               /* odd call parity */
3:
.ifdef MVS
	subq.b	#1,V_SIOTICK
	bpl.s	4f
	move.b	#8,V_SIOTICK
	add.w	#SIO_TICK,%d0              /* every ninth call */
	nop
4:	subq.b	#1,V_CLK                   /* the 60-run clock tick */
	bpl.s	5f
	move.b	#59,V_CLK
	add.w	#CLK_TICK,%d0
	nop
5:	move.b	V_PENTRY,%d1               /* the pulse byte at the entry: each case takes a fixed pad term */
	beq.s	6f
	btst	#4,%d1
	bne.s	7f
	subq.w	#PULSE_LOW,%d0
	bra.s	6f
7:	sub.w	#PULSE_SKIP,%d0
	cmp.b	#2,BIOS_SYSRET_STATUS      /* status 2 takes one more fixed term */
	bne.s	6f
	sub.w	#PULSE_SKIP2,%d0
6:
.endif
	subq.w	#1,%d0
.ifdef MVS
	/* the compulsion timer's seconds are written by compulsion_commit from the middle of the spin, so the spin is split in two:
	 * the commit and its two spin set-ups cost 80 cycles, taken off SIO_PAD */
	sub.w	#SIO_TAIL,%d0
0:	dbf	%d0,0b
	bsr	compulsion_commit
	move.w	#SIO_TAIL-1,%d0
7:	dbf	%d0,7b
.else
0:	dbf	%d0,0b
.endif
	/* Condition codes: X is clear on every return. MVS attract (status 2) with the machine flag set returns the flags of
	 * comparing the mode byte with 2 (N+C for 0 and 1, Z for 2); the call that took a coin returns Z; MVS game mode and the AES return 0. */
.ifdef MVS
	tst.b	V_COINCALL
	bne.s	6f
	cmp.b	#2,BIOS_SYSRET_STATUS
	bne.s	5f
	tst.b	BIOS_MVS_FLAG
	beq.s	7f
	cmp.b	#2,BIOS_USER_MODE
	andi	#0x0F,%ccr
	rts
5:	.rept	12
	nop                                /* game mode: as long as the attract path */
	.endr
	move	#0,%ccr
	rts
6:	clr.b	V_COINCALL
7:	move	#4,%ccr
	rts
.else
	move	#0,%ccr
	rts
.endif

/* the first read of the start register lies 20 instructions into the call on MVS and 43 on AES: MVS reads it right after
 * player 1's pad, AES after both and a short spin */
	.macro poll_p2
	move.b	REG_P2CNT,%d0
	not.b	%d0
	lea	BIOS_P1STATUS+6,%a0
	bsr	pad_update
	.endm

	.macro poll_start
	/* start and select: $380000 bits 0-3 (active low) are Start P1, Select P1, Start P2, Select P2 */
	move.b	REG_STATUS_B,%d0
	not.b	%d0
	and.b	#0x0F,%d0
.ifdef MVS
	and.b	#0x05,%d0                  /* the select bits read 0 on MVS */
.endif
	move.b	BIOS_STATCURNT,%d1
	move.b	%d0,BIOS_STATCURNT
	not.b	%d1
	and.b	%d0,%d1
	move.b	%d1,BIOS_STATCHANGE
	.endm

io_body:
	addq.l	#1,BIOS_FRAME_COUNTER
	move.b	REG_P1CNT,%d0
	not.b	%d0
	lea	BIOS_P1STATUS,%a0
	bsr	pad_update
.ifdef MVS
	nop
	poll_start
	poll_p2
	/* coins: $320001 bits 0 and 1 (active low); d3 = the coin switches that went down */
	move.b	REG_STATUS_A,%d2
	not.b	%d2
	and.b	#3,%d2
	move.b	V_COIN,%d3
	move.b	%d2,V_COIN
	not.b	%d3
	and.b	%d2,%d3
	move.b	BIOS_STATCHANGE,%d1
.else
	poll_p2
	moveq	#6,%d2
0:	dbf	%d2,0b
	poll_start
.endif
	bsr	io_events
	rts

/* Coins and Start are processed only when the gate has counted down to 0 and the game owns the vertical blank. d1 = Start changes,
 * d3 = coins that went down (MVS). */
io_events:
	tst.b	BIOS_GATE
	beq.s	3f
	subq.b	#1,BIOS_GATE
	rts
3:	btst	#7,BIOS_SYSTEM_MODE
	beq	8f
.ifdef MVS
	tst.b	%d3
	beq.s	4f
	bra	coin_in                    /* coin_in returns to our caller (or abandons the call) */
4:	bsr	compulsion_tick            /* d1 bit 0 gets set when the timer runs out */
.endif
	/* Start, by BIOS_USER_MODE: 0 none. MVS: mode 1 one callback per press that has a credit to spend; modes 2 and 3
	 * one callback at the first press only, later presses are ignored until the mode is back at 0 or 1. AES: modes 1 to 3 a callback
	 * on every press. A press sets the start flag ($10FDB4) and the next press is accepted whatever the game does to it. */
	move.b	BIOS_USER_MODE,%d0
	beq	8f
	cmp.b	#3,%d0
	bhi	8f
.ifdef MVS
	cmp.b	#2,%d0
	bcc.s	5f
	clr.b	V_STARTED
	bra.s	10f
5:	tst.b	V_STARTED
	bne	8f
10:
.endif
	moveq	#0,%d2
	btst	#0,%d1
	beq.s	6f
	moveq	#1,%d0                     /* Player 1 Start needs one credit */
	bsr	start_ok
	beq.s	6f
	bset	#0,%d2
6:	btst	#2,%d1
	beq.s	7f
	moveq	#2,%d0                     /* Player 2 Start needs two */
	bsr	start_ok
	beq.s	7f
	bset	#1,%d2
7:	tst.b	%d2
	beq.s	8f
	move.b	%d2,BIOS_START_FLAG
	move.b	%d2,V_PLAYERS              /* the callback may clobber any register and the start flag */
	move.w	#START_PAD-2,%d0
0:	dbf	%d0,0b
	jsr	HDR_PLAYER_START
.ifndef MVS
	/* AES: the rest of the call after the callback is SYSTEM_IO's own tail, 112 cycles, with no other work: the two return addresses
	 * of the body are dropped and the call returns from here (8 + 8 + 14 + 16 + 16 + 10 a pass after the first = 112 with START_TAIL 6) */
	addq.l	#8,%sp
	move.w	#START_TAIL-1,%d0
0:	dbf	%d0,0b
	move	#0,%ccr
	rts
.endif
.ifdef MVS
	move.b	#1,V_STARTED
	clr.b	BIOS_TIMER_SEC             /* a started game clears the timer */
	clr.b	BIOS_TIMER_FRM
	clr.b	V_TICKPEND                 /* a wrap's seconds are not written over the cleared timer */
	tst.b	BK_CREDITS
	beq.s	9f
	move.b	#1,BIOS_TITLE_MODE
9:
	bsr	start_deduct               /* the credit is spent at the frame PLAYER_START runs */
.endif
.ifdef MVS
	move.b	#3,BIOS_SYSRET_STATUS      /* a game was started: it leaves through SYSTEM_RETURN. The AES run ends with 2 in it,
	                                    * so the AES leaves the code alone (the handlers write 2) */
.endif
8:	rts

.ifdef MVS
/* The Start handler's deduction: V_PLAYERS = the accepted players (bit 0 player 1, bit 1 player 2). Player 1 spends one credit
 * and Player 2 two, whatever the cost bytes say; only the credit byte is written (book-keeping) and the cost bytes stay: the
 * cartridge's next CREDIT_CHECK clears them. Clobbers d0, d1, d2; no stack. */
start_deduct:
	move.b	V_PLAYERS,%d2
	moveq	#0,%d0
	btst	#0,%d2
	beq.s	1f
	addq.b	#1,%d0
1:	btst	#1,%d2
	beq.s	2f
	addq.b	#2,%d0
2:	move.b	BK_CREDITS,%d1
	andi	#0xEF,%ccr
	sbcd	%d0,%d1
	bcc.s	3f
	moveq	#0,%d1
3:	moveq	#0,%d0
	move.b	%d0,LATCH_SRAMUNLK
	move.b	%d1,BK_CREDITS
	move.b	%d0,LATCH_SRAMLOCK
	rts
.endif

/* d0 = the credits this player's Start needs (1 or 2). Z clear when the Start is accepted. MVS: the credits must cover it, whatever the
 * cost bytes say (one coin and cost 2 still starts Player 1; Player 2 needs two coins). AES has no credits. */
start_ok:
.ifdef MVS
	cmp.b	BK_CREDITS,%d0
	bhi.s	1f
	moveq	#1,%d0                     /* accepted: Z clear */
	rts
1:	moveq	#0,%d0                     /* refused: Z set */
	rts
.else
	moveq	#1,%d0
	rts
.endif

.ifdef MVS
/* the start-compulsion timer ($10FDDA seconds BCD, $10FDDB frames): ticks once per SYSTEM_IO while in the title or demo mode with
 * credits and $D00043 = 0; at 0 seconds the BIOS acts as if player 1 pressed Start (d1 bit 0) */
compulsion_tick:
	cmp.b	#1,BIOS_USER_MODE
	bne.s	9f
	tst.b	BK_CREDITS
	beq.s	9f
	tst.b	BK_COMPULSE
	bne.s	9f
	move.w	BIOS_TIMER_SEC,%d0
	beq.s	9f                         /* not loaded */
	subq.b	#1,BIOS_TIMER_FRM
	bpl.s	9f
	move.b	#59,BIOS_TIMER_FRM
	moveq	#1,%d0
	move.b	BIOS_TIMER_SEC,%d2
	andi	#0xEF,%ccr
	sbcd	%d0,%d2
	bcc.s	1f
	moveq	#0,%d2
1:	move.b	%d2,V_TICKSEC              /* the seconds byte is written by compulsion_commit, in the spin */
	move.b	#1,V_TICKPEND
	tst.b	%d2
	bne.s	9f
	bset	#0,%d1
9:	rts

/* The second half of the tick, run from SYSTEM_IO's spin: writes the seconds byte a wrap computed. 60 cycles
 * when nothing is pending. */
compulsion_commit:
	tst.b	V_TICKPEND
	beq.s	9f
	clr.b	V_TICKPEND
	move.b	V_TICKSEC,BIOS_TIMER_SEC
9:	rts

/* one coin in: credits + 1 (BCD, at most 99), the gate is reloaded, the cartridge's COIN_SOUND runs, and a coin during request 2
 * makes the BIOS abandon that call and enter USER with request 3. Entered with bra: returns to SYSTEM_IO's caller. */
coin_in:
	move.b	#1,V_COINCALL         /* this call returns Z */
	moveq	#0,%d0
	move.b	%d0,LATCH_SRAMUNLK
	move.b	BK_CREDITS,%d2
	cmp.b	#0x99,%d2
	bcc.s	1f
	andi	#0xEF,%ccr
	moveq	#1,%d3
	abcd	%d3,%d2
	move.b	%d2,BK_CREDITS
1:	move.b	%d0,LATCH_SRAMLOCK
	move.b	#10,BIOS_GATE
	move.b	#0x1F,V_PULSE              /* the coin-pulse byte: 16 runs with bit 4 set follow */
	tst.b	BK_COMPULSE
	bne.s	2f
	tst.w	BIOS_TIMER_SEC
	bne.s	2f
	move.w	BK_TIMER,BIOS_TIMER_SEC    /* entering the credit state: the compulsion timer loads */
2:	cmp.b	#2,V_STATE                 /* the title abort's conditions first (they do not depend on the callback): the abort runs its own tick */
	bne.s	4f
	cmp.b	#2,BIOS_USER_MODE          /* not while a game is being played */
	bcc.s	4f
	tst.b	BIOS_TITLE_MODE            /* the one-shot flag allows the abort once */
	bne.s	4f
	jsr	HDR_COIN_SOUND
	bra	title_abort
4:	bsr	compulsion_tick            /* the credit-load call also runs the tick: the frame byte is already one down */
	jsr	HDR_COIN_SOUND
3:	rts

/* Set the one-shot flag, run the lead-in, call the cartridge's DEMO_END, abandon the call and enter request 3 (does not return).
 * The lead-in is a fixed-length sequence between the coin callback's return and the DEMO_END entry: BIOS RAM writes only (the player
 * records, the input words, two longs and two words of the work area, the title and credit flags), the compulsion tick, the commit,
 * then the status byte 6 and the jump. LEADIN_SPIN1 and LEADIN_SPIN2 are its two spin counts, fixed in defs.inc. */
title_abort:
	clr.b	V_COINCALL                 /* this call never returns: no Z for the next one */
	move.b	#1,BIOS_TITLE_MODE
	clr.b	BIOS_P1STATUS+1            /* player 1's record ($10FD95-$10FD99): zero, the last byte 3 */
	clr.b	BIOS_P1STATUS+2
	clr.b	BIOS_P1STATUS+3
	clr.b	BIOS_P1STATUS+4
	move.b	#3,BIOS_P1STATUS+5
	clr.b	BIOS_P1STATUS+7            /* player 2's ($10FD9B-$10FD9F) */
	clr.b	BIOS_P1STATUS+8
	clr.b	BIOS_P1STATUS+9
	clr.b	BIOS_P1STATUS+10
	move.b	#3,BIOS_P1STATUS+11
	clr.b	0x10FDA1
	clr.b	0x10FDA2
	clr.b	0x10FDA7
	clr.b	0x10FDA8
	clr.w	BIOS_STATCURNT             /* $10FDAC-$10FDAD */
	clr.w	0x10FEDC
	clr.l	0x10FEE8
	move.w	#3,0x10FEEC
	clr.l	0x10FEEE
	move.w	#3,0x10FEF2
	clr.b	BIOS_CFLAG
	move.w	#LEADIN_SPIN1,%d0          /* the spin up to the tick: 22 + 10 a pass */
	btst	#0,BIOS_FRAME_COUNTER+3    /* this run's terms: +18 when bit 0 of the call counter is clear (the test of system_io) */
	bne.s	8f
	addq.w	#1,%d0
	exg	%d2,%d2
8:	tst.b	V_SIOTICK                  /* +60 when the nine-call timers are at 0: the pad timers were set to 3 above, the next run reads them from 3 */
	bne.s	9f
	add.w	#LEADIN_TICK,%d0
	nop
9:	move.b	#3,V_SIOTICK
	subq.b	#1,V_CLK                   /* this run counts for the clock too */
	bpl.s	1f
	move.b	#59,V_CLK
1:	dbf	%d0,1b
	exg	%d2,%d2
	bsr	compulsion_tick            /* writes the frame byte; the seconds a wrap computes are committed below */
	move.w	#LEADIN_SPIN2,%d0
2:	dbf	%d0,2b
	exg	%d2,%d2
	exg	%d2,%d2
	bsr	compulsion_commit          /* this call never reaches the commit in its spin */
	move.b	#6,BIOS_SYSRET_STATUS
	jsr	HDR_DEMO_END
	bra	abandon_request3
.endif

/* BIOS-owned vertical blank (the cartridge's handler jumps here while BIOS_SYSTEM_MODE bit 7 is clear). The acknowledge
 * (4 to $3C000C) is the first action, then the watchdog write; only while $10FEE3 is 0 does the handler save the registers, run
 * MESS_OUT's queue (only when it holds something: an empty queue costs the pad below), run the SYSTEM_IO body (with its length terms:
 * the countdown byte and the call counter count this run like a call of the cartridge's) and clear $10FE8C; $10FEE4 counts every run.
 * Length: the SYSTEM_IO call's plus the rest of the handler (MVS 596 cycles, AES 614: 448 are the handler's own instructions with an
 * empty queue, INT1_PAD passes of 10 cycles make up the rest). Returns by RTE with the mask it was entered at. */
system_int1:
	move.w	#4,REG_IRQACK
	move.b	%d0,REG_WATCHDOG
	tst.b	BIOS_INT1_SKIP
	bne.s	3f
	movem.l	%d0-%d7/%a0-%a6,-(%sp)
	cmp.l	#MESS_BUFFER,BIOS_MESS_POINT
	beq.s	1f
	bsr	mess_out
1:	bsr	system_io
	move.w	#INT1_PAD-1,%d0
2:	dbf	%d0,2b
	movem.l	(%sp)+,%d0-%d7/%a0-%a6
	clr.b	V_INT1_BUSY
3:	addq.b	#1,V_INT1_TICK
.ifdef MVS
	tst.b	V_ABORT
	bne	abort_continue             /* the title abort's one call: it never returns to the handler */
.endif
	rte

system_int2:
int2_entry:
	move.w	#2,REG_IRQACK
	rte
