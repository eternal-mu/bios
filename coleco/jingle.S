/* SPDX-License-Identifier: MPL-2.0
 * The boot jingle on the title screen: the two lines and the late A on the SN76489, from the streams exported from branding/jingles/ at build time
 * (jingle.inc; bytes under $40 or from $80 go to the chip, $40+n waits n frames, $40 ends). The title screen's two frame waits call in here, so a
 * cartridge that skips the screen gets no sound. No RAM: a frame's bytes are found by walking the streams again. The frames are vblank-synced, so the
 * cost is absorbed by the waits; the turns of wait_vblank it displaces would still show in R and the hand-off cycle, which jingle_done puts back.
 * The code and data fill gaps between fixed entries. DEFS="--defsym NOJINGLE=1" builds the image without them (test_jingle.py compares the two). */
.ifdef NOJINGLE
	.equ JINGLE_FLAG, 2500
	.equ jingle_anim, wait_vblank
	.equ jingle_hold, wait_vblank
	.equ jingle_done, WRITE_REGISTER
.else
/* The displaced turns: boot.S's last delay runs 2 turns short, jingle_done adds 14 T and takes JINGLE_R fetches off R (test_jingle.py). */
	.equ JINGLE_FLAG, 2498
	.equ JINGLE_R, 155
	.include "jingle.inc"
	.section .tD,"ax"
jingle_lines:
	sn_lines
	.section .fx10,"ax"
jingle_late:
	sn_late

	.section .fx3,"ax"
/* DE = a stream, C = the frame: writes the bytes due on this frame. Clobbers A, B, D, E, H. */
jingle_scan:
	ld b,0			/* the stream's frame */
js_next:
	ld a,(de)
	inc de
	bit 7,a
	jr nz,js_byte
	bit 6,a
	jr z,js_byte
	and 0x3F
	ret z
	add a,b
	ld b,a
	ld a,c
	cp b
	ret c			/* the rest is later */
	jr js_next
js_byte:
	ld h,a
	ld a,b
	cp c
	ld a,h
	jr nz,js_next
	out (SND_PORT),a
	jr js_next

	.section .gap3,"ax"
jingle_play:			/* C = the frame: both streams */
	ld de,jingle_lines
	call jingle_scan
	ld de,jingle_late
	jp jingle_scan

	.section .gap3c,"ax"
jingle_anim:			/* the animation's frame wait: BV_F is the frame about to be drawn */
	ld a,(BV_F)
	ld c,a
	call jingle_play
	jp wait_vblank

	.section .tH,"ax"
jingle_hold:			/* the hold's frame wait: HL = the frames left, kept */
	push hl
	ld a,BOOT_TOTAL & 0xFF
	sub l
	ld c,a
	ld a,BOOT_TOTAL >> 8
	sbc a,h
	call z,jingle_play	/* past frame 255 there is nothing left to play */
	pop hl
	jp wait_vblank

	.section .gap3b,"ax"
jingle_done:			/* the last register write of the screen (BC), with R as the build without the player leaves it */
	ld a,(0)		/* 14 T for nothing: the cycle the cartridge starts on */
	ld a,r
	sub JINGLE_R	/* leaves bit 7 of R clear */
	ld r,a
	jp WRITE_REGISTER
.endif
