/* SPDX-License-Identifier: MPL-2.0
 * Sound: the SN76489A on port $FF and the song engine.
 * A song data area is ten bytes in RAM (public: the coding guide's "Sound tables"): 0 channel (bits 7-6) and song number (bits 5-0), $FF inactive;
 * 1-2 address of the next note; 3 frequency low byte; 4 volume (bits 7-4) and frequency bits 9-8 (the noise control in the low nibble for the noise channel);
 * 5 length left; 6-9 the sweep state (timers, steps and counters). The engine keeps the area in IX; a special effect routine is called with IX = the area. */
	.section .gap1,"ax"

	.global TURN_OFF_SOUND
TURN_OFF_SOUND:			/* all four generators to full attenuation; only A changes */
	ld a,0x9F
	out (SND_PORT),a
	ld a,0xBF
	out (SND_PORT),a
	ld a,0xDF
	out (SND_PORT),a
	ld a,0xFF
	out (SND_PORT),a
	ret

	.global SOUND_INIT
SOUND_INIT:			/* HL = song list in RAM (four bytes per song: data, area), B = number of areas */
	ld (SND_LIST),hl
	inc hl
	inc hl
	ld e,(hl)
	inc hl
	ld d,(hl)		/* DE = the first song's area */
	ld a,0xFF
si_loop:
	ld (de),a
	ld hl,10
	add hl,de
	ex de,hl
	djnz si_loop
	xor a
	ld (de),a		/* the end of the areas */
	ld hl,snd_dummy
	ld (SND_CH0),hl
	ld (SND_CH0+2),hl
	ld (SND_CH0+4),hl
	ld (SND_CH0+6),hl
	ld a,0xFF
	ld (SAVE_CTRL),a
	jp TURN_OFF_SOUND
snd_dummy:
	.byte 0xFF		/* the inactive area every idle channel points at */

/* B = song number (1 is first). Out: HL = its area, DE = its entry in the song list. Destroys A. */
song_area:
	ld a,b
	dec a
	ld l,a
	ld h,0
	add hl,hl
	ld e,l
	ld d,h			/* DE = 2i */
	add hl,hl
	push hl			/* 4i */
	add hl,hl
	add hl,de		/* 10i */
	ex de,hl
	ld hl,(SND_LIST)
	inc hl
	inc hl
	ld a,(hl)
	inc hl
	ld h,(hl)
	ld l,a			/* the first song's area */
	add hl,de
	pop de
	push hl
	ld hl,(SND_LIST)
	add hl,de
	ex de,hl
	pop hl
	ret

	.global PLAY_IT
PLAY_IT:			/* B = song number */
	call song_area
	ld a,(hl)
	and 0x3F
	cp b
	ret z
	ld (hl),b
	inc hl
	ld a,(de)
	ld (hl),a
	inc de
	inc hl
	ld a,(de)
	ld (hl),a
	dec hl
	dec hl
	push hl
	pop ix
	call load_note
	jp update_ch_ptrs

/* The four channel pointers: each channel plays the highest area on it. */
update_ch_ptrs:
	ld hl,snd_dummy
	ld (SND_CH0),hl
	ld (SND_CH0+2),hl
	ld (SND_CH0+4),hl
	ld (SND_CH0+6),hl
	ld hl,(SND_LIST)
	inc hl
	inc hl
	ld e,(hl)
	inc hl
	ld d,(hl)
uc_loop:
	ld a,(de)
	or a
	ret z
	cp 0xFF
	jr z,uc_next
	rlca
	rlca
	and 3
	add a,a
	ld l,a
	ld h,0
	ld bc,SND_CH0
	add hl,bc
	ld (hl),e
	inc hl
	ld (hl),d
uc_next:
	ld hl,10
	add hl,de
	ex de,hl
	jr uc_loop

/* Loads the next note of the area at IX. Byte 0 becomes (control AND $C0) OR the old song number; fields a note does not set stay as they were. */
load_note:
	ld l,(ix+1)
	ld h,(ix+2)
ln_again:
	ld a,(hl)
	inc hl
	ld c,a
	and 0xC0
	ld b,a
	ld a,(ix+0)
	and 0x3F
	or b
	ld (ix+0),a
	bit 5,c
	jp nz,ln_rest
	bit 4,c
	jp nz,ln_endrep
	ld a,c
	and 0x3C
	cp 0x04
	jp z,ln_special
	ld a,c
	and 3
	jr z,ln_k0
	cp 1
	jr z,ln_k1
	cp 2
	jr z,ln_k2
	call ln_three		/* kind 3: both sweeps: timer, step, +8, +9 */
	call ln_freq
	call ln_atn
	jr ln_store
ln_k0:				/* simple note: no sweeps */
	call ln_three
	ld (ix+7),0
	ld (ix+8),0
	jr ln_store
ln_k1:				/* frequency sweep */
	call ln_three
	call ln_freq
	ld (ix+8),0
	jr ln_store
ln_k2:				/* attenuation sweep; the noise channel has no first data byte and +3 gets the control byte */
	ld (ix+7),0
	ld a,c
	and 0xC0
	jr z,ln_k2n
	call ln_three
	call ln_atn
	jr ln_store
ln_k2n:
	ld (ix+3),c
	ld a,(hl)
	inc hl
	ld (ix+4),a
	ld a,(hl)
	inc hl
	ld (ix+5),a
	call ln_atn
ln_store:
	ld (ix+1),l
	ld (ix+2),h
	ret
ln_three:			/* period low, attenuation and period bits 9-8, duration */
	ld a,(hl)
	inc hl
	ld (ix+3),a
	ld a,(hl)
	inc hl
	ld (ix+4),a
	ld a,(hl)
	inc hl
	ld (ix+5),a
	ret
ln_freq:			/* sweep timer byte and step */
	ld a,(hl)
	inc hl
	ld (ix+6),a
	ld a,(hl)
	inc hl
	ld (ix+7),a
	ret
ln_atn:				/* attenuation sweep byte and its timer */
	ld a,(hl)
	inc hl
	ld (ix+8),a
	ld a,(hl)
	inc hl
	ld (ix+9),a
	ret
ln_rest:			/* duration in bits 4-0, attenuation off, period bits 9-8 cleared, low byte kept */
	ld a,c
	and 0x1F
	ld (ix+5),a
	ld (ix+4),0xF0
	ld (ix+7),0
	ld (ix+8),0
	jr ln_store
ln_endrep:
	bit 3,c
	jr nz,ln_repeat
	ld (ix+0),0xFF		/* END: the area goes inactive */
	jr ln_store
ln_repeat:			/* REPEAT: start again from the song's data pointer, as PLAY_IT does */
	ld a,(ix+0)
	and 0x3F
	ld b,a
	call song_area
	ld a,(de)
	ld l,a
	inc de
	ld a,(de)
	ld h,a
	jp ln_again
ln_special:			/* special effect: X is called with A = song, B = control, HL = after the note, IX = area, IY = X; then X+7 once */
	ld e,(hl)
	inc hl
	ld d,(hl)
	inc hl
	ld (ix+1),e
	ld (ix+2),d
	push ix
	push bc			/* C = the control byte, kept for the last step */
	ld a,(ix+0)
	and 0x3F
	ld b,c
	push de
	pop iy
	call jp_iy
	pop bc
	pop ix
	push ix
	push bc
	ld de,7
	add iy,de
	call jp_iy
	pop bc
	pop ix
	ld a,c
	and 0x3F
	cp 4
	ret nz
	ld a,c
	and 0xC0
	or 0x3E
	ld (ix+0),a
	ret
jp_iy:
	jp (iy)
jp_hl:
	jp (hl)

/* FREQ_SWEEP (IX = area): Z set when the note is over, reset when it goes on. */
FREQ_SWEEP_:
	ld a,(ix+7)
	or a
	jr nz,fs_sweep
	ld a,(ix+5)		/* no frequency sweep: the duration counts down; the last count leaves it at 1 */
	dec a
	ret z
	ld (ix+5),a
	ret
fs_sweep:
	push ix
	pop hl
	ld de,6
	add hl,de
	call DECLSN_
	ret nz			/* the timer has not expired: nothing else this call */
	call MSNTOLSN_
	ld a,(ix+5)
	dec a
	ret z			/* the d-th expiry ends the note */
	ld (ix+5),a
	ld de,3
	or a
	sbc hl,de		/* HL = the period word */
	ld a,(ix+7)
	call ADD816_		/* adds the signed step, carries into +4's upper bits */
	res 2,(ix+4)
	ld a,1
	or a
	ret

/* ATN_SWEEP (IX = area): Z set when the sweep is over or there is none, reset while it runs. */
ATN_SWEEP_:
	ld a,(ix+8)
	or a
	ret z
	push ix
	pop hl
	ld de,9
	add hl,de
	call DECLSN_
	ret nz			/* the counter has not expired */
	call MSNTOLSN_		/* reload the counter */
	dec hl
	call DECLSN_		/* one step fewer to go */
	jr nz,as_step
	ld (hl),0		/* the sweep ends and the attenuation holds */
	ret
as_step:
	ld a,(hl)
	and 0xF0
	ld b,a			/* the step */
	dec hl
	dec hl
	dec hl
	dec hl
	ld a,(hl)
	add a,b			/* attenuation nibble + step nibble, mod 16 */
	ld (hl),a
	ld a,1
	or a
	ret

/* LEAVE_EFFECT: HL = next note, DE = address of the byte holding the song number to restore, IX = area. Changes A and B only. */
LEAVE_EFFECT_:
	ld (ix+1),l
	ld (ix+2),h
	ld a,(ix+0)
	and 0xC0
	ld b,a
	ld a,(de)
	and 0x3F
	or b
	ld (ix+0),a
	ret

/* EFXOVER: load the next note of the area at IX now; rebuild the channel pointers if byte 0 changed. */
EFXOVER_:
	ld a,(ix+0)
	push af
	call load_note
	pop af
	cp (ix+0)
	ret z
	jp update_ch_ptrs

	.global PLAY_SONGS
PLAY_SONGS:			/* sends the current period and attenuation of each active channel, the off byte of an idle one */
	ld hl,(SND_CH0+2)
	ld d,0x80
	call ps_tone
	ld hl,(SND_CH0+4)
	ld d,0xA0
	call ps_tone
	ld hl,(SND_CH0+6)
	ld d,0xC0
	call ps_tone
	ld hl,(SND_CH0)
	ld a,(hl)
	cp 0xFF
	jr z,ps_noise_off
	inc hl
	inc hl
	inc hl
	inc hl
	ld a,(hl)		/* attenuation (bits 7-4) and the noise control (bits 3-0) */
	ld c,a
	rrca
	rrca
	rrca
	rrca
	and 0x0F
	or 0xF0
	out (SND_PORT),a
	ld a,c
	and 0x0F
	ld hl,SAVE_CTRL
	cp (hl)
	ret z
	ld (hl),a
	or 0xE0
	out (SND_PORT),a
	ret
ps_noise_off:
	ld a,0xFF
	out (SND_PORT),a
	ret
ps_tone:			/* HL = area, D = the channel's period latch ($80, $A0, $C0) */
	ld a,(hl)
	cp 0xFF
	jr z,ps_off
	inc hl
	inc hl
	inc hl
	ld e,(hl)		/* period low byte */
	inc hl
	ld c,(hl)		/* attenuation and the period's upper bits */
	ld a,c
	rrca
	rrca
	rrca
	rrca
	and 0x0F
	or d
	or 0x10
	out (SND_PORT),a
	ld a,e
	and 0x0F
	or d
	out (SND_PORT),a
	ld a,e
	rrca
	rrca
	rrca
	rrca
	and 0x0F
	ld e,a
	ld a,c
	rlca
	rlca
	rlca
	rlca
	and 0xF0		/* the whole low nibble of +4 goes up: a stray bit 3 shows as bit 7 */
	or e
	out (SND_PORT),a
	ret
ps_off:
	ld a,d
	or 0x1F
	out (SND_PORT),a
	ret

	.global SOUND_MAN
SOUND_MAN:			/* every area from song 1 until one whose byte 0 is 0, in order */
	ld hl,(SND_LIST)
	inc hl
	inc hl
	ld e,(hl)
	inc hl
	ld d,(hl)
sm_loop:
	ld a,(de)
	or a
	ret z
	push de
	cp 0xFF
	jr z,sm_next
	push de
	pop ix
	and 0x3F
	cp 0x3E
	jr nz,sm_normal
	ld l,(ix+1)		/* an effect is running: its routine at X+7, nothing else */
	ld h,(ix+2)
	ld bc,7
	add hl,bc
	call jp_hl
	jr sm_next
sm_normal:
	call ATN_SWEEP_
	call FREQ_SWEEP_
	jr nz,sm_next
	call EFXOVER_		/* the note is over: load the next one */
sm_next:
	pop de
	ld hl,10
	add hl,de
	ex de,hl
	jr sm_loop
