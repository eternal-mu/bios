/* SPDX-License-Identifier: MPL-2.0
 * The mobile object, type 1: a 16-row, two-column picture at any pixel position, merged into the background through a 3 x 3 block of name cells.
 * Two entries share one drawing routine: PUTOBJ (mob_putobj: the front half, steps 1 and 2, then W and the first name read from the RAM table entries)
 * and PM2 (IX = the record, the header pointer on the stack: W and the first name come from the record). mob_draw does steps 3 to 14, each marked below.
 * Work buffer: +0 Y and 7, +1 shift count, +2 colour byte, +3 flags (bit 7 bitmap mode, bit 1 colour replace, bit 0 pattern replace), +4 old status byte,
 * +5 first name, +6 the old record (column, row, nine names), +17 the new column and row, +19 the nine background names, +28 + 8k the nine cell patterns,
 * +100 the four staged patterns (the frame record is read at +124 first), +132 the colour buffer. */
/* Placement: the image's free space between the pinned entry points (bios.ld .gap3 to .gap9, .gap3 split around the entries at $0213 and $023B) and the sound and Pascal gaps hold the code; each chunk ends with a jump to the next step. */
	.section .tD,"ax"			/* the helpers sit in the text segment: the gap3 pieces hold the entries $0213 and $023B between them */

/* mob_wb: HL = work buffer + A. Keeps DE. */
mob_wb:
	push de
	ld e,a
	ld d,0
	ld hl,(WORK_BUFFER)
	add hl,de
	pop de
	ret

/* mob_k: A = 3 x B + C, the cell index of row B, column C. */
mob_k:
	ld a,b
	add a,a
	add a,b
	add a,c
	ret

/* mob_fetch: HL = destination in RAM, DE = source address, BC = count. A source below $7000 is VRAM, above is CPU memory. */
mob_fetch:
	ld a,d
	cp 0x70
	jp c,READ_VRAM
	ex de,hl
	ldir
	ret

/* mob_store: HL = source in RAM, DE = destination address (below $7000 = VRAM), BC = count. */
mob_store:
	ld a,d
	cp 0x70
	jp c,WRITE_VRAM
	ldir
	ret

	.section .gap3,"ax"
/* PM2 ($0AE0 jumps here): IX = the record, the header pointer on the top of the stack, steps 1 and 2 done by the game's front half. */
	.global PUT_MOBILE_PM2_
PUT_MOBILE_PM2_:
	ld l,(ix+4)
	ld h,(ix+5)		/* W */
	ld a,(ix+6)		/* the first name */
	pop ix			/* the header pointer */

/* Steps 3 to 14. IX = header, HL = W, A = first name. Frame on the stack: (ix+0) the header, (ix+2) W. */
mob_draw:
	push hl
	push ix
	ld ix,0
	add ix,sp
	ld iy,(WORK_BUFFER)
	ld (iy+5),a		/* step 3: the first name */
	ld e,(ix+2)		/* step 4: the old record from W into +6 */
	ld d,(ix+3)
	ld a,6
	call mob_wb
	ld bc,11
	call mob_fetch
	jp mob_step5
	.section .gap3c,"ax"
mob_step5:
	ld iy,(WORK_BUFFER)	/* step 5: the object's own names out of the background */
	ld a,19
	call mob_wb
	ld b,9
	ld c,(iy+5)
m5_loop:
	ld a,(hl)
	sub c
	cp 18
	jr nc,m5_next
	cp 9
	jr c,m5_idx
	sub 9
m5_idx:
	add a,8
	push hl
	ld e,a
	ld d,0
	push iy
	pop hl
	add hl,de
	ld a,(hl)
	pop hl
	ld (hl),a
m5_next:
	inc hl
	djnz m5_loop
	jp mob_step6

/* Front half through PUTOBJ (IX = record, B = parameter): steps 1 and 2, then W and the first name from the pattern-name... colour table entries, as
 * the front half does (the word at VRAM_ADDR_TABLE+8 and the byte at VRAM_ADDR_TABLE+10). */
	.global mob_putobj
mob_putobj:
	ld l,(ix+0)
	ld h,(ix+1)
	push hl			/* the header pointer */
	ld l,(ix+2)
	ld h,(ix+3)
	push hl
	pop iy			/* IY = status */
	ld ix,(WORK_BUFFER)
	ld a,(iy+0)
	ld (ix+4),a		/* the old status byte */
	xor 0x80
	ld (iy+0),a		/* the parity bit toggles before anything else */
	ld a,(VDP_MODE_WORD)
	and 2
	rrca
	rrca			/* bit 1 of the register-0 copy to bit 7 */
	ld c,a
	ld a,b
	and 0x7F
	or c
	ld (ix+3),a
	ld a,(iy+1)
	and 7
	neg
	add a,8
	ld (ix+1),a		/* the shift count, 8 - (X and 7) */
	ld a,(iy+3)
	and 7
	ld (ix+0),a
	ld e,(iy+1)
	ld d,(iy+2)
	call PX_TO_PTRN_POS
	ld (ix+17),e		/* the new column */
	ld e,(iy+3)
	ld d,(iy+4)
	call PX_TO_PTRN_POS
	ld (ix+18),e		/* the new row */
	push ix
	pop hl
	ld bc,19
	add hl,bc
	ld d,(ix+18)
	ld e,(ix+17)
	ld bc,0x0303
	call GET_BKGRND		/* the 3 x 3 background names, unclipped */
	ld hl,(VRAM_ADDR_TABLE+8)	/* W: the colour table offset */
	ld a,(VRAM_ADDR_TABLE+10)	/* the first name: the byte after it */
	pop ix			/* the header pointer */
	jp mob_draw

	.section .gap3b,"ax"
mob_step6:
	ld a,17			/* step 6: the new record to W */
	call mob_wb
	ld e,(ix+2)
	ld d,(ix+3)
	ld bc,11
	call mob_store
	jp m7

	.section .gap1,"ax"
m7:				/* step 7: the background's patterns and colours */
	ld iy,(WORK_BUFFER)
	bit 7,(iy+3)
	jr nz,m7_bitmap
	ld c,0
m7a_loop:
	push bc
	ld a,19
	add a,c
	call mob_wb
	ld e,(hl)
	ld d,0
	push de			/* the name */
	ld a,c
	add a,a
	add a,a
	add a,a
	add a,28
	call mob_wb		/* the cell's pattern buffer */
	ld iy,1
	ld a,3
	call GET_VRAM
	pop de
	pop bc
	push bc
	ld a,e
	rrca
	rrca
	rrca
	and 0x1F
	ld e,a
	ld d,0
	ld a,132
	add a,c
	call mob_wb		/* the cell's colour byte */
	ld iy,1
	ld a,4
	call GET_VRAM
	pop bc
	inc c
	ld a,c
	cp 9
	jr c,m7a_loop
	jr m8
m7_bitmap:
	ld b,0
	ld c,0
m7b_cell:
	push bc
	ld iy,(WORK_BUFFER)
	ld a,(iy+18)
	add a,b
	rrca
	rrca
	rrca
	and 0x1F		/* the cell's third */
	cp 3
	jr nc,m7b_skip
	ld d,a
	call mob_k
	add a,19
	call mob_wb
	ld e,(hl)		/* DE = (third << 8) + the name */
	push de
	call mob_k
	add a,a
	add a,a
	add a,a
	add a,28
	call mob_wb
	ld iy,1
	ld a,3
	call GET_VRAM
	pop de
	pop bc
	push bc
	push de
	call mob_k
	add a,a
	add a,a
	add a,a
	add a,132
	call mob_wb
	pop de
	ld iy,1
	ld a,4
	call GET_VRAM
m7b_skip:
	pop bc
	inc c
	ld a,c
	cp 3
	jr c,m7b_cell
	ld c,0
	inc b
	ld a,b
	cp 3
	jr c,m7b_cell
m8:				/* step 8: the frame record and the four staged patterns */
	ld iy,(WORK_BUFFER)
	ld a,(iy+4)
	add a,a			/* 2 x the old status byte, eight bits */
	ld l,(ix+0)
	ld h,(ix+1)
	ld de,6
	add hl,de
	ld e,a
	ld d,0
	add hl,de
	ld e,(hl)
	inc hl
	ld d,(hl)		/* DE = the frame record */
	ld a,124
	call mob_wb
	ld bc,5
	call mob_fetch
	ld a,128
	call mob_wb
	ld iy,(WORK_BUFFER)
	ld a,(hl)
	ld (iy+2),a		/* the colour byte */
	ld c,0
m8_loop:
	push bc
	ld a,124
	add a,c
	call mob_wb
	ld a,(hl)		/* the selector */
	ld l,(ix+0)
	ld h,(ix+1)
	inc hl
	ld b,(hl)		/* H1 */
	inc hl
	cp b
	jr c,m8_b
	sub b
	ld e,(hl)
	inc hl
	ld d,(hl)		/* table A */
	add a,a
	add a,a
	add a,a
	ld l,a
	ld h,0
	add hl,de
	ex de,hl
	pop bc
	push bc
	ld a,c
	add a,a
	add a,a
	add a,a
	add a,100
	call mob_wb
	ld bc,8
	call mob_fetch
	jr m8_next
m8_b:
	inc hl
	inc hl
	ld e,(hl)
	inc hl
	ld d,(hl)		/* table B */
	add a,a
	add a,a
	add a,a
	ld l,a
	ld h,0
	add hl,de
	ex de,hl
	pop bc
	push bc
	ld a,c
	add a,a
	add a,a
	add a,a
	add a,100
	call mob_wb
	ex de,hl
	ld bc,8
	ldir
m8_next:
	pop bc
	inc c
	ld a,c
	cp 4
	jr c,m8_loop
	jp m9

	.section .gap4,"ax"
m9:				/* steps 9 and 10: shift, combine, colour */
	ld iy,(WORK_BUFFER)
	ld c,0
m9_loop:
	ld a,100
	add a,c
	call mob_wb
	ld d,(hl)		/* left byte */
	ld a,116
	add a,c
	call mob_wb
	ld e,(hl)		/* right byte */
	ld b,(iy+1)
	xor a
m9_sh:
	sla e
	rl d
	rl a
	djnz m9_sh		/* A = P0, D = P1, E = P2 */
	push af
	ld a,(iy+0)
	add a,c
	ld b,a			/* the cell line y */
	and 0xF8
	ld l,a
	add a,a
	add a,l
	ld l,a			/* 24 x the cell row */
	ld a,b
	and 7
	add a,l
	add a,28
	call mob_wb
	pop af
	call m9_piece
	ld a,d
	call m9_piece
	ld a,e
	call m9_piece
	inc c
	ld a,c
	cp 16
	jr c,m9_loop
	bit 7,(iy+3)
	jp nz,m11		/* bitmap mode: the colour lines were combined with the pieces */
	ld a,132
	call mob_wb
	ld b,9
	ld c,0x0F
	bit 1,(iy+3)
	jr z,m10_loop
	ld c,0
m10_loop:
	ld a,(hl)
	and c
	or (iy+2)
	ld (hl),a
	inc hl
	djnz m10_loop
	jp m11

	.section .gap8,"ax"
m11:				/* step 11: the new names */
	ld a,(iy+5)
	bit 7,(iy+4)
	jr z,m11_set
	add a,9
m11_set:
	ld b,a
	ld a,19
	call mob_wb
	ld a,b
	ld b,9
m11_loop:
	ld (hl),a
	inc a
	inc hl
	djnz m11_loop
	bit 7,(iy+3)		/* step 12: to VRAM */
	jp nz,m12_bitmap
	jp m12_mode1

	.section .gap7,"ax"
m12_mode1:
	ld a,28
	call mob_wb
	ld a,(iy+19)
	ld e,a
	ld d,0
	ld iy,9
	ld a,3
	call PUT_VRAM
	ld b,0
	jp m12_row

	.section .gap6,"ax"
m12_row:
	ld c,0
m12_col:
	push bc
	ld iy,(WORK_BUFFER)
	ld a,(iy+17)
	add a,c
	cp 32
	jr nc,m12_next
	ld a,(iy+18)
	add a,b
	cp 24
	jr nc,m12_next
	call mob_k
	ld c,a
	ld a,(iy+19)
	add a,c
	rrca
	rrca
	rrca
	and 0x1F
	ld e,a
	ld d,0
	ld a,132
	add a,c
	call mob_wb
	ld iy,1
	ld a,4
	call PUT_VRAM
	pop bc			/* only the first cell that passes writes a colour byte */
	jp m13
m12_next:
	pop bc
	inc c
	ld a,c
	cp 3
	jr c,m12_col
	inc b
	ld a,b
	cp 3
	jr c,m12_row
	jp m13

	.section .gap2,"ax"
m12_bitmap:
	ld b,0
m12b_row:
	push bc
	ld iy,(WORK_BUFFER)
	ld a,(iy+18)
	add a,b
	rrca
	rrca
	rrca
	and 0x1F
	cp 3
	jr nc,m12b_next
	ld d,a
	ld a,b
	add a,a
	add a,b
	add a,(iy+19)
	ld e,a
	jr nc,m12b_el
	inc d
m12b_el:
	push de
	ld a,b
	add a,a
	add a,b
	add a,a
	add a,a
	add a,a
	add a,28
	call mob_wb
	ld iy,3
	ld a,3
	call PUT_VRAM
	pop de
	pop bc
	push bc
	push de
	ld a,b
	add a,a
	add a,b
	add a,a
	add a,a
	add a,a
	add a,132
	call mob_wb
	pop de
	ld iy,3
	ld a,4
	call PUT_VRAM
m12b_next:
	pop bc
	inc b
	ld a,b
	cp 3
	jr c,m12b_row
	jp m13

	.section .gap8,"ax"
m13:				/* step 13: put the old block back unless there is none or it has not moved */
	ld iy,(WORK_BUFFER)
	ld a,(iy+6)
	cp 0x80
	jr z,m14
	cp (iy+17)
	jr nz,m13_put
	ld a,(iy+7)
	cp (iy+18)
	jr z,m14
m13_put:
	ld a,8
	call mob_wb
	ld e,(iy+6)
	ld d,(iy+7)
	ld bc,0x0303
	call PUT_FRAME
m14:				/* step 14: the new block */
	ld iy,(WORK_BUFFER)
	ld a,19
	call mob_wb
	ld e,(iy+17)
	ld d,(iy+18)
	ld bc,0x0303
	call PUT_FRAME
	pop hl
	pop hl
	ret

	.section .gap5,"ax"
/* m9_piece: A = one shifted piece, HL = its pattern line (cell buffer). A zero piece changes nothing; otherwise the line is stored (pattern replace) or OR-ed in,
 * and in bitmap mode the colour line (HL + 104) gets (old and mask) or colour, the mask 0 with colour replace. HL moves on to the next cell's line. Keeps BC and DE. */
m9_piece:
	push bc
	or a
	jr z,m9p_end
	bit 0,(iy+3)
	jr nz,m9p_set
	or (hl)
m9p_set:
	ld (hl),a
	bit 7,(iy+3)
	jr z,m9p_end
	push hl
	ld bc,104
	add hl,bc
	ld a,0x0F
	bit 1,(iy+3)
	jr z,m9p_m
	xor a
m9p_m:
	and (hl)
	or (iy+2)
	ld (hl),a
	pop hl
m9p_end:
	ld bc,8
	add hl,bc
	pop bc
	ret
