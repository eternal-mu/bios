/* SPDX-License-Identifier: MPL-2.0
 * Timers: a table of three-byte entries, flags then a count (short: count and reload bytes; long one-shot: a 16-bit count;
 * long repeating: a pointer to a four-byte block of current and original counts). */
	.text

	.section .tF,"ax"
	.global INIT_TIMER
INIT_TIMER:			/* HL = table, DE = data block base; returns them swapped */
	ld (TIMER_TABLE_BASE),hl
	ld (NEXT_TIMER_DATA),de
	ld (hl),T_FREE|T_EOT
	ex de,hl
	ret

	.section .tD,"ax"
	.global REQUEST_SIGNAL
REQUEST_SIGNAL:			/* HL = length, A non-zero = repeating. Returns A = the timer number */
	ld c,a
	ld b,0
	ld de,(TIMER_TABLE_BASE)
rs_scan:
	ld a,(de)
	bit 5,a
	jr nz,rs_found
	inc de
	inc de
	inc de
	inc b
	jr rs_scan
rs_found:
	and T_EOT
	push af			/* nonzero if this was the end entry */
	push de
	ld a,c
	or a
	ld c,0
	jr z,rs_nrep
	ld c,T_REPEAT
rs_nrep:
	ld a,h
	or a
	jr z,rs_short
	ld a,c
	or T_LONG
	ld c,a
	ld (de),a
	inc de
	bit 6,c
	jr nz,rs_longrep
	ld a,l
	ld (de),a
	inc de
	ld a,h
	ld (de),a
	jr rs_done
rs_longrep:
	push hl
	ld hl,(NEXT_TIMER_DATA)
	ld a,l
	ld (de),a
	inc de
	ld a,h
	ld (de),a
	pop de
	ld (hl),e
	inc hl
	ld (hl),d
	inc hl
	ld (hl),e
	inc hl
	ld (hl),d
	inc hl
	ld (NEXT_TIMER_DATA),hl
	jr rs_done
rs_short:
	ld a,c
	ld (de),a
	inc de
	ld a,l
	ld (de),a
	inc de
	ld (de),a
rs_done:
	pop de
	pop af
	jr z,rs_ret
	inc de
	inc de
	inc de
	ld a,T_FREE|T_EOT
	ld (de),a
rs_ret:
	ld a,b
	ret

	.section .gap6,"ax"
/* Finds timer number B: HL = its entry, carry set if the number is beyond the end marker. */
timer_entry:
	ld hl,(TIMER_TABLE_BASE)
te_walk:
	ld a,b
	or a
	ret z
	ld a,(hl)
	and T_EOT
	jr nz,te_beyond
	inc hl
	inc hl
	inc hl
	dec b
	jr te_walk
te_beyond:
	scf
	ret

	.section .tD,"ax"
	.global TEST_SIGNAL
TEST_SIGNAL:			/* A = timer number. A = 1 (Z clear) when done, else 0 (Z set); a done one-shot is freed */
	ld b,a
	call timer_entry
	jr c,ts_none
	ld a,(hl)
	bit 5,a
	jr nz,ts_none
	bit 7,a
	jr z,ts_none
	and 0x7F
	bit 6,a
	jr nz,ts_keep
	or T_FREE
ts_keep:
	ld (hl),a
	ld a,1
	or a
	ret
ts_none:
	xor a
	ret

	.section .tG,"ax"
	.global FREE_SIGNAL
FREE_SIGNAL:			/* A = timer number */
	ld b,a
	call timer_entry
	ret c
	ld a,(hl)
	and T_REPEAT|T_LONG
	cp T_REPEAT|T_LONG
	jr nz,fs_mark
	push hl
	inc hl
	ld e,(hl)
	inc hl
	ld d,(hl)		/* DE = this timer's block */
	push de
	ld hl,(NEXT_TIMER_DATA)
	or a
	sbc hl,de
	ld bc,4
	or a
	sbc hl,bc		/* HL = bytes above the block */
	ld b,h
	ld c,l
	pop de
	push de
	ld hl,4
	add hl,de
	ld a,b
	or c
	jr z,fs_moved
	ldir			/* later blocks slide down by four */
fs_moved:
	ld hl,(NEXT_TIMER_DATA)
	dec hl
	dec hl
	dec hl
	dec hl
	ld (NEXT_TIMER_DATA),hl
	pop bc			/* BC = the freed block's old address */
	ld hl,(TIMER_TABLE_BASE)
fs_fix:
	ld a,(hl)
	and T_REPEAT|T_LONG|T_FREE
	cp T_REPEAT|T_LONG
	jr nz,fs_fnext
	push hl
	inc hl
	ld e,(hl)
	inc hl
	ld d,(hl)
	ld a,e
	sub c
	ld a,d
	sbc a,b			/* carry set if the block lies below the freed one */
	jr c,fs_nolower
	jr z,fs_chk_eq
	jr fs_lower
fs_chk_eq:
	ld a,e
	cp c
	jr z,fs_nolower
fs_lower:
	dec de
	dec de
	dec de
	dec de
	ld (hl),d
	dec hl
	ld (hl),e
fs_nolower:
	pop hl
fs_fnext:
	ld a,(hl)
	and T_EOT
	jr nz,fs_fixed
	inc hl
	inc hl
	inc hl
	jr fs_fix
fs_fixed:
	pop hl
fs_mark:
	ld a,(hl)
	or T_FREE
	ld (hl),a
	ret

	.section .tA,"ax"
	.global TIME_MGR
TIME_MGR:			/* counts every timer down by one; call once a frame */
	ld hl,(TIMER_TABLE_BASE)
tm_loop:
	ld a,(hl)
	bit 5,a
	jr nz,tm_next
	bit 3,a
	jr nz,tm_long
	inc hl
	dec (hl)
	jr nz,tm_s_end
	bit 6,a
	jr z,tm_s_set
	inc hl
	ld a,(hl)
	dec hl
	ld (hl),a
tm_s_set:
	dec hl
	set 7,(hl)
	inc hl
tm_s_end:
	dec hl
	jr tm_next
tm_long:
	bit 6,a
	jr nz,tm_lrep
	inc hl
	ld e,(hl)
	inc hl
	ld d,(hl)
	dec de
	ld a,d
	or e
	jr nz,tm_l_store
	inc de
	ld (hl),d
	dec hl
	ld (hl),e
	dec hl
	set 7,(hl)
	jr tm_next
tm_l_store:
	ld (hl),d
	dec hl
	ld (hl),e
	dec hl
	jr tm_next
tm_lrep:
	push hl
	inc hl
	ld e,(hl)
	inc hl
	ld d,(hl)
	ex de,hl
	ld e,(hl)
	inc hl
	ld d,(hl)
	dec de
	ld a,d
	or e
	jr nz,tm_lr_store
	inc hl
	ld e,(hl)
	inc hl
	ld d,(hl)
	dec hl
	dec hl
	dec hl
	ld (hl),e
	inc hl
	ld (hl),d
	pop hl
	set 7,(hl)
	jr tm_next
tm_lr_store:
	ld (hl),d
	dec hl
	ld (hl),e
	pop hl
tm_next:
	ld a,(hl)
	and T_EOT
	ret nz
	inc hl
	inc hl
	inc hl
	jr tm_loop
