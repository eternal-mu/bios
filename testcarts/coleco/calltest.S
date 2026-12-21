/* SPDX-License-Identifier: MPL-2.0
 * coleco-calltest: a ColecoVision cartridge booted by tools/emuboot and CI. Written from public documentation alone
 * (cartridge header, RAM map, jump-table addresses). It contains no BIOS code, data, logo or text.
 *
 * What it does: at START_GAME it records the hand-off state in a result block in RAM, then runs the case block at CASE ($9F00,
 * patched by tools/cvcase): presets RAM, loads every register, calls one BIOS address, stores the registers after
 * the call, and parks. Markers (an OUT to MARKER_PORT) tell the observer: $10 hand-off recorded, $01 call starts, $02 call returned.
 * Build: testcarts/coleco/build.sh  (TITLE=1 builds the variant with the AA55 header, which makes the BIOS show its title screen).
 *
 * Case block at $9F00 (little endian):
 *   +0  u16  address to call            +2  u8  context: 0 main, 1 from the NMI handler
 *   +3  u8   flags: bit0 write VDP register 1 first (value at +4) so the NMI is enabled
 *   +4  u8   VDP register 1 value       +5  20 bytes: AF BC DE HL IX IY AF' BC' DE' HL' as loaded before the call
 *   +25 u8   preset count n (max 8)     +32 n x 16 bytes: u16 address, u8 length (max 13), data
 * Result block at RES ($7030): +0 stage (0 none, 1 hand-off recorded, 2 call started, 3 call returned), +1 frame counter u16 (NMIs seen),
 *   +3 hand-off: SP u16, AF BC DE HL IX IY (12), I, R, IFF2 (P/V of LD A,I)   (21 bytes, to +$18)
 *   +$18 after the call: AF BC DE HL IX IY AF' BC' DE' HL' SP (22 bytes, to +$2E)
 */
	.equ RES, 0x7030
	.equ R_STAGE, RES+0
	.equ R_FRAMES, RES+1
	.equ R_HSP, RES+3
	.equ R_HREGS, RES+5
	.equ R_HI, RES+17
	.equ R_HR, RES+18
	.equ R_HIFF, RES+19
	.equ R_POST, RES+0x18
	.equ CASE, 0x9F00
	.equ CALLEE, RES+0x32
	.equ MARKER_PORT, 0x20		/* unused write port on the console; an emulator observer picks it up. Override: --defsym MARKER_PORT=n */
	.equ SCRATCH_SP, 0x7380		/* the cart's own stack for running the case, clear of the BIOS RAM at $73BA and up */

	.section .hdr,"ax"
	.if TITLE
	.byte 0xAA, 0x55		/* the BIOS shows its title screen, then starts the game */
	.else
	.byte 0x55, 0xAA		/* the BIOS starts the game at once */
	.endif
	.word 0x7100			/* LOCAL_SPR_TABLE: RAM copy of the sprite name table */
	.word 0x7180			/* SPRITE_ORDER */
	.word 0x7200			/* WORK_BUFFER (256 bytes) */
	.word 0x7300			/* CONTROLLER_MAP (12 bytes) */
	.word start			/* START_GAME */
	jp unexpected			/* RST 08h */
	jp unexpected			/* RST 10h */
	jp unexpected			/* RST 18h */
	jp unexpected			/* RST 20h */
	jp unexpected			/* RST 28h */
	jp unexpected			/* RST 30h */
	jp irq				/* IRQ (RST 38h) */
	jp nmi				/* NMI */
	/* GAME_NAME: "LINE3/LINE2/YEAR" */
	.ascii "CALL TEST/RELIABIOS/2026"

	.text
unexpected:
	ld a,0xEE
	ld (R_STAGE+0x30),a		/* a trap byte in the result block: an unexpected RST was taken */
	jr unexpected
irq:	ei
	reti
nmi:	push af
	in a,(0xBF)			/* read the VDP status: it clears the frame flag, so the next frame's flag is a new NMI (the BIOS's own NMI entry is a bare jump) */
	push hl
	ld hl,(R_FRAMES)
	inc hl
	ld (R_FRAMES),hl
	ld a,(CASE+2)
	cp 1
	jr nz,nmi_out
	ld a,(R_STAGE)
	cp 1
	jr nz,nmi_out
	call run_case			/* context 1: the call runs inside the NMI, on the stack the BIOS left */
nmi_out:
	pop hl
	pop af
	retn

start:	/* first instruction at hand-off: nothing before this may touch a register or the stack */
	ld (R_HSP),sp
	ld (R_HREGS+2),bc
	ld (R_HREGS+4),de
	ld (R_HREGS+6),hl
	ld (R_HREGS+8),ix
	ld (R_HREGS+10),iy
	push af
	pop hl
	ld (R_HREGS+0),hl
	ld a,i
	push af
	ld (R_HI),a
	pop hl
	ld a,l
	and 4				/* P/V = IFF2 */
	ld (R_HIFF),a
	ld a,r
	ld (R_HR),a
	ld a,1
	ld (R_STAGE),a
	ld a,0x10
	out (MARKER_PORT),a
	ld sp,SCRATCH_SP
	ld a,(CASE+3)
	and 1
	jr z,noint
	ld a,(CASE+4)
	out (0xBF),a			/* VDP register write: value, then register number | $80 (register 1) */
	ld a,0x81
	out (0xBF),a
noint:	ld a,(CASE+2)
	or a
	jr nz,idle			/* context 1: the NMI handler path below runs the case */
	call run_case
idle:	ld a,(R_STAGE)
	cp 3
	jr z,park
	halt
	jr idle
park:	di
	halt
	jr park

/* run_case: presets, registers, the call, the register capture. Called from the main loop (context 0). */
run_case:
	ld ix,CASE+32
	ld a,(CASE+25)
	ld b,a
	or a
	jr z,nopre
pre:	ld l,(ix+0)
	ld h,(ix+1)
	ld c,(ix+2)
	ld a,c
	or a
	jr z,pnext
	push ix
	pop de
	inc de
	inc de
	inc de				/* DE = data */
pcopy:	ld a,(de)
	ld (hl),a
	inc de
	inc hl
	dec c
	jr nz,pcopy
pnext:	ld de,16
	add ix,de
	djnz pre
nopre:	ld hl,(CASE+0)
	ld (CALLEE),hl
	exx
	ld bc,(CASE+5+14)		/* BC' */
	ld de,(CASE+5+16)		/* DE' */
	ld hl,(CASE+5+18)		/* HL' */
	exx
	ld bc,(CASE+5+12)
	push bc
	pop af				/* AF' loaded via the stack: AF first */
	ex af,af'
	ld bc,(CASE+5+0)
	push bc
	pop af
	ld bc,(CASE+5+2)
	ld de,(CASE+5+4)
	ld hl,(CASE+5+6)
	ld ix,(CASE+5+8)
	ld iy,(CASE+5+10)
	push af
	ld a,0x01
	out (MARKER_PORT),a
	ld a,2
	ld (R_STAGE),a
	pop af
	call do_call
	push af
	ld a,0x02
	out (MARKER_PORT),a
	pop af
	ld (R_POST+2),bc
	ld (R_POST+4),de
	ld (R_POST+6),hl
	ld (R_POST+8),ix
	ld (R_POST+10),iy
	ld (R_POST+20),sp
	push af
	pop hl
	ld (R_POST+0),hl
	ex af,af'
	push af
	pop hl
	ld (R_POST+12),hl
	ex af,af'
	exx
	ld (R_POST+14),bc
	ld (R_POST+16),de
	ld (R_POST+18),hl
	exx
	ld a,3
	ld (R_STAGE),a
	ret
do_call:
	ld hl,(CALLEE)
	push hl
	ld hl,(CASE+5+6)		/* restore HL: the call address was fetched through it */
	ret				/* jumps to the callee with every register loaded; its RET returns to the caller of do_call */

	.section .case,"a"
	.word 0x1FFD			/* default case: RAND_GEN, main context, no flags, all registers 0, no presets */
	.byte 0, 0, 0
	.fill 20, 1, 0
	.byte 0
	.fill 6, 1, 0
	.fill 128, 1, 0
