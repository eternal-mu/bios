/* SPDX-License-Identifier: MPL-2.0
 * Small public utilities at their fixed addresses and the object helpers that are specified so far. */
	.text

	.section .tD,"ax"
	.global DECLSN_
DECLSN_:			/* HL = pointer to a byte: its low nibble decremented, the high nibble kept. A = the new low nibble; C set if it wrapped to F */
	push bc
	ld a,(hl)
	ld b,a
	dec a
	and 0x0F
	ld c,a
	ld a,b
	and 0xF0
	or c
	ld (hl),a
	ld a,b
	and 0x0F
	sub 1
	res 4,a
	res 5,a
	res 6,a
	res 7,a
	pop bc
	ret

	.global DECMSN_
DECMSN_:			/* the same for the high nibble: A = the new high nibble in its low four bits */
	push bc
	ld a,(hl)
	ld b,a
	sub 0x10
	and 0xF0
	ld c,a
	ld a,b
	and 0x0F
	or c
	ld (hl),a
	ld a,b
	rrca
	rrca
	rrca
	rrca
	and 0x0F
	sub 1
	res 4,a
	res 5,a
	res 6,a
	res 7,a
	pop bc
	ret

	.section .tE,"ax"
	.global MSNTOLSN_
MSNTOLSN_:			/* the high nibble copied to the low nibble */
	push bc
	ld a,(hl)
	ld b,a
	and 0xF0
	ld c,a
	ld a,b
	rrca
	rrca
	rrca
	rrca
	and 0x0F
	or c
	ld (hl),a
	pop bc
	ret

	.section .tD,"ax"
	.global ADD816_
ADD816_:			/* (HL) = (HL) + A (signed byte); HL kept */
	push de
	ld e,a
	add a,a
	sbc a,a
	ld d,a
	ld a,(hl)
	add a,e
	ld (hl),a
	inc hl
	ld a,(hl)
	adc a,d
	ld (hl),a
	dec hl
	pop de
	ret

	.global PX_TO_PTRN_POS_
PX_TO_PTRN_POS_:		/* DE (signed) shifted right three places; E limited to -128..127, D keeps the shifted high byte */
	sra d
	rr e
	sra d
	rr e
	sra d
	rr e
	ld a,d
	or a
	jr z,px_pos
	inc a
	jr z,px_neg
	bit 7,d
	jr nz,px_min
	ld e,0x7F
	ret
px_min:
	ld e,0x80
	ret
px_pos:
	bit 7,e
	ret z
	ld e,0x7F
	ret
px_neg:
	bit 7,e
	ret nz
	ld e,0x80
	ret

	.global CALC_OFFSET_
CALC_OFFSET_:			/* E = X, D = Y (signed): DE = Y x 32 + X */
	push hl
	push bc
	ld l,d
	ld a,d
	add a,a
	sbc a,a
	ld h,a
	add hl,hl
	add hl,hl
	add hl,hl
	add hl,hl
	add hl,hl
	ld c,e
	ld a,e
	add a,a
	sbc a,a
	ld b,a
	add hl,bc
	ex de,hl
	pop bc
	pop hl
	ret

/* clip_cols: E = X, C = columns, both for one row. Out: carry set = nothing visible; else B = columns cut off at the left, C = the visible width, E = X from 0. */
clip_cols:
	ld b,0
	bit 7,e
	jr z,cc_pos
	ld a,e
	neg
	ld b,a
	ld a,c
	sub b
	jr z,cc_none
	jr c,cc_none
	ld c,a
	ld e,0
	jr cc_fit
cc_pos:
	ld a,e
	cp 32
	jr nc,cc_none
cc_fit:
	ld a,e
	add a,c
	cp 33
	jr c,cc_ok
	ld a,32
	sub e
	jr z,cc_none
	jr c,cc_none
	ld c,a
cc_ok:
	or a
	ret
cc_none:
	scf
	ret

	.section .tL,"ax"
	.global GET_BKGRND_
GET_BKGRND_:			/* D = Y, E = X (signed), B = rows, C = columns, HL = destination. Not clipped: columns x rows names from the name table at 32 x Y + X, 32 further each row, in reading order */
	push hl
	ld l,d
	ld a,d
	rla
	sbc a,a
	ld h,a			/* HL = Y as a signed 16-bit value */
	add hl,hl
	add hl,hl
	add hl,hl
	add hl,hl
	add hl,hl
	ld a,e
	rla
	sbc a,a
	ld d,a			/* DE = X as a signed 16-bit value */
	add hl,de
	ex de,hl		/* DE = the offset */
	pop hl
gb_row:
	push bc
	push de
	push hl
	ld b,0
	push bc
	pop iy
	ld a,2
	call GET_VRAM
	pop hl
	pop de
	pop bc
	ld a,c
	add a,l
	ld l,a
	jr nc,gb_d
	inc h
gb_d:
	ld a,e
	add a,32
	ld e,a
	jr nc,gb_next
	inc d
gb_next:
	djnz gb_row
	ret

	.section .tD,"ax"
	.global PUT_FRAME_
PUT_FRAME_:			/* HL = names, E = X, D = Y, C = columns, B = rows: writes the part of the box that is on the 32 x 24 screen */
pf_row:
	push bc
	push de
	push hl
	ld a,d
	cp 24
	jr nc,pf_skip
	call clip_cols
	jr c,pf_skip
	ld a,l			/* the source starts past the columns cut off */
	add a,b
	ld l,a
	jr nc,pf_put
	inc h
pf_put:
	call CALC_OFFSET
	ld b,0
	push bc
	pop iy
	ld a,2
	call PUT_VRAM
pf_skip:
	pop hl
	pop de
	pop bc
	push bc
	ld a,c
	add a,l
	ld l,a
	jr nc,pf_next
	inc h
pf_next:
	pop bc
	inc d
	djnz pf_row
	ret

	.global INIT_WRITER
INIT_WRITER:			/* A = queue size, HL = queue location */
	ld (QUEUE_SIZE),a
	ld a,0
	ld (QUEUE_HEAD),a
	ld (QUEUE_TAIL),a
	ld (HEAD_ADDRESS),hl
	ld (TAIL_ADDRESS),hl
	ld (BUFFER),hl		/* programs expect too: the queue location in BUFFER */
	ret
