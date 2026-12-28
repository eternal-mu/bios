/* SPDX-License-Identifier: MPL-2.0
 * Power-up: the reset path in bios.S tests the header; everything else is here. A `55 AA` cartridge starts at once with no
 * other state touched. Anything else initialises the console and shows the reliaBIOS boot screen: the brand's Grow animation (its mark and wordmark,
 * generated at build time into boot_data.inc from branding/), the cartridge's lines, then the hand-off with the documented hand-off state.
 * The screen stays up BOOT_TOTAL frames (the expected boot length): the animation at its full length, then the finished picture holds. */
	.equ BOOT_TOTAL, 755	/* boot-screen frames; the cart marker reads at frame 770 on the headless core (15 frames of start-up and hand-off around the screen) */
	.text
	.equ BV_PREV, BOOT_VARS		/* the four bar widths drawn last frame */
	.equ BV_F, BOOT_VARS+4		/* frame number */
	.equ BV_STEP, BOOT_VARS+5	/* word step shown */
	.equ BV_TC, BOOT_VARS+6		/* tile column being drawn */
	.equ BV_HI, BOOT_VARS+7		/* last tile column to draw */
	.equ BV_X0, BOOT_VARS+8		/* left edge of the bar */
	.equ BV_NW, BOOT_VARS+9		/* its new width */
	.equ BV_M, BOOT_VARS+10		/* the column's pixel mask */
	.equ BV_RM, BOOT_VARS+11	/* the row mask of the tile row being drawn */
	.equ BV_SIZE, 0x35		/* the block borrowed from the stack area: saved to VRAM at the start, put back before the hand-off (Open 28) */
	.equ BV_SAVE, 0x0800		/* where in VRAM the block waits: just above the pattern generators, cleared again with them before the hand-off */

	.section .tN,"ax"
	.global boot_screen
boot_screen:
	call TURN_OFF_SOUND
	ld hl,0x0033
	ld (RAND_NUM),hl
	call controller_init
	xor a
	ld (DEFER_WRITES),a
	ld (MUX_SPRITES),a
	ld hl,0
	ld de,0x4000
	call FILL_VRAM		/* A is the clear value: zero */
	call MODE_1		/* 16 KiB addressing: before it the VDP scrambles addresses */
	ld hl,BOOT_VARS		/* the RAM the animation borrows holds the power-on bytes a game may read: keep them in VRAM meanwhile */
	ld de,BV_SAVE
	ld bc,BV_SIZE
	call WRITE_VRAM
	call LOAD_ASCII
	ld a,3
	ld de,BR_WORD_CODE
	ld hl,br_word_tiles
	ld iy,2*BR_WORD_COLS+32	/* 32 more = 256 bytes more: WRITE_VRAM writes C + 256 x (B - 1) bytes of a count with B set (programs expect it), so this writes the tiles' own */
	call boot_word		/* PUT_VRAM, with the hand-off's cycle and R kept */
	ld a,4
	ld de,0
	ld hl,br_colours
	ld iy,32
	call PUT_VRAM
	ld de,BR_WORD_AT
	ld a,BR_WORD_CODE
	ld b,BR_WORD_COLS
	call put_run
	ld hl,32
	add hl,de
	ex de,hl
	ld b,BR_WORD_COLS
	call put_run
	ld a,(CARTRIDGE)
	cp 0xAA
	jp nz,boot_nocart
	ld a,(CARTRIDGE+1)
	cp 0x55
	jp nz,boot_nocart
	/* the mark: 8 rows of 8 cells, the patterns drawn by the animation */
	ld de,BR_MARK_AT
	ld a,BR_MARK_CODE
	ld c,8
bs_mark:
	ld b,8
	call put_run
	ld hl,32
	add hl,de
	ex de,hl
	dec c
	jr nz,bs_mark
	ld ix,rows_anim
	call draw_title
	ld bc,0x01C0		/* display on, NMI off */
	call WRITE_REGISTER
	xor a
	ld hl,BV_PREV		/* the four widths, the frame number and the word step: six bytes in a row */
	ld b,6
bs_zero:
	ld (hl),a
	inc hl
	djnz bs_zero
bs_frame:
	call jingle_anim	/* wait_vblank, and this frame's sound (jingle.S) */
	ld a,(BV_F)
	ld l,a
	ld h,0
	ld e,l
	ld d,h
	add hl,hl
	add hl,hl
	add hl,de
	ld de,br_frames
	add hl,de
	call render_frame
	ld a,(BV_F)
	inc a
	ld (BV_F),a
	cp BR_FRAMES
	jr c,bs_frame
	ld hl,BOOT_TOTAL-BR_FRAMES	/* the finished picture holds: a 16-bit count, the animation's block is free for it */
bs_hold:
	call jingle_hold	/* wait_vblank (clobbers A only) and the sound (jingle.S) */
	nop			/* code-byte layout only: fuzz case PLAY_IT s2 #36 walks BIOS code as song data and hangs on one layout (an input a game cannot reach) */
	dec hl
	ld a,h
	or l
	jr nz,bs_hold
bs_done:
	ld bc,0x0180		/* display off, then put the hand-off state in place without anything showing */
	call WRITE_REGISTER
	ld hl,BOOT_VARS		/* Open 28: the borrowed RAM goes back to its power-on bytes */
	ld de,BV_SAVE
	ld bc,BV_SIZE
	call READ_VRAM
	/* Open 30: VRAM at hand-off differs from a clear only where the picture of a title screen does: the pattern codes above the
	 * first 16 logo codes are blank again, the colour table is set for groups 3 to 17 only, the name table holds the cartridge's lines on rows 14, 16 and 21. */
	xor a
	ld hl,0x0000+(BR_MARK_CODE+16)*8
	ld de,(256-BR_MARK_CODE-16)*8+BV_SIZE	/* and the block's waiting place just above */
	call FILL_VRAM
	xor a
	ld hl,0x2000
	ld de,3
	call FILL_VRAM
	xor a
	ld hl,0x2012
	ld de,14
	call FILL_VRAM
	xor a
	ld hl,0x1800
	ld de,0x0300
	call FILL_VRAM
	ld ix,rows_final
	call draw_title		/* the last VRAM data access: the read-ahead buffer holds a title byte */
	/* Open 31: the frame flag is set when the cartridge starts. Nothing reads the status from here on; one frame at the slowest rate passes. */
	ld bc,JINGLE_FLAG	/* 2500; less the sound's displaced turns (jingle.S) */
bs_flag:
	dec bc
	ld a,b
	or c
	jr nz,bs_flag
	ld bc,0x0180		/* the last control write: display off */
	call jingle_done
	ld hl,4
	ld (SAVED_COUNT),hl	/* what the last table write leaves; harmless to a game */
/* The words the expected title step leaves at $73AD-$73B4, laid out by pushes: 8 (the pattern entry's bytes), the second segment's
 * length, 4 (the year line's width) and the address of the third segment. $73A9-$73AC are not written. */
	ld hl,GAME_NAME
	call seg_len
	call seg_len
	ld sp,STACK-4
	push hl
	ld hl,4
	push hl
	ld l,b			/* H is 0 from the 4 */
	push hl
	ld l,8
	push hl
	ld sp,STACK
	ld bc,0x0180
	ld de,0
	ld ix,0x73F6
	ld iy,0x1C01
	ld hl,(START_GAME)
	ld a,0x80
	cp 0x80
	jp (hl)

	.section .tD,"ax"
rows_anim:			/* the title lines' rows while the animation plays, below the wordmark */
	.byte 17, 19, 21
rows_final:			/* and the rows the cartridge's lines keep at hand-off */
	.byte 14, 16, 21

boot_nocart:			/* no usable cartridge: a message, forever */
	ld a,0xF1
	ld hl,0x2000+BR_WORD_CODE/8
	ld de,BR_WORD_GROUPS
	call FILL_VRAM
	ld de,0x1800+17*32+9
	call vram_write_at
	ld hl,msg_nocart
bn_msg:
	ld a,(hl)
	or a
	jr z,bn_on
	out (VDP_DATA),a
	inc hl
	jr bn_msg
bn_on:
	ld bc,0x01C0
	call WRITE_REGISTER
bn_forever:
	jr bn_forever
msg_nocart:
	.asciz "NO CARTRIDGE"

wait_vblank:
wv_poll:
	in a,(VDP_CTRL)
	rla
	jr nc,wv_poll
	ret

/* DE = VRAM address: sets the write address. */
vram_write_at:
	ld a,e
	out (VDP_CTRL),a
	ld a,d
	or 0x40
	out (VDP_CTRL),a
	ret

/* A = first code, B = count, DE = name table address: writes consecutive codes. */
put_run:
	push af
	call vram_write_at
	pop af
pr_loop:
	out (VDP_DATA),a
	inc a
	djnz pr_loop
	ret

controller_init:
	out (STROBE_SEG0),a
	ld hl,(CONTROLLER_MAP)
	inc hl
	inc hl
	ld b,10
	xor a
ci_map:
	ld (hl),a
	inc hl
	djnz ci_map
	ld hl,DBNCE_BUFF
	ld b,22			/* the debounce buffer and both spinner counters */
ci_db:
	ld (hl),a
	inc hl
	djnz ci_db
	ld (S0_C0),a
	ld (S0_C1),a
	ld (S1_C0),a
	ld (S1_C1),a
	ret

	.section .tC,"ax"
/* The cartridge's title: three lines "A/B/C" centred on the rows IX points at. Registers only: no RAM. */
draw_title:
	ld hl,GAME_NAME
	ld c,3			/* lines left */
dt_part:
	push hl
	call seg_len		/* the segment's start stays on the stack */
	ld a,32
	sub b
	srl a
	ld e,a			/* the column */
	ld d,0
	ld l,(ix+0)
	inc ix
	ld h,0
	add hl,hl
	add hl,hl
	add hl,hl
	add hl,hl
	add hl,hl
	add hl,de
	ld de,0x1800
	add hl,de
	ex de,hl
	call vram_write_at
	pop hl
	ld a,b
	or a
	jr z,dt_next
dt_out:
	ld a,(hl)
	out (VDP_DATA),a
	inc hl
	djnz dt_out
dt_next:
	ld a,(hl)
	cp '/'
	ret nz
	inc hl
	dec c
	jr nz,dt_part
	ret

	.section .tD,"ax"
/* HL = a segment of the title: B = its length (at most 32, ends at a '/' or a NUL with no '/' after it in the window), HL = past it and past the '/' that ends it. */
seg_len:
	ld b,0
sl_next:
	ld a,(hl)
	cp '/'
	jr z,sl_sep
	or a
	jr nz,sl_cnt
	call sl_nul		/* a 00 counts when a '/' follows in the window, as programs expect */
	ret nz
sl_cnt:
	inc hl
	inc b
	bit 5,b		/* 32 reached */
	jr z,sl_next
	ret
sl_sep:
	inc hl
	ret
	.section .gap1,"ax"
/* HL at a 00, B = bytes counted. Z when a '/' lies in the rest of the 32-byte window, else NZ (the segment ends here). Keeps HL, B. */
sl_nul:
	push hl
	push bc
	ld a,32
	sub b
	ld c,a
	ld b,0
	ld a,'/'
	cpir
	pop bc
	pop hl
	ret
	.text

	.section .tD,"ax"
/* HL = a frame record (four bar widths, the word step). Draws what changed. */
render_frame:
	push hl
	ld de,4
	add hl,de
	ld a,(hl)		/* the word step: 0 none, 1 to 4 */
	pop hl
	push hl
	ld b,a
	ld a,(BV_STEP)
	cp b
	jr z,rf_bars
	ld a,b
	ld (BV_STEP),a
	or a
	jr z,rf_bars
	dec a
	ld e,a
	ld d,0
	ld hl,br_word_colours
	add hl,de
	ld a,(hl)
	ld hl,0x2000+BR_WORD_CODE/8
	ld de,BR_WORD_GROUPS
	call FILL_VRAM
rf_bars:
	pop hl
	ld de,BV_PREV
	ld ix,br_bars
	ld b,4
rf_bar:
	push bc
	push hl
	push de
	ld a,(hl)
	ld c,a			/* the new width */
	ld a,(de)
	ld b,a			/* the old width */
	cp c
	jr z,rf_skip
	ld a,c
	ld (de),a
	call draw_bar
rf_skip:
	ld a,(ix+1)
	add a,a
	add a,2
	ld e,a
	ld d,0
	add ix,de
	pop de
	inc de
	pop hl
	inc hl
	pop bc
	djnz rf_bar
	ret

	.section .tN,"ax"
/* IX = the bar, B = old width, C = new width: redraws the tile columns the bar's right edge moved through. */
draw_bar:
	ld a,c
	ld (BV_NW),a
	ld a,(ix+0)
	ld (BV_X0),a
	add a,b
	rrca
	rrca
	rrca
	and 0x1F
	ld (BV_TC),a
	ld a,(BV_X0)
	add a,c
	rrca
	rrca
	rrca
	and 0x1F
	cp 8
	jr c,db_hi_ok
	ld a,7
db_hi_ok:
	ld (BV_HI),a
db_col:
	ld a,(BV_TC)
	add a,a
	add a,a
	add a,a
	ld b,a			/* 8 x the column */
	ld a,(BV_X0)
	sub b
	jr nc,db_lo1
	xor a
db_lo1:
	cp 9
	jr c,db_lo2
	ld a,8
db_lo2:
	push af			/* the first covered pixel in this column */
	ld a,(BV_X0)
	ld c,a
	ld a,(BV_NW)
	add a,c
	sub b
	jr nc,db_hi1
	xor a
db_hi1:
	cp 9
	jr c,db_hi2
	ld a,8
db_hi2:
	ld e,a
	ld d,0
	ld hl,mask_tab
	add hl,de
	ld a,(hl)
	cpl
	ld c,a
	pop af
	ld e,a
	ld hl,mask_tab
	add hl,de
	ld a,(hl)
	and c
	ld (BV_M),a
	ld b,(ix+1)
	push ix
	pop hl
	inc hl
	inc hl
db_row:
	push bc
	ld c,(hl)		/* tile row */
	inc hl
	ld a,(hl)
	ld (BV_RM),a
	inc hl
	push hl
	ld l,c
	ld h,0
	add hl,hl
	add hl,hl
	add hl,hl
	ld a,(BV_TC)
	ld e,a
	ld d,0
	add hl,de
	ld de,BR_MARK_CODE
	add hl,de
	add hl,hl
	add hl,hl
	add hl,hl
	ex de,hl
	call vram_write_at
	ld a,(BV_RM)
	ld c,a
	ld d,8
db_px:
	rlc c
	ld a,0
	jr nc,db_put
	ld a,(BV_M)
db_put:
	out (VDP_DATA),a
	dec d
	jr nz,db_px
	pop hl
	pop bc
	djnz db_row
	ld a,(BV_TC)
	ld b,a
	ld a,(BV_HI)
	cp b
	ret c
	ret z
	inc b
	ld a,b
	ld (BV_TC),a
	jp db_col
	.section .tD,"ax"
/* PUT_VRAM for the word's patterns. The hand-off keeps its cycle and its R: the 256 bytes cost 10013 T-states more than the 16
 * once sent, and with the code here 10080, exactly 336 turns of wait_vblank's 30-state poll, so the first wait absorbs them.
 * Those turns were 1008 opcode fetches, the upload and this code are 1036 and R: the 28 over comes off. A jump, not a call:
 * the stack stays as before. */
boot_word:
	ld a,r
	sub 28
	ld r,a
	ld a,3			/* the table code again */
	jr bw_pad		/* 13 and 5 T-states */
bw_pad:
	nop
	jp PUT_VRAM

	.section .tK,"ax"
mask_tab:			/* the pixels from column n to the right, n = 0 to 8 */
	.byte 0xFF, 0x7F, 0x3F, 0x1F, 0x0F, 0x07, 0x03, 0x01, 0x00
