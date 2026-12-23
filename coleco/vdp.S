/* SPDX-License-Identifier: MPL-2.0
 * VDP drivers and the table manager. Written from the TMS9918A documentation. */
	.text

	.section .tN,"ax"
	.global WRITE_REGISTER
WRITE_REGISTER:			/* B = register, C = value; keeps the copies of registers 0 and 1. Out: A = B (C for register 1), flags of CP 1 on B */
	ld a,c
	out (VDP_CTRL),a
	ld a,b
	add a,0x80
	out (VDP_CTRL),a
	ld a,b
	or a
	jr z,wr_r0
	cp 1
	jr z,wr_r1
	nop			/* 131 T-states for the other registers: the required cost */
	nop
	nop
	ret
wr_r1:
	ld a,c
	ld (VDP_MODE_WORD+1),a
	ret
wr_r0:
	xor a
	cp 1
	ld a,c
	ld (VDP_MODE_WORD),a
	ret

	.section .tB,"ax"
	.global READ_REGISTER
READ_REGISTER:			/* A = the status; clears the frame flag */
	in a,(VDP_CTRL)
	ret

	.section .gap8,"ax"
/* WRITE_VRAM: HL = source, DE = VRAM address, BC = count. The count rule: C (0 means 256) bytes, then 256 for each B above 1 up to $80; B of $81 or more moves
 * the first pass only. Out: HL = source + count, B = 0, C = $BE, A = the address's high byte as written. No stack use beyond the return address (a game's source range may cover the
 * stack's contents); E is the pass counter. The bytes go out 39 T-states apart (the required rate): the VDP cannot take them faster. */
	.global WRITE_VRAM
WRITE_VRAM:
	ld a,4			/* 75 T-states: the call must take 192 T-states before the first byte */
wv_pad:
	dec a
	jr nz,wv_pad
	ld a,e
	out (VDP_CTRL),a
	ld a,d
	add a,0x40
	out (VDP_CTRL),a
	ld e,b
	ld b,c
	ld c,VDP_DATA
wv_first:
	outi
	ld d,0
	jr nz,wv_first
	dec e
	ret z			/* B was 1 */
	bit 7,e
	ret nz			/* B was 0 or $81 and above: the first pass only */
wv_more:
	outi
	ld d,0
	jr nz,wv_more
	dec e
	jr nz,wv_more
	ret

	.section .tA,"ax"
/* READ_VRAM: HL = destination, DE = VRAM address, BC = count (the same rule). A = the address's high byte as written. */
	.global READ_VRAM
READ_VRAM:
	nop			/* 14 T-states of 162 required */
	nop
	nop
	ld a,e
	out (VDP_CTRL),a
	ld a,d
	out (VDP_CTRL),a
	ld e,b
	ld b,c
	ld c,VDP_DATA
rv_first:
	ini
	ld d,0
	jr nz,rv_first
	dec e
	ret z
	bit 7,e
	ret nz
rv_more:
	ini
	ld d,0
	jr nz,rv_more
	dec e
	jr nz,rv_more
	ret

	.section .gap2,"ax"
/* FILL_VRAM: A = value, HL = VRAM address, DE = count (0 means 65,536). Ends by reading the status. */
	.global FILL_VRAM
FILL_VRAM:
	push bc
	ld b,a
	ld a,l
	out (VDP_CTRL),a
	ld a,h
	or 0x40
	out (VDP_CTRL),a
	ld c,VDP_DATA
fv_loop:
	out (c),b
	dec de
	ld a,d
	or e
	nop			/* 47 T-states a byte: the required rate */
	jp nz,fv_loop
	pop bc
	in a,(VDP_CTRL)
	ret

	.section .tI,"ax"
/* INIT_TABLE: A = table code (0 sprite names, 1 sprite generators, 2 pattern names, 3 pattern generators, 4 colours), HL = VRAM offset. */
	.global INIT_TABLE
INIT_TABLE:
	push de
	push hl
	ld c,a
	ld b,0
	ld hl,VRAM_ADDR_TABLE
	add hl,bc
	add hl,bc
	pop de			/* DE = the offset */
	ld (hl),e
	inc hl
	ld (hl),d
	push de
	ld hl,it_params
	add hl,bc
	add hl,bc
	ld b,(hl)		/* the VDP register */
	inc hl
	ld c,(hl)		/* how far the offset shifts right */
it_shift:
	srl d
	rr e
	dec c
	jr nz,it_shift
	ld c,e
	ld a,(VDP_MODE_WORD)
	and 2
	jr z,it_write		/* graphics mode 1 */
	ld a,b			/* bitmap mode: the generators and colours are one table of three */
	cp 4
	jr nz,it_bm_col
	pop hl
	push hl
	ld a,h
	or l
	ld c,3
	jr z,it_write
	ld c,7
	jr it_write
it_bm_col:
	cp 3
	jr nz,it_write
	pop hl
	push hl
	ld a,h
	or l
	ld c,0x7F
	jr z,it_write
	ld c,0xFF
it_write:
	call WRITE_REGISTER
	pop hl
	pop de
	ret
	.section .tD,"ax"
it_params:			/* register, shift: sprite names, sprite generators, pattern names, pattern generators, colours */
	.byte 5, 7
	.byte 6, 11
	.byte 2, 10
	.byte 4, 11
	.byte 3, 6

/* The address and byte count of a table access; the byte count is saved at SAVED_COUNT. In: A = table code, DE = first element, IY = count. Out: DE = VRAM address, BC = byte count. HL kept. */
vram_calc:
	push hl
	push iy
	pop bc
	push de
	ld e,a
	ld d,0
	ld hl,vc_shift
	add hl,de
	ld a,e
	cp 4
	jr nz,vc_look
	ld a,(VDP_MODE_WORD)
	and 2
	ld a,(hl)
	jr z,vc_have
	ld a,3			/* bitmap mode: colours are one byte per pattern row */
	jr vc_have
vc_look:
	ld a,(hl)
vc_have:
	ld hl,VRAM_ADDR_TABLE
	add hl,de
	add hl,de
	ld e,(hl)
	inc hl
	ld d,(hl)		/* DE = the table's offset */
	pop hl			/* HL = first element */
vc_sh:
	or a
	jr z,vc_done
	add hl,hl
	sla c
	rl b
	dec a
	ex (sp),hl		/* two exchanges with the stack's top: 40 T-states a shift per place, the required cost */
	ex (sp),hl
	jr vc_sh
vc_done:
	ld (SAVED_COUNT),bc	/* the byte count: the element count shifted by the table's shift */
	add hl,de
	ex de,hl
	pop hl
	ld a,3			/* 67 T-states more, whatever the table (Open 12) */
vc_pad:
	dec a
	jr nz,vc_pad
	nop
	nop
	ret
vc_shift:
	.byte 2, 3, 0, 3, 0

/* PUT_VRAM: A = table code, DE = first element, HL = source in RAM, IY = element count. */
	.global PUT_VRAM
PUT_VRAM:
	or a
	jr nz,pv_normal
	push af
	ld a,(MUX_SPRITES)
	cp 1
	jr z,pv_mux
	pop af
pv_normal:
	call vram_calc
	jp WRITE_VRAM
pv_mux:				/* multiplexed sprites: the RAM copy of the sprite table; eight-bit arithmetic */
	pop af
	ld (SAVED_COUNT),iy
	ld a,e
	add a,a
	add a,a
	ld e,a
	push iy
	pop bc
	ld a,c
	add a,a
	add a,a
	ld c,a
	push hl
	ld hl,(LOCAL_SPR_TABLE)
	add hl,de
	ex de,hl
	pop hl
	ldir
	ret

	.section .gap7,"ax"
/* GET_VRAM: the same arguments, HL = destination. */
	.global GET_VRAM
GET_VRAM:
	call vram_calc
	jp READ_VRAM

	.section .rand2,"ax"
/* INIT_SPR_ORDER: A = n (0 means 256): the order table at the header's SPRITE_ORDER pointer becomes 0, 1, ..., n-1. */
	.global INIT_SPR_ORDER
INIT_SPR_ORDER:
	ld hl,(SPRITE_ORDER)
	ld b,a
	xor a
iso_loop:
	ld (hl),a
	inc hl
	inc a
	djnz iso_loop
	ld b,2			/* 36 T-states of 371 required */
iso_pad:
	djnz iso_pad
	nop
	ret

	.section .tD,"ax"
/* WR_SPR_NM_TBL: A = n (0 means 256): writes the RAM sprite table's entries, in the order of the order table, to the VDP's sprite name table. */
	.global WR_SPR_NM_TBL
WR_SPR_NM_TBL:
	ld b,a
	ld hl,(VRAM_ADDR_TABLE)
	ld a,l
	out (VDP_CTRL),a
	ld a,h
	or 0x40
	out (VDP_CTRL),a
	ld iy,(SPRITE_ORDER)	/* IY walks the order table and DE holds the sprite table: both are free, so the loop needs no stack */
	ld de,(LOCAL_SPR_TABLE)
wsn_loop:
	ld l,(iy+0)
	inc iy
	ld h,0			/* a 16-bit sum: the source is the table + 4 x order for every order 0-255 */
	add hl,hl
	add hl,hl
	add hl,de
	.rept 3
	ld a,(hl)
	out (VDP_DATA),a
	inc hl
	nop			/* the VDP needs the bytes about 39 T-states apart */
	nop
	nop
	.endr
	ld a,(hl)
	out (VDP_DATA),a
	nop
	nop
	nop
	ld c,2			/* 49 T-states a sprite more: the required cost */
wsn_pad:
	dec c
	jr nz,wsn_pad
	nop
	nop
	djnz wsn_loop
	ret

	.section .tB,"ax"
/* MODE_1: graphics mode 1, display off, 16 KiB, with the standard tables. */
	.global MODE_1
MODE_1:
	ld bc,0x0000
	call WRITE_REGISTER
	ld bc,0x0180
	call WRITE_REGISTER
mode1_tail:			/* $18F7 enters here: the five table bases, then register 7 */
	ld a,2
	ld hl,0x1800
	call INIT_TABLE
	ld a,4
	ld hl,0x2000
	call INIT_TABLE
	ld a,3
	ld hl,0x0000
	call INIT_TABLE
	ld a,0
	ld hl,0x1B00
	call INIT_TABLE
	ld a,1
	ld hl,0x3800
	call INIT_TABLE
	ld a,9			/* 165 T-states: 4 required,305 */
m1_pad:
	dec a
	jr nz,m1_pad
	ld bc,0x0700
	jp WRITE_REGISTER

	.section .tD,"ax"
/* LOAD_ASCII: the character block (codes 29 to 124) and one blank pattern at code 0, into the pattern generator table. */
	.global LOAD_ASCII
LOAD_ASCII:
	ld a,3
	ld de,BR_FIRST_CODE
	ld hl,br_chars
	ld iy,BR_GLYPHS
	call PUT_VRAM
	ld b,7			/* 32 required,257 T-states */
la_pad:
	djnz la_pad
	nop
	ld a,3
	ld de,0
	ld hl,blank_pattern
	ld iy,1
	jp PUT_VRAM
blank_pattern:
	.byte 0, 0, 0, 0, 0, 0, 0, 0

/* GAME_OPT: clears VRAM, graphics mode 1, loads the characters, draws a numbered list, colours it and turns the display on (NMI off). */
	.global GAME_OPT
GAME_OPT:
	xor a
	ld hl,0
	ld de,0x4000
	call FILL_VRAM
	call MODE_1
	ld bc,0x0704
	call WRITE_REGISTER
	call LOAD_ASCII
	ld hl,go_digits		/* the numbers go through PUT_VRAM, one name at a time, as the saved count at $73FE then shows */
	ld de,8*32+8
	ld b,4
go_rows:
	push bc
	push de
	push hl
	ld a,2
	ld iy,1
	call PUT_VRAM
	pop hl
	pop de
	pop bc
	inc hl
	ld a,e
	add a,64
	ld e,a
	jr nc,go_next
	inc d
go_next:
	djnz go_rows
	ld a,0xF4
	ld hl,0x2000
	ld de,32
	call FILL_VRAM
	ld bc,0x01C0
	jp WRITE_REGISTER
	.section .rand2,"ax"
go_digits:
	.ascii "1234"
