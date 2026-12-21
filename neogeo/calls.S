/* SPDX-License-Identifier: MPL-2.0
 *
 * The BIOS calls: FIX_CLEAR, LSP_1st, MESS_OUT, CREDIT_CHECK, CREDIT_DOWN, READ_CALENDAR, SETUP_CALENDAR, CARD, CARD_ERROR,
 * CONTROLLER_SETUP, HOW_TO_PLAY. Contracts: README.md.
 */

/* FIX_CLEAR: every fix cell tile $FF palette 0, the last column tile $20. Clobbers d0, d1, a0. The loops write through (a0) at 18 cycles a
 * word (30 lines for the 1280 words, 23,248 cycles); the call itself writes one return address. */
fix_clear:
	bsr.s	fix_clear_run
	move	#0,%ccr                    /* the call returns with every flag clear */
	rts
fix_clear_run:
	move.w	#1,REG_VRAMMOD
	move.w	#0x7020,REG_VRAMADDR       /* write order: $7020-$74DF, $74E0-$74FF, then back to $7000-$701F */
	lea	REG_VRAMRW,%a0
	move.w	#1215,%d0
	move.w	#0x00FF,%d1
1:	move.w	%d1,(%a0)
	dbf	%d0,1b
	move.w	#31,%d0
	move.w	#0x0020,%d1
2:	move.w	%d1,(%a0)
	dbf	%d0,2b
	move.w	#0x7000,REG_VRAMADDR
	move.w	#31,%d0
	exg	%d2,%d2                    /* d1 still holds $0020: the load is gone, this 6-cycle op brings the call to 23,248 cycles */
3:	move.w	%d1,(%a0)
	dbf	%d0,3b
	rts

/* The fix map blank of the title transition: all 1280 words $0020 in one run at modulo 1. Clobbers d0, d1, a0. */
fix_blank:
	move.w	#1,REG_VRAMMOD
	move.w	#0x7000,REG_VRAMADDR
	lea	REG_VRAMRW,%a0
	move.w	#1280/8-1,%d0
	move.w	#0x0020,%d1
1:	.rept	8
	move.w	%d1,(%a0)
	.endr
	dbf	%d0,1b                     /* eight writes a pass: the boot's own run, not a call of the cartridge's, so its length is free */
	rts

/* LSP_1st: SCB2 = $0FFF, SCB3 = 0, SCB4 = $BE00 for all 512 sprites, then sprite 0's SCB1 even words = $00FF (32 writes at modulo 2;
 * the odd words keep what they held). Clobbers d0, d1, a0. Same loop and stack rules as FIX_CLEAR (38 lines). */
lsp_1st:
	bsr.s	lsp_run
	move	#0,%ccr                    /* every flag clear */
	rts
lsp_run:
	move.w	#1,REG_VRAMMOD
	move.w	#0x8000,REG_VRAMADDR
	lea	REG_VRAMRW,%a0
	move.w	#511,%d0
	move.w	#0x0FFF,%d1
1:	move.w	%d1,(%a0)
	dbf	%d0,1b
	move.w	#511,%d0
	moveq	#0,%d1
2:	move.w	%d1,(%a0)
	dbf	%d0,2b
	move.w	#511,%d0
	move.w	#0xBE00,%d1
3:	move.w	%d1,(%a0)
	dbf	%d0,3b
sprite0_even:
	move.w	#2,REG_VRAMMOD
	move.w	#0,REG_VRAMADDR
	lea	REG_VRAMRW,%a0
	move.w	#31,%d0
	move.w	#0x00FF,%d1
4:	move.w	%d1,(%a0)
	dbf	%d0,4b
	rts

/* SCB1's attribute words: the odd words $0001-$4F5F (sprites 0-316 and the first 16 odd words of sprite 317, 10160 words) are
 * $FFFF at the end of the boot set-up, the even words stay 0 (sprite 0's $00FF come with lsp_1st). A cartridge that draws sprites writes
 * its own; no picture depends on it (every sprite's height is 0). Eight writes a pass: 94k cycles, under half a frame. Clobbers d0, d1, a0. */
scb1_attr_fill:
	move.w	#2,REG_VRAMMOD
	move.w	#1,REG_VRAMADDR
	lea	REG_VRAMRW,%a0
	moveq	#-1,%d1
	move.w	#10160/8-1,%d0
1:	.rept	8
	move.w	%d1,(%a0)
	.endr
	dbf	%d0,1b
	rts

/* SCB1 beyond sprite 0, once after request 0: words 8-63 of sprites 1-36 are the pair ($00FF, $0000) at modulo 1; the first
 * eight words of each sprite are left alone; sprite 0's even words go before and after. Clobbers d0-d3, a0. */
scb1_fill:
	bsr	sprite0_even
	move.w	#1,REG_VRAMMOD
	move.w	#0x0048,%d2                /* sprite 1, word 8 */
	moveq	#35,%d3
	move.w	#0x00FF,%d1
1:	move.w	%d2,REG_VRAMADDR
	moveq	#27,%d0
2:	move.w	%d1,(%a0)
	clr.w	(%a0)
	dbf	%d0,2b
	add.w	#0x40,%d2
	dbf	%d3,1b
	bra	sprite0_even

/* MESS_OUT: run the messages in the buffer at $10FF00 up to BIOS_MESS_POINT, then empty the buffer. An entry is a long: non-zero
 * is the address of a command stream, 0 means the stream follows inline. A command is a word, parameter in the high byte and code
 * in the low byte: 0 end of stream, 1 data format (parameter bit 1 word data else bytes, bit 0 counted else end-code terminated;
 * the next word is the count or end code, and for byte data the attribute in its high byte), 2 VRAM modulo (signed parameter),
 * 3 VRAM address (next word, remembered), 4 data pointer (next long) and copy, 5 add the next word to the remembered address
 * and write it, 6 copy again from the current pointer, 7 data inline then the stream rounds up to even, 8 two-row text (modulo 32,
 * the first row starts at the current VRAM address, tile = parameter << 8 | character up to $FF, then the remembered address + 1 is
 * written and the second row has tile + $100; the stream rounds up to even), 9 the same with a character remap,
 * 10 call (next long), 11 return, 12 write the next word the parameter's count (0 = 256) of times, 13 write the next word the
 * parameter's count of times, adding 1 to its low byte each time. A code of 14 or more ends everything: the buffer is emptied and
 * the busy flag cleared. The call stack is at $10FECA, its pointer at $10FEC6. Keeps a5 only and saves nothing on the stack: the deepest
 * write is two return addresses. */
mess_out:
	tst.b	BIOS_MESS_BUSY
	bne.s	mo_ret
	lea	MESS_BUFFER,%a0
	movea.l	BIOS_MESS_POINT,%a1
	cmpa.l	%a1,%a0
	bcc.s	mo_empty
	move.l	#MESS_STACK,BIOS_MESS_SP
	lea	REG_VRAMRW,%a6
	moveq	#0,%d7
	move.w	V_MADDR,%d7              /* the remembered address lives in d7's low word during the call (one write back at the end) */
	move.l	(%a0)+,%d0               /* the first record, outside the loop: the loop's record gap (below) is not paid by it */
	bne.s	mo_ptr1
	exg	%a0,%a2                  /* an inline first record is 2 cycles longer than a move; a0 is rebuilt below */
	bsr.s	mess_cmds
	movea.l	%a2,%a0
	bra.s	mo_next
mo_ptr1:
	exg	%d2,%d2                  /* a pointer first record is 10 cycles longer: the 6-cycle exchange and a nop */
	nop
	movea.l	%d0,%a2
	bsr.s	mess_cmds
mo_next:
	cmpa.l	%a1,%a0
	bcc.s	mo_done
	.rept	MO_GAP_PAD
	nop                              /* pads the gap between two records */
	.endr
	move.l	(%a0)+,%d0
	bne.s	mo_ptrn
	exg	%a0,%a2                  /* a following inline record is 4 cycles longer: two exchanges */
	bsr.s	mess_cmds
	exg	%a2,%a0
	bra.s	mo_next
mo_ptrn:
	exg	%d0,%a2                  /* a following pointer record is 12 cycles longer: the exchange (2 over a move) and the branch back (10) */
	bsr.s	mess_cmds
	bra.s	mo_next
mo_done:
.ifdef MVS
	.rept	MO_BUSY_PAD
	nop                              /* the busy call at the vertical blank is padded by 36 cycles */
	.endr
.endif
	move.w	%d7,V_MADDR
	move.l	#MESS_BUFFER,BIOS_MESS_POINT
	ori	#4,%ccr                  /* the zero flag comes back set (the documented result) */
mo_ret:
	rts
mo_empty:
	.rept	MO_EMPTY_PAD
	nop                              /* the empty call is 210 cycles (the instructions of this path make 148) */
	.endr
	exg	%d2,%d2                  /* 6 cycles for the 4 of the nop the pad is one short of (+2) */
	move.l	#MESS_BUFFER,BIOS_MESS_POINT
	ori	#4,%ccr
	rts

/* a2 = command words; returns with a2 after the stream's end word (a1 = 0 when everything must stop).
 * mc_fetch is the dispatch: fetch a command, split it (d0 = parameter, d1 = code) and jump to its handler. A handler normally ends with
 * a branch back to mc_next; codes 1 and 3 repeat the dispatch in place instead (10 cycles less than the branch, 8 of them made up by
 * two nops: 2 cycles shorter than before) and codes 2 and 7 end with a long jump (2 cycles longer than the branch). */
	.macro mc_fetch
	move.w	(%a2)+,%d0
	moveq	#0,%d1
	move.b	%d0,%d1
	lsr.w	#8,%d0
	cmp.b	#14,%d1
	bcc.s	mc_abort
	lea	mc_table(%pc),%a4
	add.w	%d1,%d1
	move.w	(%a4,%d1.w),%d1
	jmp	(%a4,%d1.w)
	.endm

mess_cmds:
mc_next:
	mc_fetch
mc_table:
	.word	mc_end-mc_table, mc_fmt-mc_table, mc_mod-mc_table, mc_addr-mc_table
	.word	mc_data-mc_table, mc_add-mc_table, mc_again-mc_table, mc_inline-mc_table
	.word	mc_text-mc_table, mc_text9-mc_table, mc_call-mc_table, mc_ret-mc_table
	.word	mc_words-mc_table, mc_count-mc_table
mc_abort:
	move.l	#MESS_BUFFER,BIOS_MESS_POINT
	clr.b	BIOS_MESS_BUSY
	suba.l	%a1,%a1
mc_end:
	rts
mc_fmt:
	move.b	%d0,%d4
	move.w	(%a2)+,%d5
	move.w	%d5,%d6
	clr.b	%d6                      /* the attribute is the high byte */
	nop
	nop
	mc_fetch                         /* in place of the branch back: 2 cycles shorter */
mc_mod:
	ext.w	%d0
	move.w	%d0,2(%a6)               /* REG_VRAMMOD: a6 is REG_VRAMRW, the modulo port is 2 above it */
	jmp	(mc_next).l              /* a long jump: 2 cycles longer than the branch */
mc_addr:
	move.w	(%a2)+,%d7
	move.w	%d7,-2(%a6)              /* REG_VRAMADDR is 2 below it */
	nop
	nop
	mc_fetch                         /* in place of the branch back: 2 cycles shorter */
mc_add:
	add.w	(%a2)+,%d7
	move.w	%d7,-2(%a6)
	bra	mc_next
mc_data:
	movea.l	(%a2)+,%a3
mc_again:
	bsr	mo_copy
	bra	mc_next
mc_inline:
	movea.l	%a2,%a3
	bsr	mo_copy
	move.l	%a3,%d0
	addq.l	#1,%d0
	bclr	#0,%d0                   /* rounded up to even */
	movea.l	%d0,%a2
	jmp	(mc_next).l              /* a long jump: 2 cycles longer than the branch */
mc_text9:
	bset	#16,%d4                  /* bit 16 of d4: remap the characters */
	lsl.w	#8,%d0                   /* tile high byte = the parameter */
	move.w	#32,2(%a6)               /* the first row starts at the VRAM address as it stands */
	movea.l	%a2,%a4
	bsr	mo_row
	addq.w	#1,%d7
	move.w	%d7,-2(%a6)
	add.w	#0x100,%d0               /* the second row: tile + $100 (the parameter + 1: its bit 0 flips for the remap) */
	movea.l	%a2,%a4
	bsr	mo_row
	bra.s	mc_text_end
/* code 8: both rows inline (320 + 84 a character); d0's low byte is replaced by each character */
mc_text:
	lsl.w	#8,%d0
	move.w	#32,2(%a6)
	movea.l	%a2,%a4
1:	move.b	(%a4)+,%d0
	cmp.b	#0xFF,%d0
	beq.s	2f
	move.w	%d0,(%a6)
	bra.s	1b
2:	addq.w	#1,%d7
	move.w	%d7,-2(%a6)
	add.w	#0x100,%d0
	movea.l	%a2,%a4
3:	move.b	(%a4)+,%d0
	cmp.b	#0xFF,%d0
	beq.s	4f
	move.w	%d0,(%a6)
	bra.s	3b
4:	.rept	MO_TEXT_PAD
	nop
	.endr
mc_text_end:
	move.l	%a4,%d0
	addq.l	#1,%d0
	bclr	#0,%d0
	movea.l	%d0,%a2
	bra	mc_next
mc_call:
	move.l	(%a2)+,%d1
	movea.l	BIOS_MESS_SP,%a4
	cmpa.l	#MESS_STACK+28,%a4
	bhi	mc_next                  /* the stack is full: the call is skipped */
	move.l	%a2,(%a4)+
	move.l	%a4,BIOS_MESS_SP
	movea.l	%d1,%a2
	bra	mc_next
mc_ret:
	movea.l	BIOS_MESS_SP,%a4
	cmpa.l	#MESS_STACK,%a4
	bls	mc_end                   /* nothing to return to: the stream ends */
	move.l	-(%a4),%a2
	move.l	%a4,BIOS_MESS_SP
	bra	mc_next
mc_words:
	subq.b	#1,%d0                   /* the count - 1 for dbf; a count of 0 is 256 (the byte wraps to $FF, the high byte of d0 is 0) */
	move.w	(%a2)+,%d3
1:	move.w	%d3,(%a6)
	nop                              /* 22 cycles a word */
	dbf	%d0,1b
	bra	mc_next
mc_count:
	subq.b	#1,%d0
	move.w	(%a2)+,%d3
1:	move.w	%d3,(%a6)
	addq.b	#1,%d3                   /* the low byte only: no carry into the high byte */
	nop                              /* 26 cycles a word */
	dbf	%d0,1b
	bra	mc_next

/* a4 = text, d0 = tile high byte (the parameter << 8), d4 bit 16 = remap: write
 * characters up to $FF; a4 is left after the $FF. A remapped character (below $20: + $80; $60-$7F: + $40) is masked with $F0FF
 * and, when the parameter's bit 0 is clear, its low byte gets + $40 (a byte add). a6 = REG_VRAMRW. */
mo_row:
	btst	#16,%d4
	bne.s	7f
1:	move.w	%d0,%d2                  /* the plain row: d0's low byte is 0, so the character replaces it */
	move.b	(%a4)+,%d2
	cmp.b	#0xFF,%d2
	beq.s	9f
	move.w	%d2,(%a6)
	bra.s	1b
7:	moveq	#0,%d2
	move.b	(%a4)+,%d2
	cmp.b	#0xFF,%d2
	beq.s	9f
	cmp.b	#0x20,%d2
	bcc.s	3f
	add.b	#0x80,%d2
	bra.s	4f
3:	cmp.b	#0x60,%d2
	bcs.s	5f
	cmp.b	#0x7F,%d2
	bhi.s	5f
	add.b	#0x40,%d2
4:	or.w	%d0,%d2
	and.w	#0xF0FF,%d2
	btst	#8,%d0
	bne.s	6f
	add.b	#0x40,%d2
	bra.s	6f
5:	or.w	%d0,%d2
6:	move.w	%d2,(%a6)
	bra.s	7b
9:	rts

/* a3 = data, d4 = format (bit 0 counted, bit 1 word data), d5 = count or end code, d6 = attribute for byte data; a3 ends after
 * the data (and the end code). One loop per format with the format tests outside it: a word costs two to five instructions. */
mo_copy:
	btst	#0,%d4
	beq.s	mo_coded
	moveq	#0,%d2
	btst	#1,%d4
	bne.s	1f
	move.b	%d5,%d2
	beq.s	9f
	subq.w	#1,%d2
	move.w	%d6,%d3                  /* the attribute is the high byte; each data byte replaces the low one */
2:	move.b	(%a3)+,%d3
	move.w	%d3,(%a6)
	nop                              /* 30 cycles a byte */
	dbf	%d2,2b
9:	rts
1:	move.w	%d5,%d2
	beq.s	9b
	subq.w	#1,%d2
3:	move.w	(%a3)+,(%a6)
	nop                              /* 26 cycles a word */
	dbf	%d2,3b
	rts
mo_coded:
	.rept	MO_INL_PAD
	nop                              /* an end-code group is 260 + 38 a word; the loop is 38, the rest of this code 24 cycles short of it */
	.endr
	btst	#1,%d4
	bne.s	8f
	move.w	%d6,%d3
6:	move.b	(%a3)+,%d3
	cmp.b	%d5,%d3
	beq.s	9b
	move.w	%d3,(%a6)
	bra.s	6b
8:	move.w	(%a3)+,%d3
	cmp.w	%d5,%d3
	beq.s	9b
	move.w	%d3,(%a6)
	bra.s	8b

/* CREDIT_CHECK. d0 = the credits (BCD, upper bytes 0), d1 = the decrement looked at, a0 walks the decrement bytes. A
 * player's decrement that the credits do not cover is cleared and the credits count as 0 for the next check. Player 1 is covered by
 * dec <= credits, player 2 by dec < credits or dec = 0 (the documented rule). Mode 1 with player 1's decrement 0: player 2's is doubled
 * (BCD) in d1 only, never written back, and checked once. Every call past the first early exit clears the word $10FDB2-3 (players 3, 4).
 * Condition codes: the last check covered: Z when the credits left (credits - that decrement, returned in d0) are 0, else 0; the last
 * check short: X+Z, d0 = 0. X is clear otherwise. Lengths per case (the cycle counts are 68000 counts from the jump-table
 * entry): first early exit 68, bit 6 of $300001 clear 134, mode not 1: 172 + P1 + P2, mode 1
 * with player 1's decrement not 0: 186 + P1 + P2, mode 1 with it 0: 190 + P2; P = 44 covered, 54 short. The code is one stream per case and
 * the nops are the difference to the natural length of each path. */
	.macro	cc_covered_tail pad
	.rept	\pad
	nop
	.endr
	clr.w	(%a0)                          /* 12: players 3 and 4 */
	sub.b	%d2,%d2                        /* 4: X clear, Z set */
	sbcd	%d1,%d0                        /* 6: the credits left; Z is cleared when they are not 0 */
	tst.l	%d0                            /* 4: N, V, C clear, Z = the credits left are 0, X as it is (clear) */
	rts
	.endm

/* player 2's check and the end of the call, used by the two paths that look at player 1 first (a0 at player 2's byte) */
	.macro	cc_player2
	move.b	(%a0)+,%d1
	cmp.b	%d0,%d1
	bcs.s	2f                             /* covered: 22 cycles */
	beq.s	3f
1:	clr.b	-1(%a0)                        /* short: the byte cleared, the credits count as 0 */
	neg.b	%d1                            /* the byte is not 0: X set, Z clear */
	moveq	#0,%d0                         /* Z set, X kept: the codes are X and Z, d0 = 0 */
	.rept	5
	nop
	.endr
	clr.w	(%a0)
	rts
3:	tst.b	%d1                            /* equal: covered only when both are 0 */
	bne.s	1b
2:	cc_covered_tail	7
	.endm

credit_check:
	tst.b	BIOS_MVS_FLAG                  /* 12 (the slot's jmp) + 16 */
	bne.s	2f                             /* 10 taken, 8 not */
	move	#4,%ccr                        /* AES: the first early exit, Z and nothing written */
	rts
2:	move.l	%d0,-4(%sp)                    /* one return address is written below the caller's stack pointer; any value */
	btst	#6,REG_WATCHDOG                /* the read of $300001 */
	bne.s	3f
	clr.w	BIOS_CREDIT_DEC1+2             /* the second early exit: Z, the word cleared */
	move	#4,%ccr
	rts
3:	moveq	#0,%d0
	move.b	BK_CREDITS,%d0
	lea	BIOS_CREDIT_DEC1,%a0
	cmp.b	#1,BIOS_USER_MODE              /* 136 cycles from the entry up to here */
	bne.s	cc_pp
	move.b	(%a0)+,%d1                     /* mode 1: player 1's byte first; 0 means player 2 pays double */
	bne.s	cc_b1
	move.b	(%a0)+,%d1                     /* player 1's decrement 0: player 2's, doubled in d1 */
	sub.b	%d2,%d2                        /* X clear, d2 = 0 */
	abcd	%d1,%d1
	cmp.b	%d0,%d1
	bcs.s	2f
	beq.s	3f
1:	clr.b	-1(%a0)                        /* the byte in memory, not the doubled one */
	subq.b	#1,%d2                         /* X set */
	moveq	#0,%d0
	clr.w	(%a0)
	rts
3:	tst.b	%d1
	bne.s	1b
2:	cc_covered_tail	0
cc_b1:	nop                                    /* the 14 cycles that mode 1 costs over the other modes, less what its dispatch spends more */
	nop
	cmp.b	%d0,%d1
	bls.s	1f
	clr.b	-1(%a0)
	moveq	#0,%d0
1:	cc_player2
cc_pp:	move.b	(%a0)+,%d1                     /* player 1: covered when its decrement is not more than the credits */
	cmp.b	%d0,%d1
	bls.s	1f
	clr.b	-1(%a0)                        /* short: the byte cleared, the credits count as 0 */
	moveq	#0,%d0
1:	cc_player2

/* CREDIT_DOWN (clobbers d2, d3, a0, a1; saves nothing on the stack): spend the decrements: unlock backup RAM, per non-zero player credits -= dec (BCD, floor 0) and six book-keeping
 * counters += 1, lock backup RAM. */
credit_down:
.ifndef MVS
	rts
.endif
	clr.b	BIOS_CFLAG
	move.b	#3,BIOS_SYSRET_STATUS      /* a game was paid for: the next SYSTEM_RETURN is its game over */
	move.b	%d0,LATCH_SRAMUNLK
	lea	BIOS_CREDIT_DEC1,%a1
	bsr.s	down_one
	lea	BIOS_CREDIT_DEC2,%a1
	bsr.s	down_one
	move.b	%d0,LATCH_SRAMLOCK
	rts

down_one:
	move.b	(%a1),%d2
	beq.s	2f
	move.b	BK_CREDITS,%d3
	andi	#0xEF,%ccr
	sbcd	%d2,%d3
	bcc.s	1f
	moveq	#0,%d3
1:	move.b	%d3,BK_CREDITS
	lea	book_counters(%pc),%a0
	moveq	#5,%d2
3:	movea.l	(%a0)+,%a1
	addq.l	#1,(%a1)
	dbf	%d2,3b
2:	rts
book_counters:
	.long	0xD08324, 0xD09B24, 0xD095D4, 0xD09DE4, 0xD0A194
	.long	0xD0A1A0                   /* the sixth: entry 0 of a 24-entry hour ring; the play clock that picks the hour is not built */

/* ---- calendar (uPD4990 through $380051 bit0 data in, bit1 clock, bit2 strobe; data out is bit 7 of $320001) ---- */
.ifdef MVS
/* d0.b = bit (0 or 1): data, data + clock, data */
rtc_bit:
	move.b	%d0,(%a0)
	move.b	%d0,%d3
	ori.b	#2,%d3
	move.b	%d3,(%a0)
	move.b	%d0,(%a0)
	rts

/* d0.b = 4-bit command, LSB first, then the strobe */
rtc_command:
	moveq	#3,%d4
1:	move.b	%d0,%d5
	and.b	#1,%d5
	exg	%d0,%d5
	bsr.s	rtc_bit
	exg	%d0,%d5
	lsr.b	#1,%d0
	dbf	%d4,1b
	move.b	#4,(%a0)
	move.b	%d2,(%a0)
	rts

read_calendar:
	movem.l	%d0-%d7/%a0-%a1,V_SAVE    /* the registers are kept in BIOS RAM, not on the cartridge's stack */
	lea	REG_RTCCTRL,%a0
	lea	REG_STATUS_A,%a1
	moveq	#0,%d2
	moveq	#3,%d0
	bsr.s	rtc_command                /* time read */
	moveq	#1,%d0
	bsr.s	rtc_command                /* register shift */
	moveq	#31,%d6                    /* 32 bits: seconds, minutes, hours, day */
	moveq	#0,%d7
1:	move.b	(%a1),%d3
	move.b	#2,(%a0)
	move.b	%d2,(%a0)
	lsr.l	#1,%d7
	tst.b	%d3
	bpl.s	2f
	bset	#31,%d7
2:	dbf	%d6,1b
	moveq	#19,%d6                    /* 20 more: weekday, month (hex), year, 4 spare */
	moveq	#0,%d5
3:	move.b	(%a1),%d3
	move.b	#2,(%a0)
	move.b	%d2,(%a0)
	lsr.l	#1,%d5
	tst.b	%d3
	bpl.s	4f
	bset	#31,%d5
4:	dbf	%d6,3b
	moveq	#12,%d6
	lsr.l	%d6,%d5
	move.b	%d7,BIOS_SECOND
	lsr.l	#8,%d7
	move.b	%d7,BIOS_MINUTE
	lsr.l	#8,%d7
	move.b	%d7,BIOS_HOUR
	lsr.l	#8,%d7
	move.b	%d7,BIOS_DAY
	move.b	%d5,%d0
	and.b	#15,%d0
	move.b	%d0,BIOS_WEEKDAY
	lsr.w	#4,%d5
	move.b	%d5,%d0
	and.b	#15,%d0
	cmp.b	#9,%d0
	bls.s	5f
	addq.b	#6,%d0                     /* month 10-12 to BCD */
5:	move.b	%d0,BIOS_MONTH
	lsr.w	#4,%d5
	move.b	%d5,BIOS_YEAR
	move.w	#CAL_PAD-1,%d0
7:	dbf	%d0,7b                     /* the call's length: 18 lines */
	movem.l	V_SAVE,%d0-%d7/%a0-%a1
	andi	#0xE0,%ccr                 /* all flags clear (the documented result) */
	rts

/* d1.b = byte: eight data bits, least significant first (clobbers d0, d3, d6) */
rtc_byte:
	moveq	#7,%d6
1:	move.b	%d1,%d0
	and.b	#1,%d0
	bsr	rtc_bit
	lsr.b	#1,%d1
	dbf	%d6,1b
	rts

/* d0.b = BCD -> d0.w binary; a byte with a nibble above 9 converts to 0. Clobbers d1 */
bcd_bin:
	moveq	#0,%d1
	move.b	%d0,%d1
	lsr.b	#4,%d1
	and.w	#0x0F,%d0
	cmp.w	#9,%d0
	bhi.s	1f
	cmp.w	#9,%d1
	bhi.s	1f
	mulu	#10,%d1
	add.w	%d1,%d0
	rts
1:	moveq	#0,%d0
	rts

/* month number 0-12: its length (month 0 acts as a 29-day month; February is 28 here, 29 in a leap year) and the days before it */
cal_len:
	.byte	29, 31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31, 0
cal_before:
	.word	0, 0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334

/* write the calendar from BIOS RAM. Year, month and day are converted from BCD (an invalid digit makes the value 0); a day beyond the
 * month's length is the only rejection (nothing is written and d7 comes back non-zero). Hour, minute and second are never checked.
 * The bytes go out as they stand in the buffer, except the month byte: (month << 4) + weekday, 0 = Sunday, the weekday of the date in
 * 20yy (one more, mod 7, for years 90-99). The buffer's own weekday byte is not used. */
setup_calendar:
	movem.l	%d0-%d6/%a0-%a1,V_SAVE
	moveq	#1,%d7                     /* error until the day passes */
	move.b	BIOS_YEAR,%d0
	bsr	bcd_bin
	move.w	%d0,%d4                    /* d4 = year */
	move.b	BIOS_MONTH,%d0
	bsr	bcd_bin
	move.w	%d0,%d5                    /* d5 = month */
	move.b	BIOS_DAY,%d0
	bsr	bcd_bin
	move.w	%d0,%d6                    /* d6 = day */
	cmp.w	#12,%d5
	bhi	sc_done                    /* months 13 and up are not defined: refused */
	lea	cal_len(%pc),%a0
	moveq	#0,%d2
	move.b	(%a0,%d5.w),%d2            /* the month's length */
	moveq	#0,%d3
	btst	#0,%d4
	bne.s	1f
	btst	#1,%d4
	bne.s	1f
	moveq	#1,%d3                     /* leap year (divisible by 4) */
1:	cmp.w	#2,%d5
	bne.s	2f
	add.w	%d3,%d2
2:	cmp.w	%d2,%d6
	bhi	sc_done
	/* weekday = (Jan 1 of the year + days before the month + leap day + day - 1) mod 7; Jan 1 2000 was a Saturday */
	moveq	#6,%d0
	add.w	%d4,%d0                    /* 6 + y */
	move.w	%d4,%d1
	addq.w	#3,%d1
	lsr.w	#2,%d1
	add.w	%d1,%d0                    /* + leap days before: (y + 3) / 4 */
	lea	cal_before(%pc),%a0
	add.w	%d5,%d5
	add.w	(%a0,%d5.w),%d0
	lsr.w	#1,%d5                     /* d5 = month again */
	cmp.w	#2,%d5
	bls.s	3f
	add.w	%d3,%d0                    /* the leap day lies before March and later */
3:	add.w	%d6,%d0
	addq.w	#6,%d0                     /* + day - 1, kept non-negative for day 0 */
	cmp.w	#90,%d4
	bcs.s	4f
	addq.w	#1,%d0                     /* years 90-99 */
4:	and.l	#0xFFFF,%d0
	divu	#7,%d0
	swap	%d0
	move.w	%d5,%d7
	lsl.b	#4,%d7                     /* the month byte */
	add.b	%d0,%d7
	lea	REG_RTCCTRL,%a0
	moveq	#0,%d2
	moveq	#1,%d0
	bsr	rtc_command                /* register shift */
	move.b	BIOS_SECOND,%d1
	bsr	rtc_byte
	move.b	BIOS_MINUTE,%d1
	bsr	rtc_byte
	move.b	BIOS_HOUR,%d1
	bsr	rtc_byte
	move.b	BIOS_DAY,%d1
	bsr	rtc_byte
	move.b	%d7,%d1
	bsr	rtc_byte
	move.b	BIOS_YEAR,%d1
	bsr	rtc_byte
	moveq	#2,%d0
	bsr	rtc_command                /* time set */
	moveq	#0,%d0
	bsr	rtc_command                /* hold */
	moveq	#0,%d7
sc_done:
	movem.l	V_SAVE,%d0-%d6/%a0-%a1
	rts
.else
read_calendar:
setup_calendar:
	rts
.endif

/* ---- memory card ---- */
/* CARD: with no card (both detect bits read 1) every command answers $80 and the card latches are touched; with a card the
 * command (BIOS_CARD_COMMAND) is answered as on a fresh unformatted card: 0 (format), 1, 3, 6 and 7 answer 0, 2, 4 and 5 answer
 * $82, anything else $FF. Latch order: $3A0019, $380011, for commands 0, 3, 6 then $3A0005 and $3A0017, the card
 * bus data (card_data), then the closing pair $3A0007, $3A0015. Commands 1, 2, 4 and 5 move no data;
 * command 7 copies a 16-byte string into the buffer. */
card:
	moveq	#0,%d0
	move.b	REG_STATUS_B,%d1
	and.b	#0x30,%d1
	cmp.b	#0x30,%d1
	bne.s	1f
	move.b	#0x80,BIOS_CARD_ANSWER
	bra.s	3f
1:	move.b	%d0,LATCH_CRDNORMAL
	move.b	%d0,REG_CRDBANK
	move.b	BIOS_CARD_COMMAND,%d1
	moveq	#-1,%d0
	cmp.b	#8,%d1
	bcc.s	2f
	and.w	#7,%d1
	move.b	card_answers(%pc,%d1.w),%d0
2:	move.b	%d0,BIOS_CARD_ANSWER
	moveq	#0,%d0
	move.b	BIOS_CARD_COMMAND,%d1
	cmp.b	#1,%d1
	bne.s	4f
	clr.w	BIOS_CARD_SUB              /* command 1 clears the whole word */
	bra.s	5f
4:	cmp.b	#2,%d1
	beq.s	6f
	cmp.b	#3,%d1
	bne.s	7f
6:	and.b	#0x0F,BIOS_CARD_SUB        /* commands 2 and 3 keep the low twelve bits (the word's low byte is not written) */
7:	tst.b	%d1
	beq.s	8f
	cmp.b	#3,%d1
	beq.s	8f
	cmp.b	#6,%d1
	beq.s	8f
	cmp.b	#7,%d1
	bne.s	5f
	bsr	card_id                    /* command 7: the identifying string, no latch and no bus access */
	bra.s	5f
8:	move.b	%d0,LATCH_CRDUNLK1         /* commands 0, 3 and 6 open the card bus */
	move.b	%d0,LATCH_CRDUNLK2
	bsr	card_data
5:
3:	move.b	%d0,LATCH_CRDLOCK2         /* the card latches are locked again at the end of the call */
	move.b	%d0,LATCH_CRDLOCK1
	move.w	#CARD_PAD-1,%d1
9:	dbf	%d1,9b                     /* the call's length: 4 lines */
	move	#0x08,%ccr                 /* the call returns with N set */
	rts
card_answers:
	.byte	0, 0, 0x82, 0, 0x82, 0x82, 0, 0

/* command 7: 16 bytes into the buffer at BIOS_CARD_START. The text is this BIOS's own. */
card_id:
	movem.l	%d1/%a0-%a1,V_SAVE2
	movea.l	BIOS_CARD_START,%a0
	lea	card_id_text(%pc),%a1
	moveq	#15,%d1
1:	move.b	(%a1)+,(%a0)+
	dbf	%d1,1b
	movem.l	V_SAVE2,%d1/%a0-%a1
	rts
card_id_text:
	.ascii	"reliaBIOS card 1"

/* a2 = bus address, d0.w = value, d1.w = count - 1: that many 16-bit writes, stride 2 */
card_fill:
1:	move.w	%d0,(%a2)+
	dbf	%d1,1b
	rts

/* The card bus data of commands 0, 3 and 6 on a fresh card. Every access is a 16-bit write; o N is $800000 + 2N.
 * All registers come back unchanged. */
card_data:
	movem.l	%d0-%d7/%a0-%a2,V_SAVE
	lea	0x800000,%a0
	moveq	#0,%d0
	move.b	BIOS_CARD_COMMAND,%d0
	beq	cd_format
	cmp.b	#3,%d0
	beq	cd_write
	/* command 6: $80001E = $FF, then 16 words from $800020: $0200 + byte i of the buffer (17 writes) */
	move.w	#0xFF,0x1E(%a0)
	movea.l	BIOS_CARD_START,%a1
	lea	0x20(%a0),%a2
	moveq	#15,%d1
1:	moveq	#0,%d0
	move.b	(%a1)+,%d0
	or.w	#0x0200,%d0
	move.w	%d0,(%a2)+
	dbf	%d1,1b
	bra	cd_done

/* command 3, size n = the word at BIOS_CARD_SIZE: 71 + n writes */
cd_write:
	move.w	#1,0x18A(%a0)
	move.w	#5,0x86(%a0)
	movea.l	BIOS_CARD_START,%a1
	lea	0x280(%a0),%a2
	move.w	BIOS_CARD_SIZE,%d1
	beq.s	2f
	subq.w	#1,%d1
1:	move.w	#0xFF00,%d0
	move.b	(%a1)+,%d0
	move.w	%d0,(%a2)+
	dbf	%d1,1b
2:	move.w	#0xFF00,%d0
	move.b	BIOS_CARD_FCB,%d0
	move.w	%d0,0x82(%a0)
	move.b	BIOS_CARD_FCB+1,%d0
	move.w	%d0,0x84(%a0)
	move.b	BIOS_CARD_SUB,%d0          /* the high byte of the word after its $0FFF mask (done in card) */
	move.w	%d0,0x80(%a0)
	moveq	#0,%d0
	move.b	%d0,LATCH_CRDUNLK1         /* the unlock pair again before the last stretch (two writes more than the 71 + n data accesses) */
	move.b	%d0,LATCH_CRDUNLK2
	move.w	#0xFF02,%d0
	lea	0x200(%a0),%a2
	moveq	#4,%d1
	bsr	card_fill
	move.w	#0xFF01,0x20A(%a0)
	move.w	#0xFF00,%d0
	lea	0x20C(%a0),%a2
	moveq	#57,%d1
	bsr	card_fill
	move.w	#0x0B,0x1A(%a0)
	move.w	#0x0B,0x1C(%a0)
	bra	cd_done

/* command 0, format: 6362 writes */
cd_format:
	move.w	#0xAAAA,(%a0)
	move.w	#0x5555,4(%a0)
	move.w	#0x55,(%a0)
	move.w	#0xAA,0x1000(%a0)
	moveq	#0,%d0
	move.w	%d0,(%a0)
	move.w	#0xFF55,%d0                /* o 0..2047: $FF55, then $FFAA */
	movea.l	%a0,%a2
	move.w	#2047,%d1
	bsr	card_fill
	move.w	#0xFFAA,%d0
	movea.l	%a0,%a2
	move.w	#2047,%d1
	bsr	card_fill
	moveq	#0,%d0                     /* o 0..2: 0 */
	movea.l	%a0,%a2
	moveq	#2,%d1
	bsr	card_fill
	/* o 3..2047: 2045 words: even i gives 4 * (i / 2 + 1), odd i gives (i / 2 + 2) >> 6, i = o - 3 */
	lea	6(%a0),%a2
	moveq	#0,%d4
	move.w	#1021,%d5
1:	move.w	%d4,%d2
	addq.w	#1,%d2
	lsl.w	#2,%d2
	move.w	%d2,(%a2)+
	move.w	%d4,%d3
	addq.w	#2,%d3
	lsr.w	#6,%d3
	move.w	%d3,(%a2)+
	addq.w	#1,%d4
	dbf	%d5,1b
	move.w	#4*1023,(%a2)+
	/* the header block: 213 writes */
	moveq	#0,%d0                     /* o 0..9 */
	movea.l	%a0,%a2
	moveq	#9,%d1
	bsr	card_fill
	move.w	#0x10,0x14(%a0)            /* o 10, o 11 */
	move.w	#0x1000,0x16(%a0)
	moveq	#0,%d0                     /* o 12..15 */
	lea	0x18(%a0),%a2
	moveq	#3,%d1
	bsr	card_fill
	move.w	#0x20,%d0                  /* o 16..31 */
	lea	0x20(%a0),%a2
	moveq	#15,%d1
	bsr	card_fill
	move.w	#0x4E,0x40(%a0)            /* o 32, then o 34, 36, 38, 40, 42, 44: the 7-character header magic */
	move.w	#0x45,0x44(%a0)
	move.w	#0x4F,0x48(%a0)
	move.w	#0x2D,0x4C(%a0)
	move.w	#0x47,0x50(%a0)
	move.w	#0x45,0x54(%a0)
	move.w	#0x4F,0x58(%a0)
	move.w	#0x80,0x5C(%a0)            /* o 46 */
	move.w	#2,0x60(%a0)               /* o 48 */
	move.w	#0xFF,%d0                  /* o 64 + 4k, k = 0..31 */
	lea	0x80(%a0),%a2
	moveq	#31,%d1
2:	move.w	%d0,(%a2)
	addq.l	#8,%a2
	dbf	%d1,2b
	moveq	#0,%d0                     /* o 192..255 = 0, then o 192..196 = 2 */
	lea	0x180(%a0),%a2
	moveq	#63,%d1
	bsr	card_fill
	moveq	#2,%d0
	lea	0x180(%a0),%a2
	moveq	#4,%d1
	bsr	card_fill
	moveq	#0,%d0                     /* o 256..319 = 0, then o 256..260 = 2 */
	lea	0x200(%a0),%a2
	moveq	#63,%d1
	bsr	card_fill
	moveq	#2,%d0
	lea	0x200(%a0),%a2
	moveq	#4,%d1
	bsr	card_fill
	move.w	#0x0A,0x1A(%a0)            /* o 13, o 14 */
	move.w	#0x0A,0x1C(%a0)
cd_done:
	movem.l	V_SAVE,%d0-%d7/%a0-%a2
	rts

card_error:
	rts

controller_setup:
	rts

how_to_play:
	rts
