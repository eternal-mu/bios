/* SPDX-License-Identifier: MPL-2.0
 * reliaBIOS Neo Geo Z80 system BIOS (sm1), written from public documentation only.
 * Behaviour: reset to idle, NMI dispatch, command $01, $02 (reply only), every other byte but $00 and $10 the same reply, $03, and $07, which
 * is this image's own: play the boot jingle.
 * Section names are at most 8 characters (COFF): .vect holds the vectors, .text the code and tables.
 * Hardware: port $00 command in (reading it acknowledges the NMI) and command-latch clear (write), $0C reply out,
 * $04/$05 YM2610 chip port 0 (address, data), $06/$07 chip port 1, $08 NMI on, $18 NMI off; work RAM $F800-$FFFF.
 * The defaults this image takes are listed in README.md.
 */
	.equ	P_CMD, 0x00		/* read: command byte and NMI acknowledge; write: clear the command latch */
	.equ	P_YM0A, 0x04		/* YM2610 chip port 0, address (a read gives the busy flag in bit 7) */
	.equ	P_YM0D, 0x05
	.equ	P_YM1A, 0x06		/* YM2610 chip port 1, address */
	.equ	P_YM1D, 0x07
	.equ	P_NMI_ON, 0x08
	.equ	P_NMI_OFF, 0x18
	.equ	P_REPLY, 0x0C
	.equ	STACK_TOP, 0xFFFC	/* top of work RAM; the three bytes above it hold the wait loop */
	.equ	LOOP_ADDR, 0xFFFD	/* a jp-to-itself here, the public example's address */

	.section .vect,"ax"
	.global reset
reset:	di
	jp start
	.org 0x38
irq:	push af			/* YM2610 timer interrupt: the timers are never enabled, so this only clears a stray flag */
	ld a,0x27
	out (P_YM0A),a
	ld a,0x30		/* reset both timer flags, load and enable bits clear */
	out (P_YM0D),a
	pop af
	ei
	reti
	.org 0x66
	.global nmi
nmi:	push af
	jp nmi_dispatch

	.text
/* Reset to idle. Also the target of command $03. */
	.global start
start:	di
	ld sp,STACK_TOP
	im 1
	xor a
	out (P_NMI_OFF),a	/* a real reset leaves the NMI disabled; a soft reset (command $03) lands here too */
	out (P_CMD),a		/* clear the command latch */
	out (P_REPLY),a		/* clear the reply latch: the reply reads $00 after reset */
	call ym_silence
	ei
	out (P_NMI_ON),a	/* the NMI is enabled at start-up, not polled; the value written is not used */
idle:	halt			/* the NMI wakes the CPU; its handler returns here (retn) and the loop halts again */
	jr idle

/* NMI dispatch. A is saved by the vector. Commands are not queued: the latch holds one byte. */
nmi_dispatch:
	in a,(P_CMD)		/* the read acknowledges the NMI */
	cp 0x01
	jr z,cmd_prepare_switch
	cp 0x03
	jr z,cmd_soft_reset
	cp 0x07
	jp z,cmd_jingle
	or a			/* $00 and $10: no reply, nothing touched (the latch keeps its value) */
	jr z,cmd_quiet
	cp 0x10
	jr z,cmd_quiet
	/* $02 and every other byte: the single reply $80, once. */
	.global cmd_eyecatcher
cmd_eyecatcher:			/* /no jingle; the command is accepted and answered */
	ld a,0x80
	out (P_REPLY),a
cmd_quiet:
	pop af
	retn

/* $01 prepare for slot switch: silence, latches clear, wait loop in RAM, then the reply, then park in RAM. */
	.global cmd_prepare_switch
cmd_prepare_switch:
	di
	ld sp,STACK_TOP
	call ym_silence
	xor a
	out (P_CMD),a
	out (P_REPLY),a
	ld a,0xC3		/* jp LOOP_ADDR, placed at LOOP_ADDR: the loop exists before the reply is written */
	ld (LOOP_ADDR),a
	ld a,LOOP_ADDR & 0xFF
	ld (LOOP_ADDR + 1),a
	ld a,LOOP_ADDR >> 8
	ld (LOOP_ADDR + 2),a
	ei
	ld a,0x01
	out (P_REPLY),a		/* the reply to every $01 is $01 */
	jp LOOP_ADDR		/* from here the Z80 runs RAM until the 68000 resets it with $03 */

/* $03 soft reset: no reply; start clears the reply latch itself. */
	.global cmd_soft_reset
cmd_soft_reset:
	di
	ld sp,STACK_TOP
	jp start

/* $07 play the boot jingle (the MVS eye-catcher's sound, neogeo/jingle.S sends it): no reply. It runs inside the NMI handler, counting frames with
 * timer A. A loop it interrupted in RAM (a sound program parked by $01) is returned to; code it interrupted in ROM is not, since the 68000 switches
 * the ROM under the CPU here and at the launch: the CPU halts until the next command. It uses only the shadow registers and no stack of its own, so
 * the NMI's two pushes are the only RAM it touches. $01 and $03 stop it at once: their NMI is taken as ever and resets the stack. The stream (jingle.inc, exported from
 * branding/jingles/ at build time) ends every register it wrote where ym_silence leaves it. */
	.global cmd_jingle
cmd_jingle:
	pop af			/* the vector's push: the interrupted A and flags back */
	ex af,af'
	exx
	pop hl			/* the return address, read and left where it was */
	push hl
	ld c,h			/* its high byte: RAM is $F8 and up */
	ld hl,jingle_timer
1:	in a,(P_YM0A)		/* bit 7 is the busy flag */
	rla
	jr c,1b
	ld a,(hl)
	inc hl
	cp 0xFF			/* the end of a frame */
	jr z,2f
	cp 0xFE			/* the end */
	jr z,5f
	out (P_YM0A),a		/* address */
	ld a,(hl)
	inc hl
	out (P_YM0D),a		/* data */
	jr 1b
2:	ld a,(hl)
	cp 0xFE
	jr nz,3f
	ld hl,jingle_tail	/* after the last frame: the timer back, no tick to wait for */
	jr 1b
3:	in a,(P_YM0A)		/* bit 0: timer A has overflowed */
	and 0x01
	jr z,3b
4:	in a,(P_YM0A)
	rla
	jr c,4b
	ld a,0x27
	out (P_YM0A),a
	ld a,0x15		/* timer A still loaded and enabled, its flag reset */
	out (P_YM0D),a
	jr 1b
5:	ld a,c
	cp 0xF8
	jr c,6f
	exx
	ex af,af'
	retn
6:	exx
	ex af,af'
	inc sp			/* drop the return address */
	inc sp
7:	halt
	jr 7b

jingle_timer:			/* NA = 85: a tick every 16.9 ms, an MVS frame; the stream follows with no frame end between */
	.byte 0x24, 0x15, 0x25, 0x01, 0x27, 0x15
	.include "jingle.inc"
jingle_tail:
	.byte 0x24, 0x00, 0x25, 0x00, 0x27, 0x30, 0xFE

/* Silence the YM2610: every voice off, timers stopped. Waits for the busy flag before each write and after the last.
 * the write order is this image's own; the FM release and level writes go beyond the documented list so a key-off cannot leave a long tail. */
	.global ym_silence
ym_silence:
	ld hl,ym_tab0
	ld c,P_YM0A
	call ym_table
	ld hl,ym_tab1
	ld c,P_YM1A
	jp ym_table

/* HL = table of (register, value) byte pairs ended by register $FF, C = the chip port's address port ($04 or $06; data is C+1).
 * B stays 0 (it is the high address byte of OUT (C),A). */
ym_table:
	ld b,0
1:	call ym_wait
	ld a,(hl)
	cp 0xFF
	ret z
	inc hl
	out (c),a		/* address */
	ld a,(hl)
	inc hl
	inc c
	out (c),a		/* data */
	dec c
	jr 1b

ym_wait:
2:	in a,(P_YM0A)		/* bit 7 is the busy flag */
	rla
	jr c,2b
	ret

	.macro fm_regs
	.irp x,0x01,0x02,0x05,0x06,0x09,0x0A,0x0D,0x0E	/* channel 1 and 2 of this chip port, operators 1-4 */
	.byte 0x80 + \x, 0xFF	/* sustain level and release rate at their maximum */
	.byte 0x40 + \x, 0x7F	/* total level at its maximum attenuation */
	.endr
	.endm

ym_tab0:			/* chip port 0 */
	.byte 0x07, 0x3F	/* SSG mixer: tone and noise off on all three channels */
	.byte 0x08, 0x00	/* SSG volumes zero, envelope mode off */
	.byte 0x09, 0x00
	.byte 0x0A, 0x00
	fm_regs
	.byte 0x28, 0x01	/* FM key off, the four channels (1, 2 on this port; 5, 6 are selected through the same register) */
	.byte 0x28, 0x02
	.byte 0x28, 0x05
	.byte 0x28, 0x06
	.byte 0x10, 0x01	/* ADPCM-B: reset, output off, volume zero, then leave reset */
	.byte 0x11, 0x00
	.byte 0x1B, 0x00
	.byte 0x10, 0x00
	.byte 0x24, 0x00	/* timers: both periods zero, flags reset, nothing loaded or enabled */
	.byte 0x25, 0x00
	.byte 0x26, 0x00
	.byte 0x27, 0x30
	.byte 0xFF

ym_tab1:			/* chip port 1 */
	.byte 0x00, 0xBF	/* ADPCM-A: dump (key off) all six channels */
	.byte 0x01, 0x3F	/* ADPCM-A master volume at a known value (maximum; the dump leaves nothing playing) */
	.byte 0x08, 0x00	/* ADPCM-A channels 1-6: pan off, level zero */
	.byte 0x09, 0x00
	.byte 0x0A, 0x00
	.byte 0x0B, 0x00
	.byte 0x0C, 0x00
	.byte 0x0D, 0x00
	fm_regs
	.byte 0xFF
