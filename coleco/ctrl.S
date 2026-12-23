/* SPDX-License-Identifier: MPL-2.0
 * Controllers and the random number. */
	.text

	.section .gap4,"ax"
/* CONTROLLER_SCAN: segment 0 then segment 1 of both ports into S0_C0, S0_C1, S1_C0, S1_C1, stored complemented; leaves the strobe on segment 0. */
	.global CONTROLLER_SCAN
CONTROLLER_SCAN:
	in a,(CTRL1_PORT)
	cpl
	ld (S0_C0),a
	in a,(CTRL2_PORT)
	cpl
	ld (S0_C1),a
	out (STROBE_SEG1),a
	nop
	nop
	in a,(CTRL1_PORT)
	cpl
	ld (S1_C0),a
	in a,(CTRL2_PORT)
	cpl
	ld (S1_C1),a
	out (STROBE_SEG0),a
	.rept 4			/* 20 T-states of 219 required */
	nop
	.endr
	ret

	.section .tD,"ax"
/* UPDATE_SPINNER: bit 4 low is a pulse, bit 5 its direction. Destroys A and HL. */
	.global UPDATE_SPINNER
UPDATE_SPINNER:
	in a,(CTRL1_PORT)
	ld hl,SPIN_SW0_CT
	call us_one
	in a,(CTRL2_PORT)
	ld hl,SPIN_SW1_CT
us_one:
	bit 4,a
	ret nz
	bit 5,a
	jr z,us_down
	inc (hl)
	ret
us_down:
	dec (hl)
	ret

/* DECODER: H = controller (0 or other), L = segment (1 arm and keypad, else fire and joystick). Segment 0 returns E = spinner counter (cleared), L = joystick, H = fire. */
	.global DECODER
DECODER:
	ld a,l
	cp 1
	jr z,dec_seg1
	ld a,h
	or a
	jr nz,dec_c2
	ld hl,SPIN_SW0_CT
	ld e,(hl)
	ld (hl),0
	in a,(CTRL1_PORT)
	jr dec_s0
dec_c2:
	ld hl,SPIN_SW1_CT
	ld e,(hl)
	ld (hl),0
	in a,(CTRL2_PORT)
dec_s0:
	cpl
	ld c,a
	and 0x40
	ld h,a
	ld a,c
	and 0x0F
	ld l,a
	ld b,5			/* 73 T-states: 250 required */
dec_pad:
	djnz dec_pad
	ret
dec_seg1:
	ld a,h
	out (STROBE_SEG1),a
	or a
	jr nz,dec_c2b
	in a,(CTRL1_PORT)
	jr dec_s1
dec_c2b:
	in a,(CTRL2_PORT)
dec_s1:
	cpl
	ld c,a
	out (STROBE_SEG0),a
	and 0x40
	ld h,a
	ld a,c
	and 0x0F
	ld e,a
	ld d,0
	ld hl,key_codes
	add hl,de
	ld l,(hl)
	ld h,0
	ld a,c
	and 0x40
	ld h,a
	ret
key_codes:			/* key code for the low nibble of the complemented read */
	.byte 0x0F, 0x06, 0x01, 0x03, 0x09, 0x00, 0x0A, 0x0F, 0x02, 0x0B, 0x07, 0x0F, 0x05, 0x04, 0x08, 0x0F

/* The debounce rule for one field. In: A = new raw value, HL = (last value, stable flag) pair. Out: carry set = publish A; A kept; HL kept. */
deb:
	push hl
	ld d,a
	ld a,(hl)
	cp d
	jr z,deb_eq
	ld (hl),d
	inc hl
	ld (hl),0
	jr deb_no
deb_eq:
	inc hl
	ld a,(hl)
	or a
	jr nz,deb_no
	ld (hl),1
	ld a,d
	pop hl
	scf
	ret
deb_no:
	ld a,d
	pop hl
	or a
	ret

/* One player of POLLER. IX = the cartridge's map. en = enable byte offset, f = first field offset (fire, joystick, spinner, arm, keypad). */
	.macro player en, f, deb, s0, s1, spin
	ld a,(ix+\en)
	bit 7,a
	jr z,9f
	ld b,a
	bit 0,b
	jr z,1f
	ld a,(\s0)
	and 0x40
	ld hl,\deb+0
	call deb
	jr nc,1f
	ld (ix+\f+0),a
1:	bit 1,b
	jr z,2f
	ld a,(\s0)
	and 0x0F
	ld hl,\deb+2
	call deb
	jr nc,2f
	ld (ix+\f+1),a
2:	bit 2,b
	jr z,3f
	ld a,(ix+\f+2)
	ld hl,\spin
	add a,(hl)
	ld (ix+\f+2),a
	ld (hl),0
3:	bit 3,b
	jr z,4f
	ld a,(\s1)
	and 0x40
	ld hl,\deb+6
	call deb
	jr nc,4f
	ld (ix+\f+3),a
4:	bit 4,b
	jr z,9f
	ld a,(\s1)
	and 0x0F
	ld hl,\deb+8
	call deb
	jr nc,9f
	ld l,a
	ld h,0
	ld de,key_codes
	add hl,de
	ld a,(hl)
	ld (ix+\f+4),a
9:
	.endm

	.section .tI,"ax"
/* POLLER: scans, then fills the cartridge's 12-byte map. Destroys all. */
	.global POLLER
POLLER:
	call CONTROLLER_SCAN
	ld ix,(CONTROLLER_MAP)
	player 0, 2, DBNCE_BUFF, S0_C0, S1_C0, SPIN_SW0_CT
	player 1, 7, DBNCE_BUFF+10, S0_C1, S1_C1, SPIN_SW1_CT
	ld b,3			/* 50 T-states: 407 required with both players disabled */
pol_pad:
	djnz pol_pad
	nop
	ret

	.section .rand,"ax"
/* RAND_GEN: RAND_NUM = RAND_NUM << 1 with the new bit 0 = bit 15 xor bit 8; returns HL = the value, A = L. Flags are the last rotate's. */
	.global RAND_GEN
RAND_GEN:
	ld hl,(RAND_NUM)
	ld a,h
	rlca
	xor h
	and 1
	ld e,a
	ld a,l
	add a,a
	or e
	ld c,a			/* the new low byte */
	ld a,l
	add a,a			/* carry = old bit 7 of L */
	rl h
	ld l,c
	ld a,c
	ld (RAND_NUM),hl
	ret
