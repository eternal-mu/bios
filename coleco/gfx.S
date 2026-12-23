/* SPDX-License-Identifier: MPL-2.0
 * Graphics primitives: A = table code (1 or 3), DE = first source pattern, HL = first destination pattern, BC = pattern count (0 means 65,536).
 * Each pattern is read with GET_VRAM into WORK_BUFFER, transformed into WORK_BUFFER+8 and written with PUT_VRAM. */
	.text
	.macro primitive name, xform, out
	.global \name
\name:
	push ix
	push bc
	push hl
	push de
	push af
	ld hl,\xform
	push hl
	ld hl,\out
	push hl
	ld ix,0
	add ix,sp
	jp gfx_loop
	.endm
	.section .tD,"ax"
	primitive REFLECT_VERTICAL, xf_rv, 1
	primitive REFLECT_HORIZONTAL, xf_rh, 1
	primitive ROTATE_90, xf_r90, 1
	primitive ENLARGE, xf_en, 4

	.section .tK,"ax"
/* The frame IX points at: +0 patterns written per source pattern, +2 transform, +4 AF (A at +5), +6 source, +8 destination, +10 count, +12 caller's IX. */
gfx_loop:
gl_next:
	ld a,(ix+5)
	ld e,(ix+6)
	ld d,(ix+7)
	ld hl,(WORK_BUFFER)
	ld iy,1
	call GET_VRAM
	ld hl,(WORK_BUFFER)
	call gl_xform
	ld a,(ix+5)
	ld e,(ix+8)
	ld d,(ix+9)
	ld hl,(WORK_BUFFER)
	ld bc,8
	add hl,bc
	ld c,(ix+0)
	ld b,0
	push bc
	pop iy
	call PUT_VRAM
	ld l,(ix+6)
	ld h,(ix+7)
	inc hl
	ld (ix+6),l
	ld (ix+7),h
	ld l,(ix+8)
	ld h,(ix+9)
	ld c,(ix+0)
	ld b,0
	add hl,bc
	ld (ix+8),l
	ld (ix+9),h
	ld l,(ix+10)
	ld h,(ix+11)
	dec hl
	ld (ix+10),l
	ld (ix+11),h
	ld a,h
	or l
	jr nz,gl_next
	ld hl,12
	add hl,sp
	ld sp,hl
	pop ix
	ret
	.section .tD,"ax"
gl_xform:			/* HL = the buffer: jumps to the transform in the frame */
	ld e,(ix+2)
	ld d,(ix+3)
	push de
	ret

xf_rv:				/* each byte bit-reversed */
	ld d,h
	ld e,l
	ld bc,8
	add hl,bc
	ex de,hl
	ld a,8
xr_o:
	push af
	ld a,(hl)
	inc hl
	ld c,0
	ld b,8
xr_i:
	rrca
	rl c
	djnz xr_i
	ld a,c
	ld (de),a
	inc de
	pop af
	dec a
	jr nz,xr_o
	ret

	.section .gap1,"ax"
xf_rh:				/* the eight bytes in the opposite order */
	ld d,h
	ld e,l
	ld bc,8
	add hl,bc
	ex de,hl
	ld bc,7
	add hl,bc
	ld b,8
xh_l:
	ld a,(hl)
	ld (de),a
	dec hl
	inc de
	djnz xh_l
	ret

	.section .gap9,"ax"
xf_r90:				/* new byte j, bit k = old byte k, bit 7-j */
	ld d,h
	ld e,l
	ld bc,8
	add hl,bc
	push hl
	xor a
	ld b,8
xc_l:
	ld (hl),a
	inc hl
	djnz xc_l
	pop hl
	push hl
	ld c,8
xk_l:
	ld a,(de)
	inc de
	ld b,8
xj_l:
	rlca
	rr (hl)
	inc hl
	djnz xj_l
	pop hl
	push hl
	dec c
	jr nz,xk_l
	pop hl
	ret

	.section .tM,"ax"
xf_en:				/* every bit becomes a 2 x 2 block: four patterns */
	ld d,h
	ld e,l
	ld bc,8
	add hl,bc
	ld b,8
xe_i:
	ld a,(de)
	inc de
	push de
	push af
	rrca
	rrca
	rrca
	rrca
	and 0x0F
	ld e,a
	ld d,0
	push hl
	ld hl,dbl_tab
	add hl,de
	ld c,(hl)		/* the left half */
	pop hl
	pop af
	and 0x0F
	ld e,a
	ld d,0
	push hl
	ld hl,dbl_tab
	add hl,de
	ld a,(hl)		/* the right half */
	pop hl
	ld (hl),c
	inc hl
	ld (hl),c
	push hl
	ld de,15
	add hl,de
	ld (hl),a
	inc hl
	ld (hl),a
	pop hl
	inc hl
	pop de
	djnz xe_i
	ret
	.section .tD,"ax"
dbl_tab:			/* each bit of a nibble twice */
	.byte 0x00, 0x03, 0x0C, 0x0F, 0x30, 0x33, 0x3C, 0x3F, 0xC0, 0xC3, 0xCC, 0xCF, 0xF0, 0xF3, 0xFC, 0xFF
