/* SPDX-License-Identifier: MPL-2.0
 *
 * The start screen's palette and the eye-catcher: the modern startup (branding/README.md), the mark's bars growing in from the left, then
 * the wordmark rising and fading in. Drawn on the fix layer from the open fix ROM (neogeo/sfix); the colours and the cells each frame
 * changes are generated into eyecatch_data.inc.
 * Shown only on MVS and only when the cartridge header's eye-catcher flag ($114) is 0 (the AES model has no board fix ROM: its fix layer
 * is always the cartridge's, which this BIOS never draws from). The BIOS owns the screen then, so the animation plays at its full brand
 * length (EC_FRAMES vertical blanks, one record each) and the finished picture is held for EC_HOLD more: the repo's boot-length rule.
 * It runs after the cartridge's request 0 (or before the first request 2) and again at every full slot cycle (run_eyecatch in boot.S),
 * with the cartridge's vector table in force, so the waits count SYSTEM_INT1 calls (wait_int1_frames); each one kicks the watchdog.
 */

/* The text screens' colours in palette 0: backdrop, colour 1 text, 2 the card warning's other colour. */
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

/* The startup's sixteen colours into palette 0 and the backdrop (colour 0 of a fix tile shows the backdrop), and all of them back to zero
 * (a cartridge expects all-zero palette RAM). Clobbers d0, a0, a2. */
eyecatch_palette:
	lea	eyec_palette(%pc),%a2
	move.w	(%a2)+,PALRAM+0x1FFE
	lea	PALRAM+2,%a0
	moveq	#14,%d0
1:	move.w	(%a2)+,(%a0)+
	dbf	%d0,1b
	rts
eyecatch_unpalette:
	lea	PALRAM+2,%a0
	moveq	#14,%d0
1:	move.w	#0,(%a0)+
	dbf	%d0,1b
	move.w	#0,PALRAM+0x1FFE
	rts

/* EC_FRAMES frames, one vertical blank each, then EC_HOLD more blanks with the last picture up. A frame writes the cells that changed
 * (frame 0: the whole ground). Clobbers d0-d3, d6, a2. */
eyecatch:
	lea	eyec_frames(%pc),%a2
	move.w	#EC_FRAMES-1,%d3
1:	moveq	#1,%d0
	bsr	wait_int1_frames
	move.w	(%a2)+,%d6
	bra.s	3f
2:	move.w	(%a2)+,REG_VRAMADDR
	move.w	(%a2)+,REG_VRAMRW
3:	dbf	%d6,2b
	dbf	%d3,1b
	moveq	#EC_HOLD,%d0
	bra	wait_int1_frames

	.balign 2
	.include "eyecatch_data.inc"
