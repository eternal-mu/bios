/* SPDX-License-Identifier: MPL-2.0
 * Object routines: ACTIVATE, PUTOBJ with its deferred-write queue, WRITER, and the semi-mobile and complex drawing.
 * Object record: word 0 = generator header, word 1 = RAM status area, word 2 (record+4) = W, the previous-state record (a complex object has its list of
 * sub-record pointers from record+4 instead). Header byte 0: low nibble = type (0 semi-mobile, 1 mobile, 2 and 3 sprite objects, 4+ complex), high nibble =
 * a complex object's sub-object count, bits 7-5 = the bitmap-mode thirds, bit 4 = one colour byte per pattern.
 * The sprite objects (PUT0SPRITE, PUT1SPRITE) follow The mobile object and PM2 are in mobile.S. */
	.text

	.section .tD,"ax"
	.global ACTIVATE
ACTIVATE:			/* HL = object record, carry = also copy the generators to VRAM; IX is kept (the public contract lists AF, HL, DE, BC and IY as changed) */
	push ix
	call act_main
	pop ix
	ret
act_main:
	push af
	ld e,(hl)
	inc hl
	ld d,(hl)
	inc hl
	ld c,(hl)
	inc hl
	ld b,(hl)
	inc hl
	push de
	pop ix			/* IX = header */
	push bc
	pop iy			/* IY = status */
	ld (iy+0),0
	ld a,(ix+0)
	and 0x0F
	cp 2
	jr c,act_marked
	cp 4
	jp z,act_complex
	jp c,act_sprite
act_done:
	pop af
	ret
act_marked:			/* types 0 and 1: the background marker at W, then the status bytes */
	push af
	ld e,(hl)
	inc hl
	ld d,(hl)		/* DE = W */
	ld a,d
	cp 0x80
	jr nc,act_mk_done	/* $8000 and up: nothing is written */
	cp 0x70
	jr c,act_mk_vram
	ld a,0x80		/* $7000-$7FFF: a RAM store */
	ld (de),a
	jr act_mk_done
act_mk_vram:			/* below $7000: through the VDP; for $4000-$6FFF the control pair is a register write and the data goes to the old address */
	ld hl,act_marker
	ld bc,1
	call WRITE_VRAM
act_mk_done:
	pop af			/* the type */
	or a
	jr z,act_semi
	ld a,(ix+2)		/* mobile: no generators are copied */
	ld (iy+5),a
	ld a,(ix+3)
	ld (iy+6),a
	jr act_done
act_marker:
	.byte 0x80
act_semi:
	ld a,(ix+1)
	add a,(ix+2)
	ld (iy+5),a
	pop af
	ret nc
	ld a,(VDP_MODE_WORD)
	and 2
	jr nz,act_bitmap
	ld e,(ix+1)		/* graphics mode 1: the patterns, then the colour groups with the shifted-index bug */
	ld d,0
	ld l,(ix+3)
	ld h,(ix+4)
	ld c,(ix+2)
	ld b,0
	push bc
	pop iy
	ld a,3
	call PUT_VRAM
	ld a,(ix+1)
	sra a
	sra a
	sra a
	ld e,a			/* the colour index: an 8-bit arithmetic shift */
	ld d,0
	ld a,(ix+1)
	ld l,a
	ld h,0
	ld c,(ix+2)
	ld b,0
	add hl,bc
	dec hl
	srl h
	rr l
	srl h
	rr l
	srl h
	rr l
	or a
	sbc hl,de
	inc hl			/* the count as a 16-bit value */
	push hl
	pop iy
	call act_colour_src
	ld a,4
	jp PUT_VRAM
act_colour_src:			/* HL = S + 8 x N */
	ld l,(ix+3)
	ld h,(ix+4)
	ld c,(ix+2)
	ld b,0
	sla c
	rl b
	sla c
	rl b
	sla c
	rl b
	add hl,bc
	ret
act_bitmap:			/* three thirds, selected by header bits 7, 6, 5 */
	ld bc,0x0380		/* B = thirds left, C = the header bit */
act_bm_loop:
	push bc
	ld a,(ix+0)
	and c
	call nz,act_bm_third
	pop bc
	srl c
	djnz act_bm_loop
	ret
act_bm_third:			/* B = 3, 2 or 1 */
	ld a,3
	sub b
	ld d,a
	ld e,(ix+1)		/* first element + $100 per third */
	push de
	ld l,(ix+3)
	ld h,(ix+4)
	ld c,(ix+2)
	ld b,0
	push bc
	pop iy
	ld a,3
	call PUT_VRAM
	pop de
	bit 4,(ix+0)
	jr nz,act_colbyte
	call act_colour_src	/* one colour byte per pattern row: 8 x N bytes */
	ld c,(ix+2)
	ld b,0
	push bc
	pop iy
	ld a,4
	jp PUT_VRAM
act_colbyte:			/* one colour byte per pattern, written eight times */
	call act_colour_src
	ld a,(ix+2)
	or a
	ret z
	ld b,a
act_cb_loop:
	push bc
	push de
	push hl
	ld a,(hl)
	ld h,a
	ld l,a
	push hl
	push hl
	push hl
	push hl
	ld hl,0
	add hl,sp
	ld iy,1
	ld a,4
	call PUT_VRAM
	ld hl,8
	add hl,sp
	ld sp,hl
	pop hl
	pop de
	pop bc
	inc hl
	inc de
	djnz act_cb_loop
	ret
	.section .tJ,"ax"
act_sprite:			/* types 2 and 3: no marker */
	ld a,(ix+1)
	add a,(ix+4)
	ld (iy+5),a
	pop af
	ret nc
	ld e,(ix+1)
	ld d,0
	ld l,(ix+2)
	ld h,(ix+3)
	ld c,(ix+4)
	ld b,0
	push bc
	pop iy
	ld a,1
	jp PUT_VRAM
	.section .tD,"ax"
act_complex:			/* the sub-records, each activated with the same carry */
	ld a,(ix+0)
	rrca
	rrca
	rrca
	rrca
	and 0x0F
	jp z,act_done
	ld b,a
	pop af
act_cx_loop:
	push af
	push bc
	push hl
	ld e,(hl)
	inc hl
	ld d,(hl)
	ex de,hl
	call ACTIVATE
	pop hl
	inc hl
	inc hl
	pop bc
	pop af
	djnz act_cx_loop
	ret

	.global PUTOBJ
PUTOBJ:				/* IX = object record, B = a parameter passed to the drawing routine */
	ld a,(DEFER_WRITES)
	cp 1
	jr z,po_queue
	jp draw_obj
po_queue:			/* append (IX low, IX high, B) at HEAD_ADDRESS; the head index and address wrap at the size */
	ld hl,(HEAD_ADDRESS)
	push ix
	pop de
	ld (hl),e
	inc hl
	ld (hl),d
	inc hl
	ld (hl),b
	inc hl
	ld a,(QUEUE_HEAD)
	inc a
	ld de,QUEUE_SIZE
	ex de,hl
	cp (hl)
	ex de,hl
	jr c,po_nowrap
	xor a
	ld hl,(BUFFER)
po_nowrap:
	ld (QUEUE_HEAD),a
	ld (HEAD_ADDRESS),hl
	ret

	.global WRITER
WRITER:				/* draws (head - tail) mod size queued objects from TAIL_ADDRESS, with writes not deferred meanwhile; the tail ends equal to the head */
	ld a,(DEFER_WRITES)
	push af
	xor a
	ld (DEFER_WRITES),a
	ld a,(QUEUE_HEAD)
	ld hl,QUEUE_TAIL
	sub (hl)
	jr nc,wr_count
	ld hl,QUEUE_SIZE
	add a,(hl)
wr_count:
	ld c,a			/* C = entries to draw */
wr_loop:
	ld a,c
	or a
	jr z,wr_done
	dec c
	ld hl,(TAIL_ADDRESS)
	ld e,(hl)
	inc hl
	ld d,(hl)
	inc hl
	ld b,(hl)
	inc hl
	push de
	pop ix
	ld a,(QUEUE_TAIL)
	inc a
	ld de,QUEUE_SIZE
	ex de,hl
	cp (hl)
	ex de,hl
	jr c,wr_nowrap
	xor a
	ld hl,(BUFFER)
wr_nowrap:
	ld (QUEUE_TAIL),a
	ld (TAIL_ADDRESS),hl
	push bc
	call draw_obj
	pop bc
	jr wr_loop
wr_done:
	ld a,(QUEUE_HEAD)
	ld (QUEUE_TAIL),a
	pop af
	ld (DEFER_WRITES),a
	ret

	.section .tH,"ax"
/* Draws one object now. IX = record, B = the parameter byte. */
draw_obj:
	ld l,(ix+0)
	ld h,(ix+1)
	ld a,(hl)
	and 0x0F
	jr z,put_semi
	cp 2
	jr c,put_mobile
	cp 4
	jr nc,put_complex
	jp put_sprite
put_mobile:			/* the mobile object (mobile.S) */
	jp mob_putobj
put_complex:
	ld a,(hl)
	rrca
	rrca
	rrca
	rrca
	and 0x0F
	ret z
	ld d,a			/* D = sub-objects left, C = the parameter */
	ld c,b
	push ix
	pop hl
	inc hl
	inc hl
	inc hl
	inc hl
pc_loop:
	push de
	push bc
	push hl
	ld e,(hl)
	inc hl
	ld d,(hl)
	push de
	pop ix
	ld b,c
	call draw_obj
	pop hl
	inc hl
	inc hl
	pop bc
	pop de
	dec d
	jr nz,pc_loop
	ret

/* Semi-mobile: the frame (columns, rows, names) from the header's frame table at byte 5; with a saved background at W (RAM, first byte not $80) the old
 * background is put back first, then the new one is saved and the frame is drawn. The saved record is X, Y, then the names. */
put_semi:
	ld l,(ix+2)
	ld h,(ix+3)
	push hl
	pop iy			/* IY = status */
	ld a,(iy+0)
	xor 0x80
	ld (iy+0),a
	and 0x7F
	add a,a
	ld l,a			/* L = 2 x frame */
	ld e,(iy+1)
	ld d,(iy+2)
	call PX_TO_PTRN_POS
	ld h,e			/* H = column */
	push hl
	ld e,(iy+3)
	ld d,(iy+4)
	call PX_TO_PTRN_POS
	pop hl
	ld c,l
	ld b,0
	ld d,e
	ld e,h			/* D = row, E = column */
	push de
	ld l,(ix+0)
	ld h,(ix+1)
	ld de,5
	add hl,de
	add hl,bc
	ld e,(hl)
	inc hl
	ld d,(hl)
	ex de,hl		/* HL = the frame */
	ld c,(hl)
	inc hl
	ld b,(hl)
	inc hl			/* C = columns, B = rows, HL = names */
	ld e,(ix+4)
	ld d,(ix+5)		/* DE = W */
	push hl
	push bc
	push de			/* frame: +0 W, +2 dimensions, +4 names, +6 position */
	ld a,d
	cp 0x80
	jp nc,ps_draw		/* W at $8000 and up: the frame is only drawn */
	cp 0x70
	jr c,ps_vram
	ld a,(de)		/* W in RAM: the record is [column][row][columns][rows] then the names */
	cp 0x80
	jr z,ps_rsave
	ld h,d
	ld l,e
	ld e,(hl)
	inc hl
	ld d,(hl)
	inc hl
	ld c,(hl)
	inc hl
	ld b,(hl)
	inc hl
	call PUT_FRAME		/* the old background goes back, clipped */
ps_rsave:
	ld iy,0
	add iy,sp
	ld l,(iy+0)
	ld h,(iy+1)
	call ps_header
	call GET_BKGRND		/* the new background, saved before the frame is drawn */
	jr ps_draw
ps_vram:			/* W in VRAM space: the same through the work buffer, with the byte counts programs see */
	ld hl,(WORK_BUFFER)
	ld bc,4
	ld iy,0
	add iy,sp
	ld e,(iy+0)
	ld d,(iy+1)
	call READ_VRAM
	ld hl,(WORK_BUFFER)
	ld a,(hl)
	cp 0x80
	jr z,ps_vsave
	inc hl
	inc hl
	ld a,(hl)		/* columns */
	inc hl
	ld l,(hl)		/* rows */
	ld h,0
	dec a
	call ps_shl		/* HL = rows << (columns - 1) bytes after the header */
	ld b,h
	ld c,l
	ld iy,0
	add iy,sp
	ld e,(iy+0)
	ld d,(iy+1)
	inc de
	inc de
	inc de
	inc de
	ld hl,(WORK_BUFFER)
	inc hl
	inc hl
	inc hl
	inc hl
	call READ_VRAM
	ld hl,(WORK_BUFFER)
	ld e,(hl)
	inc hl
	ld d,(hl)
	inc hl
	ld c,(hl)
	inc hl
	ld b,(hl)
	inc hl
	call PUT_FRAME
ps_vsave:
	ld hl,(WORK_BUFFER)
	call ps_header
	call GET_BKGRND
	ld iy,0
	add iy,sp
	ld l,(iy+2)		/* columns << (rows - 1) bytes written back */
	ld h,0
	ld a,(iy+3)
	dec a
	call ps_shl
	ld b,h
	ld c,l
	ld e,(iy+0)
	ld d,(iy+1)
	ld hl,(WORK_BUFFER)
	call WRITE_VRAM
ps_draw:
	ld iy,0
	add iy,sp
	ld l,(iy+4)
	ld h,(iy+5)
	ld e,(iy+6)
	ld d,(iy+7)
	call ps_dims
	call PUT_FRAME
	ld hl,8
	add hl,sp
	ld sp,hl
	ret
	.section .tD,"ax"
ps_dims:			/* C = columns, B = rows from the frame on the stack (past this call's return address) */
	ld iy,2
	add iy,sp
	ld c,(iy+2)
	ld b,(iy+3)
	ret
ps_header:			/* HL = the record: writes column, row, columns, rows from the frame on the stack (call from the frame's level, IY = SP) and leaves HL = the names, D = row, E = column, C = columns, B = rows */
	ld e,(iy+6)
	ld d,(iy+7)
	ld c,(iy+2)
	ld b,(iy+3)
	ld (hl),e
	inc hl
	ld (hl),d
	inc hl
	ld (hl),c
	inc hl
	ld (hl),b
	inc hl
	ret
ps_shl:				/* HL = HL << A (A = 0 shifts nothing) */
	or a
	ret z
	add hl,hl
	dec a
	jr ps_shl

	.section .gap1,"ax"
/* Sprite objects: A = the type, 2 = PUT0SPRITE, 3 = PUT1SPRITE; IX = the record (byte 4 = the sprite number), HL = the header (byte 1 = name base,
 * bytes 5-6 = the table of colour and name offset per frame). The status is the frame, X and Y (16 bits each). B is not used. */
put_sprite:
	ld c,0xF9		/* C = the range limit, D = the X adjustment of a partly off-screen sprite */
	ld d,8
	cp 2
	jr z,sp_limits
	ld c,0xE1
	ld d,32
sp_limits:
	ld l,(ix+2)
	ld h,(ix+3)
	push hl
	pop iy			/* IY = status */
	ld a,(iy+2)
	ld e,(iy+1)
	call sp_range
	jr c,sp_hide
	ld a,(iy+4)
	ld e,(iy+3)
	call sp_range
	jr c,sp_hide
	ld a,(iy+2)		/* in range: X, and the early clock for a high byte of $FF */
	or a
	ld a,(iy+1)
	jr z,sp_x0
	add a,d
	ld d,0x80
	jr sp_x1
sp_x0:
	ld d,0
sp_x1:
	ld b,a			/* B = X, D = the early-clock bit, C = Y */
	ld c,(iy+3)
	ld l,(ix+0)
	ld h,(ix+1)
	inc hl
	ld e,(hl)		/* E = the name base */
	inc hl
	inc hl
	inc hl
	inc hl
	ld a,(hl)
	inc hl
	ld h,(hl)
	ld l,a			/* HL = the table */
	ld a,(iy+0)
	add a,a			/* 2 x frame in 8 bits */
	add a,l
	ld l,a
	jr nc,sp_t
	inc h
sp_t:
	ld a,(hl)
	or d
	ld d,a			/* D = the colour */
	inc hl
	ld a,(hl)
	add a,e
	ld e,a			/* E = the name */
	push de
	push bc			/* the four bytes: Y, X, name, colour */
	ld hl,0
	add hl,sp
	jr sp_put
sp_hide:			/* out of range: the sprite's attributes come back, X = 0 and the colour byte = $80 go in */
	push hl
	push hl
	ld hl,0
	add hl,sp
	ld e,(ix+4)
	ld d,0
	ld iy,1
	xor a
	call GET_VRAM
	ld hl,0
	add hl,sp
	inc hl
	ld (hl),0
	inc hl
	inc hl
	ld (hl),0x80
	ld hl,0
	add hl,sp
sp_put:
	ld e,(ix+4)
	ld d,0
	ld iy,1
	xor a
	call PUT_VRAM
	pop hl
	pop hl
	ret
sp_range:			/* A = the high byte, E = the low byte, C = the limit: carry set when out of range (the sign of low - limit decides for a high byte of $FF) */
	or a
	ret z
	inc a
	jr nz,sp_out
	ld a,e
	sub c
	rla
	ret
sp_out:
	scf
	ret
