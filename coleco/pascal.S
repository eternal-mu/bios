/* SPDX-License-Identifier: MPL-2.0
 * The 14 Pascal entry slots. The CALL to a slot is followed in the cartridge by one 16-bit argument word per parameter.
 * A non-zero word w names the data (block: bytes at w; value: w itself); a zero word is followed by a word p, and the data is the word stored at p.
 * The marshalling copies the parameters in order into the parameter area, moves the return address past the argument words, loads the base routine's
 * registers from the area and enters the base routine, which returns to the cartridge. */
	.section .gap2,"ax"

/* pascal_args: HL = descriptor (bytes 1 = one-byte block, 2 = two-byte block, 3 = value, 0 = end), DE = the area to fill.
 * The slot was CALLed from the cartridge, so the stack holds (this routine's return, the cartridge's return = the argument pointer).
 * The argument pointer is advanced past the words consumed. IX is kept. */
pascal_args:
	push ix
	ld ix,0
	add ix,sp		/* (ix+4,5) = the argument pointer */
pa_next:
	ld a,(hl)
	inc hl
	or a
	jr z,pa_end
	push hl
	ld c,(ix+4)
	ld b,(ix+5)
	push af
	ld a,(bc)
	inc bc
	ld l,a
	ld a,(bc)
	inc bc
	ld h,a
	or l
	jr nz,pa_got
	ld a,(bc)		/* a zero word: the next word is the address of a pointer variable */
	inc bc
	ld l,a
	ld a,(bc)
	inc bc
	ld h,a
	ld a,(hl)
	inc hl
	ld h,(hl)
	ld l,a
pa_got:
	ld (ix+4),c
	ld (ix+5),b
	pop af
	cp 3
	jr z,pa_value
	ld c,a			/* block: one or two bytes from the data address */
	ld a,(hl)
	ld (de),a
	inc de
	ld a,c
	cp 2
	jr nz,pa_done
	inc hl
	ld a,(hl)
	ld (de),a
	inc de
	jr pa_done
pa_value:
	ld a,l
	ld (de),a
	inc de
	ld a,h
	ld (de),a
	inc de
pa_done:
	pop hl
	jr pa_next
pa_end:
	pop ix
	ret

	.macro pascal name, area, desc
	.global \name
\name:	ld de,\area
	ld hl,\desc
	call pascal_args
	.endm

	pascal ACTIVATEP, PARAM_AREA, pd_value_b1
	ld hl,(PARAM_AREA)		/* the argument is a variable holding the object pointer */
	ld a,(hl)
	inc hl
	ld h,(hl)
	ld l,a
	ld a,(PARAM_AREA+2)
	add a,0xFF			/* carry = the flag byte is not 0 */
	jp ACTIVATE

	pascal PUTOBJP, PARAM_AREA, pd_b2_b1
	ld ix,(PARAM_AREA)
	ld a,(PARAM_AREA+2)
	ld b,a
	jp PUTOBJ

	pascal INIT_TABLEP, PARAM_AREA, pd_b1_b2
	ld a,(PARAM_AREA)
	ld hl,(PARAM_AREA+1)
	jp INIT_TABLE

	pascal GET_VRAMP, PARAM_AREA, pd_vram
	call pascal_vram_regs
	jp GET_VRAM

	pascal PUT_VRAMP, PARAM_AREA, pd_vram
	call pascal_vram_regs
	jp PUT_VRAM

pascal_vram_regs:
	ld a,(PARAM_AREA)
	ld de,(PARAM_AREA+1)
	ld hl,(PARAM_AREA+3)
	ld iy,(PARAM_AREA+5)
	ret

	pascal INIT_SPR_ORDERP, PARAM_AREA, pd_b1
	ld a,(PARAM_AREA)
	jp INIT_SPR_ORDER

	pascal WR_SPR_NM_TBLP, PARAM_AREA, pd_b1
	ld a,(PARAM_AREA)
	jp WR_SPR_NM_TBL

	pascal INIT_TIMERP, PARAM_AREA, pd_b2_b2
	ld hl,(PARAM_AREA)
	ld de,(PARAM_AREA+2)
	jp INIT_TIMER

	pascal FREE_SIGNALP, PARAM_AREA+4, pd_b1
	ld a,(PARAM_AREA+4)
	jp FREE_SIGNAL

	pascal REQUEST_SIGNALP, PARAM_AREA+5, pd_b1_b2
	ld a,(PARAM_AREA+5)
	ld hl,(PARAM_AREA+6)		/* the length is in HL */
	jp REQUEST_SIGNAL

	pascal TEST_SIGNALP, PARAM_AREA+8, pd_b1
	ld a,(PARAM_AREA+8)
	jp TEST_SIGNAL

	pascal WRITE_REGISTERP, PARAM_AREA, pd_b1_b1
	ld a,(PARAM_AREA)
	ld b,a
	ld a,(PARAM_AREA+1)
	ld c,a
	jp WRITE_REGISTER

	pascal WRITE_VRAMP, PARAM_AREA, pd_value_b2_b2
	call pascal_block_regs
	jp WRITE_VRAM

	pascal READ_VRAMP, PARAM_AREA, pd_value_b2_b2
	call pascal_block_regs
	jp READ_VRAM

pascal_block_regs:
	ld hl,(PARAM_AREA)
	ld de,(PARAM_AREA+2)
	ld bc,(PARAM_AREA+4)
	ret

	pascal INIT_WRITERP, PARAM_AREA, pd_b1_value
	ld a,(PARAM_AREA)
	ld hl,(PARAM_AREA+1)
	jp INIT_WRITER

	pascal SOUND_INITP, PARAM_AREA, pd_b1_b2
	ld a,(PARAM_AREA)
	ld b,a
	ld hl,(PARAM_AREA+1)
	jp SOUND_INIT

	pascal PLAY_ITP, PARAM_AREA, pd_b1
	ld a,(PARAM_AREA)
	ld b,a
	jp PLAY_IT

pd_b1:	.byte 1, 0
pd_b1_b1:	.byte 1, 1, 0
pd_b1_b2:	.byte 1, 2, 0
pd_b2_b1:	.byte 2, 1, 0
pd_b2_b2:	.byte 2, 2, 0
pd_b1_value:	.byte 1, 3, 0
pd_value_b1:	.byte 3, 1, 0
pd_value_b2_b2:	.byte 3, 2, 2, 0
pd_vram:	.byte 1, 1, 1, 3, 2, 0
