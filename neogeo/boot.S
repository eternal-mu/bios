/* SPDX-License-Identifier: MPL-2.0
 *
 * Reset to the USER subroutine hand-off, and SYSTEM_RETURN (which makes every later USER request).
 *
 * USER request order: 0 (AES always; MVS only when the game's backup RAM directory entry is new),
 * then 1 (AES and header byte $114 = 1 only), then 2 repeatedly. On MVS every launch after a return is request 3 when the credits
 * are non-zero and $D00043 is 0, else 2; the AES always asks for 2.
 */
	.equ REGION_WORD,    0xC00400
.ifdef MVS
	.equ HANDOFF_LINE,   0x1F6         /* the raster counter ($3C0006 >> 7 = scanline + $F8) of scanline 254, where USER is entered on MVS */
.else
	.equ HANDOFF_LINE,   0x1F4         /* scanline 252 on AES */
.endif
	.ifndef ABORT_RUN
	.equ ABORT_RUN,      1             /* the abort's sixth body run, counters only */
	.endif
.ifndef HANDOFF_PAD
.ifdef MVS
	.equ HANDOFF_PAD,    14            /* spin passes (10 cycles each, 172 and the 12 of the abort's test in all) between the acknowledge and the hand-off (184 cycles) */
.else
	.equ HANDOFF_PAD,    14            /* spin passes (10 cycles each, 182 in all) between the acknowledge and the hand-off (184 cycles) */
.endif
.endif
.ifndef HANDOFF_NOPS
.ifdef MVS
	.equ HANDOFF_NOPS,   0
.else
	.equ HANDOFF_NOPS,   2             /* the AES pad's last 8 cycles, after the register set-up's own (sets the hand-off phase) */
.endif
.endif
.ifndef BLANK_FRAMES
.ifdef MVS
	.equ BLANK_FRAMES,   232           /* the start screen's wait, in vertical blanks taken through the cartridge's own level-1 vector: with the watchdog's reset after a cartridge that runs off its ROM it makes a retry cycle of 220-250 frames */
.else
	.equ BLANK_FRAMES,   3             /* AES: with the watchdog's reset it makes the retry cycle about 13 frames, and the last vertical blank aligns the hand-off with the frame */
.endif
.endif

reset:
	move.w	#0x2700,%sr
	moveq	#0,%d0
	move.b	%d0,REG_WATCHDOG
	move.w	#1,REG_IRQACK              /* the level 3 interrupt the board raises at power-on: left pending it outranks the vertical blank forever */
	move.w	#0x4000,REG_LSPCMODE       /* auto-animation every 64 frames */
	move.b	%d0,LATCH_SWPBIOS          /* BIOS vector table at $000000 */
.ifdef MVS
	move.b	%d0,LATCH_BRDFIX           /* board fix ROM */
.endif

	/* clear all of work RAM (long writes), kicking the watchdog in the middle */
	lea	WORKRAM,%a0
	move.w	#0x1FFF,%d1
1:	move.l	%d0,(%a0)+
	dbf	%d1,1b
	move.b	%d0,REG_WATCHDOG
	move.w	#0x1FFF,%d1
2:	move.l	%d0,(%a0)+
	dbf	%d1,2b
	move.b	%d0,REG_WATCHDOG

	/* interface variables */
	move.b	#0,BIOS_SYSTEM_MODE        /* the BIOS owns the vertical blank for now */
	move.b	#0xFF,BIOS_GATE            /* no coins or Start until the first USER entry */
.ifdef MVS
	move.b	#CLK_INIT,V_CLK            /* the clock's 60-run counter */
	move.b	#0x80,BIOS_MVS_FLAG
	move.b	#4,BIOS_P1STATUS
.endif
	move.w	REGION_WORD,%d1
	move.b	%d1,BIOS_COUNTRY_CODE
	move.l	#MESS_BUFFER,BIOS_MESS_POINT
	move.b	#6,BIOS_P1STATUS+5         /* repeat timers */
	move.b	#6,BIOS_P1STATUS+11

.ifdef MVS
	/* MVS hardware state at hand-off (last write per register) */
	moveq	#0,%d0
	move.b	%d0,REG_POUTPUT
	move.b	%d0,REG_CRDBANK
	move.b	%d0,REG_SLOT
	move.b	#0xDF,%d1
.ifdef REGION_jp
	move.b	#0xFF,%d1
.endif
	move.b	%d1,REG_LEDLATCH
	move.b	#0xFF,REG_LEDDATA
	move.b	%d0,REG_RTCCTRL
	move.b	%d0,REG_RESETCC1
	move.b	%d0,REG_RESETCC2
.else
	moveq	#0,%d0
	move.b	%d0,REG_POUTPUT
.endif

	/* the start screen: a blank screen for BLANK_FRAMES, the one vertical blank that aligns the hand-off with the frame. The BIOS-run
	 * eye-catcher (MVS, header flag 0) plays after the cartridge's request 0, with the cartridge's vector table in force (run_eyecatch) */
	bsr	fix_clear
	bsr	lsp_1st
	bsr	scb1_attr_fill             /* SCB1's odd words $FFFF. Before the wait: its 94k cycles would not fit in the frame after it, and the
	                                    * vertical blank that is already pending ends the wait at once, so no frame is added */
	bsr	palette_clear
	bsr	boot_palette

	/* the cartridge: a rejected one stops here (static, watchdog kicked), before any vertical blank is taken through its table */
	bsr	cart_check
.ifdef MVS
	move.b	%d0,LATCH_SWPROM           /* MVS takes level-1 interrupts through the cartridge's own vector from here (it jumps to SYSTEM_INT1) */
	move.l	#BLANK_FRAMES,%d0
	bsr	wait_int1_frames
.else
	move.l	#BLANK_FRAMES,%d0
	bsr	wait_frames
.endif
.ifdef MVS
	bsr	backup_open
.endif
	bsr	dip_copy

	bsr	fix_blank                  /* layers clear (the fix map $0020 in one run), modulo ends at 2 */
	bsr	lsp_1st
	bsr	boot_unpalette

	/* latches, last-written sides */
	moveq	#0,%d0
.ifdef MVS
	move.b	%d0,LATCH_CRDLOCK1
	move.b	%d0,LATCH_CRDLOCK2
	move.b	%d0,LATCH_CRDNORMAL
	move.b	%d0,LATCH_CRTFIX
	move.b	%d0,LATCH_SRAMLOCK
.endif
	move.b	%d0,LATCH_PALBANK0
	move.b	#0x80,BIOS_SYSTEM_MODE     /* the game owns the vertical blank */
	move.w	#4,REG_IRQACK
	move.b	%d0,REG_WATCHDOG
	move.b	%d0,LATCH_SWPROM           /* the cartridge's vector table, last */

.ifdef MVS
	move.b	#1,REG_SOUND               /* the sound-CPU check command, then $03 at every USER launch */
.endif
	bsr	io_body                    /* the last BIOS-owned frame's input poll */

	/* first USER request */
	moveq	#0,%d0
.ifdef MVS
	tst.b	V_NEWGAME
	bne.s	4f
	bsr	run_eyecatch               /* no request 0: the eye-catcher runs before the first request 2 */
	moveq	#2,%d0
	bra.s	5f
4:	move.b	#4,BIOS_P1STATUS           /* the first USER entry sees the boot default, not the poll's cleared byte */
5:
.endif
	bra	issue_request

/* d0.w = request. Leaves the BIOS stack clean, interrupts masked, the flags clear, and jumps to the USER subroutine. */
issue_request:
	lea	STACKTOP,%sp
	move.b	%d0,V_STATE
	move.b	%d0,BIOS_USER_REQUEST
	moveq	#2,%d1                     /* BIOS_SYSTEM_MODE = $80 | mode: 0 for request 0, 1 for 1, 2 for 2 and 3 */
	cmp.b	%d1,%d0
	bcc.s	1f
	move.b	%d0,%d1
1:	ori.b	#0x80,%d1
	move.b	%d1,BIOS_SYSTEM_MODE
	cmp.b	#2,%d0
	bcs.s	2f
	tst.b	BIOS_USER_MODE
	bne.s	3f                         /* a game that already set its own mode (playing) keeps it */
	move.b	#1,BIOS_USER_MODE          /* title or demo */
3:	tst.b	BIOS_SYSRET_STATUS
	bne.s	2f                         /* a started game keeps its status 3 */
	move.b	#2,BIOS_SYSRET_STATUS
2:	moveq	#9,%d1                     /* requests 2 and 3: the count is 10, with one vertical blank's SYSTEM_INT1 run in the entry */
	cmp.b	#2,%d0                     /* frame before calling USER, whose run of the SYSTEM_IO body counts it down to 9. The open image has run that */
	bcc.s	4f                         /* vertical blank in the wait before (leave_user), so the countdown simply starts at 9: coins and Start wait */
	moveq	#10,%d1                    /* nine more runs of the body, a call of the cartridge's or a vertical blank's. Requests 0 and 1: 10 as before */
4:	move.b	%d1,BIOS_GATE
	move.b	#3,REG_SOUND               /* the Z80 is reset at every USER launch */
	move.w	#0x2700,%sr
	/* the registers and bytes the USER subroutine sees. Set before the wait for the line: only d2 and d3, the wait's own, are set after it */
	moveq	#0,%d4
	moveq	#0,%d5
	moveq	#0,%d6
	moveq	#0,%d1
	move.b	BIOS_SYSTEM_MODE,%d1       /* low byte $80 | mode */
	cmp.b	#2,%d0
	bcc	ho_entry2
.ifdef MVS
	/* entry 1 (request 0 or 1) */
	move.b	#4,BIOS_P1STATUS           /* the controller probe's byte, the commonest value (its two neighbours' 8 slow SYSTEM_IO's repeat timers by 48 cycles: left at the poll's) */
	move.w	#0xFFFF,%d7
	moveq	#0,%d2
	move.b	BIOS_COUNTRY_CODE,%d2
	lsl.w	#2,%d2
	lea	HDR_DIP_JP,%a0
	movea.l	(%a0,%d2.w),%a0
	lea	0x22(%a0),%a0              /* the region's soft-DIP table pointer from the header, plus $22 */
	lea	0x10FD96,%a1
	lea	0xD00124,%a2
	lea	0x10FD00,%a3
	lea	0xD08000,%a4
	lea	0x10F300,%a5
	lea	0x800000,%a6
.else
	move.l	#0x00FF00FF,%d4
	move.l	%d4,%d5
	move.l	#0x003C0000,%d6
	move.w	#0xFF3F,%d7
	lea	reset,%a0                  /* any address in the BIOS */
	lea	0x10FEEE,%a1
	lea	0x380001,%a2
	lea	0x10FDAC,%a3
	lea	reset,%a4
	lea	0x10F300,%a5
	suba.l	%a6,%a6
.endif
	bra.s	ho_regs_done
ho_entry2:
	move.w	#0xFF00,%d1
	move.b	BIOS_SYSTEM_MODE,%d1       /* $FF00 | $80 | mode */
	move.w	#0xFFFF,%d7
	lea	reset,%a0
	lea	0x10F300,%a5
.ifdef MVS
	move.b	HDR_EYECATCH,%d2           /* d5 = $FF for header flag 1 and 2, d4 = 8 for 2 (the other registers are what the cartridge's own code left) */
	beq.s	1f
	st	%d5
	cmp.b	#2,%d2
	bne.s	1f
	moveq	#8,%d4
1:	lea	0xD0011A,%a1
	lea	0xD08000,%a4
.else
	moveq	#4,%d4
	moveq	#4,%d5
	moveq	#0x3C,%d6
	lea	0x3C0002,%a1
	lea	0x380001,%a2
	lea	0x10FDAC,%a3
	lea	reset,%a4
.endif
ho_regs_done:
	/* the hand-off line: USER is entered at scanline 254 (MVS) or 252 (AES) of the frame that had a vertical blank,
	 * with that vertical blank acknowledged first; the cartridge's first vertical-blank run is then the next frame's line 248. This is
	 * phase, not delay: the wait is under one frame, and the spin gives up after about two frames if the counter never matches. */
	move.w	#19999,%d3
1:	move.w	REG_LSPCMODE,%d2
	lsr.w	#7,%d2
	cmp.w	#HANDOFF_LINE,%d2
	dbcc	%d3,1b                     /* until the line is HANDOFF_LINE or past it: arriving late (the vertical blank's SYSTEM_INT1 runs 3.8k cycles now) enters at once, never a frame later */
	move.w	#4,REG_IRQACK
	/* the mask goes up shortly before the call to USER. Phase only: spent when the line was caught (not when the arrival was already late). */
	cmp.w	#HANDOFF_LINE+1,%d2
	bhi.s	5f
.ifdef MVS
	tst.b	V_HANDSHORT                /* the title abort enters its request 3 without this spin */
	bne.s	5f
.endif
	move.w	#HANDOFF_PAD-1,%d3
6:	dbf	%d3,6b
	.rept HANDOFF_NOPS
	nop                        /* 4 cycles each: the sub-pass tuning */
	.endr
5:	moveq	#0,%d3
	moveq	#0,%d2
.ifndef MVS
	cmp.b	#2,%d0
	bcs.s	7f
	moveq	#4,%d2                     /* AES entry 2: d2 = 4 */
7:
.endif
	jmp	HDR_USER

/* leave the USER call: stack reset, the BIOS owns the vertical blank for a few frames, coins and Start are held off. The optional
 * argument is a routine run in the frame before the next launch (after the mode and Z80 writes, before the last wait). */
	.macro leave_user mid=
	move.w	#0x2700,%sr
	lea	STACKTOP,%sp
	clr.b	BIOS_SYSTEM_MODE           /* the first BIOS-owned frame reads 0, the next two read 2 */
	move.b	#0xFF,BIOS_GATE
	moveq	#1,%d0
	bsr	wait_int1_frames
.ifdef MVS
	move.b	#3,REG_SOUND               /* MVS: a second Z80 reset in the middle of the return, a 3-frame cycle with the cart's frame */
	move.b	#0x02,BIOS_SYSTEM_MODE
	moveq	#1,%d0
.else
	move.b	#0x02,BIOS_SYSTEM_MODE
	moveq	#2,%d0
.endif
.ifnb \mid
	move.l	%d0,-(%sp)
	bsr	\mid
	move.l	(%sp)+,%d0
.endif
	bsr	wait_int1_frames
	.endm

/* SYSTEM_RETURN: the function code is BIOS_SYSRET_STATUS (0 after request 0, 2 in the attract cycle, 1 on the launch that follows
 * the system eye-catcher, 3 for a started game's return). Every handler from code 1 up first writes 2 there.
 * MVS: code 1 reloads the cartridge's backup block and does not save; codes 0 and 2-6 save it. Code 2 advances the slot;
 * code 3 shows the card warning when a card is in. The next request is 3 when credits are in and $D00043 is 0. */
system_return:
	clr.b	V_HANDSHORT                /* the abort's short hand-off (abort_continue) is for its own launch only */
	leave_user title_blank_if3
	moveq	#0,%d7
	move.b	BIOS_SYSRET_STATUS,%d7
	clr.b	BIOS_SYSRET_STATUS
	tst.b	V_STATE
	beq.s	1f
	move.b	#2,BIOS_SYSRET_STATUS      /* codes 1 and up: the attract code */
1:
.ifdef MVS
	cmp.b	#1,%d7
	bne.s	2f
	bsr	backup_load                /* code 1: the cartridge's block comes back from backup RAM, nothing is saved */
	bra.s	3f
2:	cmp.b	#7,%d7
	bcc.s	3f
	bsr	backup_save                /* codes 0 and 2-6 */
3:
.endif
	cmp.b	#3,%d7
	bne.s	4f
	clr.b	BIOS_TITLE_MODE            /* only this handler clears the one-shot title flag */
	bsr	load_timer                 /* credits and $D00043 = 0: the compulsion timer loads */
.ifdef MVS
	bsr	card_warning
.endif
	bra.s	sr_request2
4:
.ifdef MVS
	cmp.b	#2,%d7
	bne.s	5f
	bsr	slot_advance
5:
.endif
	tst.b	V_STATE
	bne.s	sr_request2
	/* the return from request 0 */
.ifdef MVS
	bsr	run_eyecatch
.else
	tst.b	HDR_EYECATCH
	bne.s	1f
	bsr	scb1_fill                  /* flag 0: fill SCB1; this BIOS draws no AES eye-catcher */
1:	cmp.b	#1,HDR_EYECATCH
	bne.s	sr_request2
	moveq	#1,%d0
	bra	issue_request
.endif
sr_request2:
	moveq	#2,%d0
.ifdef MVS
	tst.w	BK_CREDITS
	beq	issue_request
	tst.b	BK_COMPULSE
	bne	issue_request
	moveq	#3,%d0                     /* credits in and the compulsion byte clear: the title */
.endif
	bra	issue_request

.ifdef MVS
/* Function code 2 on MVS: the current slot moves to the next populated slot (the cartridge's own, slot 0, in a
 * one-cartridge machine), the sound CPU is reset, and when that slot is the first one whose header flag is 0 the status byte reads 1
 * for the next launch and the BIOS-run eye-catcher plays again first. */
slot_advance:
	moveq	#0,%d0
	move.b	%d0,LATCH_SRAMUNLK
	move.b	%d0,BK_SLOT
	move.b	%d0,LATCH_SRAMLOCK
	move.b	#3,REG_SOUND
	cmp.b	BK_FIRST_EC,%d0
	bne.s	1f
	move.b	#1,BIOS_SYSRET_STATUS
	bra	run_eyecatch
1:	rts

/* The BIOS-run eye-catcher (header flag 0 only), entered with the cartridge's vector table in force: BIOS_SYSTEM_MODE reads 1 while
 * it runs and the cartridge's vertical blank hands each frame to SYSTEM_INT1. The fix layer comes from the board's fix
 * ROM for the animation and goes back to the cartridge's afterwards. Clobbers d0-d6, a0, a2. */
run_eyecatch:
	tst.b	HDR_EYECATCH
	bne.s	9f
	moveq	#0,%d0
	move.b	#1,BIOS_SYSTEM_MODE
	move.b	#0xFF,BIOS_GATE
	move.b	%d0,LATCH_BRDFIX
	bsr	fix_clear
	bsr	lsp_1st
	bsr	scb1_fill                  /* the set-up frame's one SCB1 fill */
	bsr	palette_clear
	bsr	eyecatch_palette
.ifdef MVS
	bsr	jingle_cue                 /* the start-up's sound (jingle.S) */
.endif
	bsr	eyecatch
	bsr	fix_clear
	bsr	lsp_1st
	bsr	eyecatch_unpalette
	moveq	#0,%d0
	move.b	%d0,LATCH_CRTFIX
	move.b	#2,BIOS_SYSTEM_MODE
9:	rts

/* The memory-card warning (the picture is this BIOS's own): after a return with function code 3 and a card inserted, a
 * plain text screen with a flashing colour, then Z80 $01 at +258 frames, $03 $03 at +259 and the launch at +260 (the return's two
 * frames are already behind us). No card: no delay. */
card_warning:
	move.b	REG_STATUS_B,%d0
	and.b	#0x30,%d0
	cmp.b	#0x30,%d0
	beq	9f
	moveq	#0,%d0
	move.b	%d0,LATCH_BRDFIX
	bsr	fix_clear
	bsr	lsp_1st
	lea	cardwarn_text(%pc),%a0
	move.l	#0x7000+8*32+14,%d1
	bsr	put_text
	lea	cardwarn_text2(%pc),%a0
	move.l	#0x7000+11*32+16,%d1
	bsr	put_text
	move.w	#EC_GROUND,PALRAM+0x1FFE
	moveq	#15,%d3
1:	move.w	#EC_TEXT,PALRAM+2
	btst	#0,%d3
	beq.s	2f
	move.w	#EC_MARK,PALRAM+2
2:	moveq	#16,%d0
	bsr	wait_int1_frames           /* 16 x 16 = 256 frames: +2 -> +258 */
	dbf	%d3,1b
	move.b	#1,REG_SOUND
	moveq	#1,%d0
	bsr	wait_int1_frames
	move.b	#3,REG_SOUND
	move.b	#3,REG_SOUND
	moveq	#1,%d0
	bsr	wait_int1_frames
	bsr	fix_clear
	bsr	lsp_1st
	bsr	boot_unpalette
	moveq	#0,%d0
	move.b	%d0,LATCH_CRTFIX
9:	rts
cardwarn_text:
	.asciz	"MEMORY CARD"
cardwarn_text2:
	.asciz	"PLEASE WAIT"
	.balign 2
.endif

/* the compulsion timer loads when the credit state is entered (MVS: credits in and $D00043 = 0) */
load_timer:
.ifdef MVS
	tst.w	BK_CREDITS
	beq.s	1f
	tst.b	BK_COMPULSE
	bne.s	1f
	move.w	BK_TIMER,BIOS_TIMER_SEC
1:
.endif
	rts

/* A coin during request 2: the BIOS calls DEMO_END, abandons the call itself (stack reset as in
 * SYSTEM_RETURN, function code 6) and enters USER with request 3. One SYSTEM_INT1 does the whole of it: the wait below
 * ends in the vertical blank, the cartridge's handler calls SYSTEM_INT1 (V_ABORT is set), which runs its body and continues in
 * abort_continue; that never returns to the handler, and no second call follows. */
abandon_request3:
	move.w	#0x2700,%sr
	lea	STACKTOP,%sp
	clr.b	BIOS_SYSTEM_MODE           /* the vertical blank is the BIOS's own again, coins and Start are held off */
	move.b	#0xFF,BIOS_GATE
	move.b	#1,V_ABORT                 /* the status stays 6 (the lead-in's) through DEMO_END and the blank and clear; it is rewritten in abort_continue */
	bsr	abort_wait                 /* masked, to the start of the next vertical blank */
1:	stop	#0x2000                    /* the blank is taken here; the handler's SYSTEM_INT1 does not return */
	move.w	#0x2700,%sr
	bra.s	1b

/* SYSTEM_INT1's tail while the title abort is pending (its body has run): the frame after the blank blanks the palette, the fix map and the
 * sprite lists, then the wait for the next blank and the hand-off of request 3. Entered inside the exception, the stack is dropped. */
abort_continue:
	move.w	#0x2700,%sr
	lea	STACKTOP,%sp
	clr.b	V_ABORT
	move.b	#3,REG_SOUND               /* a second Z80 reset in the middle of the return, as in leave_user */
	move.b	#0x02,BIOS_SYSTEM_MODE
	bsr	abort_blank
	move.b	#2,BIOS_SYSRET_STATUS      /* early in the frame's work (+122, about 83,600 cycles in): the attract code, and the countdown is reloaded by issue_request */
	bsr	abort_wait                 /* to the next blank: the hand-off line follows in issue_request */
	move.b	#1,V_HANDSHORT
.if ABORT_RUN
	bsr	abort_run
.endif
	moveq	#3,%d0
	bra	issue_request

/* The SYSTEM_IO body runs once more at the end of the wait (the sixth run of the abort, entry values $1F to $1A of the pulse byte):
 * it counts the call counter, the nine-call timers, the clock and the pulse byte, and its length is absorbed by the wait. */
abort_run:
	addq.l	#1,BIOS_FRAME_COUNTER
	tst.b	V_PULSE
	beq.s	1f
	subq.b	#1,V_PULSE
1:	subq.b	#1,V_SIOTICK
	bpl.s	2f
	move.b	#8,V_SIOTICK
2:	subq.b	#1,V_CLK
	bpl.s	3f
	move.b	#59,V_CLK
3:	rts

/* The wait of the title abort: to the next vertical blank, a watchdog write each pass, the interrupts masked, so no other
 * interrupt ends it early. A request left over
 * from before is dropped first. Inside the blank already: that one is waited out. Clobbers d2. */
	.equ VBL_COUNT,      0x1F1         /* the raster counter of scanline 249, where the vertical blank begins */
abort_wait:
	move.w	#4,REG_IRQACK
1:	move.b	%d0,REG_WATCHDOG
	move.w	REG_LSPCMODE,%d2
	lsr.w	#7,%d2
	cmp.w	#VBL_COUNT,%d2
	bcc.s	1b
2:	move.b	%d0,REG_WATCHDOG
	move.w	REG_LSPCMODE,%d2
	lsr.w	#7,%d2
	cmp.w	#VBL_COUNT,%d2
	bcs.s	2b
	rts

/* The title abort's blank, run in the frame after the vertical blank: the palette (22.4k cycles), the fix map
 * at 34 cycles a word with a watchdog write each (1280 words), SCB2-4 at 18 a word (1536 words, lsp_1st), SCB1's 32 words. */
abort_blank:
	bsr	palette_clear0
	bsr	fix_blank_slow
	bra	lsp_1st

/* The fix map blank, 1280 words $0020 at modulo 1: 8 + 16 + 10 = 34 cycles a word. Clobbers d0, d1, a0. */
fix_blank_slow:
	move.w	#1,REG_VRAMMOD
	move.w	#0x7000,REG_VRAMADDR
	lea	REG_VRAMRW,%a0
	move.w	#1279,%d0
	move.w	#0x0020,%d1
1:	move.w	%d1,(%a0)
	move.b	%d0,REG_WATCHDOG
	dbf	%d0,1b
	rts

/* after a coin, in the frame before the request 3 entry the fix layer and the sprite lists go blank. title_blank_if3 is
 * the same for a return that will launch request 3 (the launch rule of sr_request2: MVS, credits in, $D00043 clear). */
title_blank_if3:
.ifdef MVS
	tst.w	BK_CREDITS
	beq.s	1f
	tst.b	BK_COMPULSE
	beq.s	title_blank
1:	rts
.else
	bra	palette_clear0             /* AES: the next entry sees an all-zero palette */
.endif
title_blank:
	bsr	palette_clear0             /* palette bank 0 to zero, the fix map $0020 in one run, the sprite tables and SCB1's even words */
	bsr	fix_blank
	bra	lsp_1st

/* ---- vertical blank for the BIOS's own screens ---- */
boot_irq1:
	move.w	#4,REG_IRQACK
	move.b	%d0,REG_WATCHDOG
	addq.l	#1,V_TICK
	rte

/* d0.b = SYSTEM_INT1 calls to wait for; the cartridge's vector table routes the vertical blank there while the mode is 0 */
wait_int1_frames:
	move.l	BIOS_FRAME_COUNTER,%d1
	moveq	#0,%d2
	move.b	%d0,%d2
	add.l	%d2,%d1
1:	stop	#0x2000
	move.w	#0x2700,%sr
	cmp.l	BIOS_FRAME_COUNTER,%d1
	bhi.s	1b
	rts

/* d0.l = frames to wait; interrupts are lowered while waiting */
wait_frames:
	move.l	V_TICK,%d1
	add.l	%d0,%d1
1:	stop	#0x2000
	move.w	#0x2700,%sr
	move.b	%d0,REG_WATCHDOG
	cmp.l	V_TICK,%d1
	bhi.s	1b
	rts

err_loop:
	move.w	#0x2700,%sr
	move.b	%d0,REG_WATCHDOG
	bra.s	err_loop

ignore_rte:
	rte

just_return:
	rts

/* ---- cartridge ---- */
cart_check:
	cmp.l	#0x4E454F2D,HDR_MAGIC      /* "NEO-" */
	bne.s	no_cart
	cmp.w	#0x4745,HDR_MAGIC+4        /* "GE" */
	bne.s	no_cart
	cmp.b	#0x4F,HDR_MAGIC+6          /* "O" */
	bne.s	no_cart
	move.l	HDR_SECURITY,%d0           /* an even, non-zero address ... */
	beq.s	no_cart
	btst	#0,%d0
	bne.s	no_cart
	movea.l	%d0,%a0
	movem.l	%d2-%d3,-(%sp)             /* ... of 122 bytes whose rotate-and-add sum is HDR_SUM: nothing else is checked (no size, vector table or bytes) */
	moveq	#0,%d2
	moveq	#0,%d3
	moveq	#(SECURITY_LEN/2)-1,%d1
1:	rol.l	#5,%d2
	move.w	(%a0)+,%d3
	add.l	%d3,%d2
	dbf	%d1,1b
	cmp.l	#HDR_SUM,%d2
	movem.l	(%sp)+,%d2-%d3             /* leaves the flags */
	bne.s	no_cart
	rts
no_cart:
	bsr	fix_clear
	lea	nocart_text(%pc),%a0
	move.l	#0x7000+10*32+15,%d1
	bsr	put_text
	moveq	#0,%d0
	move.w	#0x2000,%sr
3:	stop	#0x2000
	move.b	%d0,REG_WATCHDOG           /* static: no entry, no retry, the watchdog stays kicked */
	bra.s	3b
nocart_text:
	.asciz	"NO CARTRIDGE"
	.balign 2
/* a0 = zero-terminated text, d1 = fix-layer VRAM address of the first character (the next character is 32 further on): palette 0
 * tiles from the board fix ROM, one per character. Clobbers d0, d1, a0. */
put_text:
	move.w	#1,REG_VRAMMOD
1:	moveq	#0,%d0
	move.b	(%a0)+,%d0
	beq.s	2f
	move.w	%d1,REG_VRAMADDR
	move.w	%d0,REG_VRAMRW
	add.w	#32,%d1
	bra.s	1b
2:	rts

/* soft DIP layout of the cartridge's region -> BIOS_GAME_DIP: the six special-list bytes, then the high nibble of each of the ten
 * option-list bytes. The table pointer may lie in the $200000 window (the second MiB of the P ROM at boot). */
dip_copy:
	moveq	#0,%d0
	move.b	BIOS_COUNTRY_CODE,%d0
	lsl.w	#2,%d0
	lea	HDR_DIP_JP,%a1
	movea.l	(%a1,%d0.w),%a0
	move.l	%a0,%d1
	beq.s	9f
	btst	#0,%d1
	bne.s	9f
	cmp.l	#0x100000,%d1
	bcs.s	8f
	cmp.l	#0x200000,%d1
	bcs.s	9f
	cmp.l	#0x2FFFE0,%d1
	bhi.s	9f
8:	lea	BIOS_GAME_DIP,%a1
	lea	16(%a0),%a2                /* the six special-list bytes */
	moveq	#5,%d1
1:	move.b	(%a2)+,(%a1)+
	dbf	%d1,1b
	moveq	#9,%d1
2:	move.b	(%a2)+,%d0
	lsr.b	#4,%d0
	move.b	%d0,(%a1)+
	dbf	%d1,2b
9:	rts

.ifdef MVS
/* ---- backup RAM ---- */
backup_open:
	moveq	#0,%d0
	move.b	%d0,LATCH_SRAMUNLK
	lea	bk_marker_text(%pc),%a0
	lea	BK_MARKER,%a1
	moveq	#14,%d1
1:	cmpm.b	(%a0)+,(%a1)+
	dbne	%d1,1b
	beq.s	bk_valid
	/* not formatted: clear 64 KiB, then the marker */
	lea	BACKUP,%a1
	move.w	#0x3FFF,%d1
	moveq	#0,%d2
2:	move.l	%d2,(%a1)+
	dbf	%d1,2b
	move.b	%d0,REG_WATCHDOG
	lea	bk_marker_text(%pc),%a0
	lea	BK_MARKER,%a1
	moveq	#14,%d1
3:	move.b	(%a0)+,(%a1)+
	dbf	%d1,3b
	move.w	#0x303B,BK_TIMER           /* fresh backup RAM: the start-compulsion timer reload, 30 seconds 59 frames */
	move.b	#2,BK_SLOTS                /* the slot count and the byte after the slot cursor, as a fresh machine holds them */
	move.b	#0xFF,BK_D5E
bk_valid:
	moveq	#-1,%d0                    /* the first slot that wants the system eye-catcher: the cartridge's own, slot 0, when its flag is 0 */
	tst.b	HDR_EYECATCH
	bne.s	1f
	moveq	#0,%d0
1:	move.b	%d0,BK_FIRST_EC
	/* find this game's directory entry by its NGH number */
	move.w	HDR_NGH,%d2
	clr.l	V_BKENT
	clr.b	V_NEWGAME
	lea	BK_DIR,%a1
	moveq	#BK_DIR_COUNT-1,%d1
4:	cmp.w	(%a1),%d2
	beq	bk_found
	addq.l	#8,%a1
	dbf	%d1,4b
	/* new game: first empty entry; data goes after the last allocated block */
	move.b	#1,V_NEWGAME
	tst.w	%d2
	beq	bk_done
	lea	BK_DIR,%a1
	move.l	#BK_DATA,%d3               /* next free address */
	suba.l	%a2,%a2
	moveq	#BK_DIR_COUNT-1,%d1
5:	move.w	(%a1),%d0
	bne.s	6f
	move.l	%a2,%d0
	bne.s	7f
	movea.l	%a1,%a2
	bra.s	7f
6:	moveq	#0,%d0
	move.w	2(%a1),%d0
	add.l	4(%a1),%d0
	cmp.l	%d3,%d0
	bls.s	7f
	move.l	%d0,%d3
7:	addq.l	#8,%a1
	dbf	%d1,5b
	move.l	%a2,%d0
	beq.s	bk_done                    /* directory full */
	moveq	#0,%d4
	move.w	HDR_BKSIZE,%d4
	cmp.w	#4096,%d4
	bls.s	8f
	move.w	#4096,%d4
8:	addq.l	#1,%d4
	and.l	#0xFFFFFFFE,%d4            /* word-align the size */
	move.l	%d3,%d0
	add.l	%d4,%d0
	cmp.l	#BK_DATA_END,%d0
	bhi.s	bk_done
	move.w	%d2,(%a2)
	move.w	%d4,2(%a2)
	move.l	%d3,4(%a2)
	move.l	%a2,V_BKENT
	movea.l	%d3,%a3
	lsr.w	#1,%d4
	subq.w	#1,%d4
	moveq	#0,%d0
9:	move.w	%d0,(%a3)+
	dbf	%d4,9b
	bra.s	bk_done
bk_found:
	move.l	%a1,V_BKENT
	bsr	backup_load
bk_done:
	rts

/* the backup RAM format marker: games check for this text to know the backup RAM is formatted */
bk_marker_text:
	.ascii	"BACKUP RAM OK !"
	.byte	0

/* V_BKENT -> copy the stored block into the game's RAM block (pointer $10E, size $112) */
backup_load:
	movea.l	V_BKENT,%a1
	move.l	%a1,%d0
	beq.s	1f
	movea.l	HDR_BKPTR,%a0
	movea.l	4(%a1),%a2
	moveq	#0,%d1
	move.w	2(%a1),%d1
	moveq	#0,%d0
	move.w	HDR_BKSIZE,%d0
	cmp.w	%d1,%d0
	bcc.s	2f
	move.w	%d0,%d1
2:	bra.s	4f
3:	move.b	(%a2)+,(%a0)+
4:	dbf	%d1,3b
1:	rts

/* game's RAM block -> backup RAM (between unlock and lock) */
backup_save:
	movea.l	V_BKENT,%a1
	move.l	%a1,%d0
	beq.s	1f
	moveq	#0,%d0
	move.b	%d0,LATCH_SRAMUNLK
	movea.l	HDR_BKPTR,%a0
	movea.l	4(%a1),%a2
	moveq	#0,%d1
	move.w	2(%a1),%d1
	moveq	#0,%d0
	move.w	HDR_BKSIZE,%d0
	cmp.w	%d1,%d0
	bcc.s	2f
	move.w	%d0,%d1
2:	bra.s	4f
3:	move.b	(%a0)+,(%a2)+
4:	dbf	%d1,3b
	move.b	%d0,LATCH_SRAMLOCK
1:	rts
.else
backup_save:
	rts
.endif
