/* SPDX-License-Identifier: MPL-2.0
 *
 * The start screen's palette and the eye-catcher: the reliaBIOS mark grows in from the left, then the wordmark rises and fades in.
 * Drawn on the fix layer from the open fix ROM (neogeo/sfix); the tile maps and colours are generated into eyecatch_data.inc.
 * Shown only on MVS and only when the cartridge header's eye-catcher flag ($114) is 0 (the AES model has no board fix ROM: its fix layer
 * is always the cartridge's, which this BIOS never draws from). The BIOS owns the screen then, so the animation plays at its full brand
 * length (EC_FRAMES vertical blanks, one record each) and the finished picture is held for EC_HOLD more: the repo's boot-length rule.
 * It runs after the cartridge's request 0 (or before the first request 2) and again at every full slot cycle (run_eyecatch in boot.S),
 * with the cartridge's vector table in force, so the waits count SYSTEM_INT1 calls (wait_int1_frames); each one kicks the watchdog.
 */

/* Palette 0: backdrop, colour 1 text, 2 the mark, 3 the wordmark (set per frame). */
boot_palette:
	move.w	#EC_GROUND,PALRAM+0x1FFE
	move.w	#EC_TEXT,PALRAM+2
	move.w	#EC_MARK,PALRAM+4
	rts

/* Palette bank 0 only to zero, bank 0 selected (the title transition). Clobbers d0-d6, a0, a1; d7 is kept. */
palette_clear0:
	move.l	%d7,-(%sp)
	moveq	#0,%d0
	moveq	#0,%d1
	moveq	#0,%d2
	moveq	#0,%d3
	moveq	#0,%d4
	moveq	#0,%d5
	moveq	#0,%d7
	suba.l	%a1,%a1
	move.b	%d0,LATCH_PALBANK0
	bsr.s	palette_bank_zero
	move.l	(%sp)+,%d7
	rts

/* Both palette banks to zero (our hand-off leaves an all-zero palette RAM so a cartridge starts from a known state), leaving bank 0 selected.
 * Clobbers d0-d6, a0, a1; d7 is kept. */
palette_clear:
	move.l	%d7,-(%sp)
	moveq	#0,%d0
	moveq	#0,%d1
	moveq	#0,%d2
	moveq	#0,%d3
	moveq	#0,%d4
	moveq	#0,%d5
	moveq	#0,%d7
	suba.l	%a1,%a1
	move.b	%d0,LATCH_PALBANK1
	bsr.s	palette_bank_zero
	move.b	%d0,LATCH_PALBANK0
	bsr.s	palette_bank_zero
	move.l	(%sp)+,%d7
	rts
palette_bank_zero:
	lea	PALRAM+0x2000,%a0
	move.w	#0x2000/32-1,%d6
2:	movem.l	%d0-%d5/%d7/%a1,-(%a0)    /* 32 bytes of zero a time */
	dbf	%d6,2b
	rts

boot_unpalette:
	move.w	#0,PALRAM+2
	move.w	#0,PALRAM+4
	move.w	#0,PALRAM+6
	move.w	#0,PALRAM+0x1FFE
	rts

/* EC_FRAMES frames, one vertical blank each, then EC_HOLD more blanks with the last picture up. Clobbers d0-d6, a0, a2. */
eyecatch:
	lea	eyec_frames(%pc),%a2
	move.w	#EC_FRAMES-1,%d3
1:	moveq	#1,%d0
	bsr	wait_int1_frames
	move.w	2(%a2),PALRAM+6            /* this step's wordmark colour */
	move.w	(%a2),%d0                  /* byte offset of the wordmark map to draw, or -1 */
	bmi.s	3f
	lea	eyec_word_maps(%pc),%a0
	adda.w	%d0,%a0
	move.w	#1,REG_VRAMMOD
	move.w	#EC_WORD_ADDR,%d4
	moveq	#EC_WORD_COLS-1,%d5
2:	move.w	%d4,REG_VRAMADDR
	moveq	#EC_WORD_ROWS-1,%d6
	/* a column of cells has consecutive map addresses */
4:	move.w	(%a0)+,REG_VRAMRW
	dbf	%d6,4b
	add.w	#32,%d4
	dbf	%d5,2b
3:	lea	4(%a2),%a0                 /* the mark: 8 columns of 8 cells */
	move.w	#1,REG_VRAMMOD
	move.w	#EC_MARK_ADDR,%d4
	moveq	#7,%d5
5:	move.w	%d4,REG_VRAMADDR
	moveq	#7,%d6
6:	move.w	(%a0)+,REG_VRAMRW
	dbf	%d6,6b
	add.w	#32,%d4
	dbf	%d5,5b
	adda.w	#EC_REC_SIZE,%a2
	dbf	%d3,1b
	moveq	#EC_HOLD,%d0
	bra	wait_int1_frames

	.balign 2
	.include "eyecatch_data.inc"
