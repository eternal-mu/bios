/* SPDX-License-Identifier: MPL-2.0
 * reliaBIOS ColecoVision OS-7 replacement. Written from public documentation only.

 * entry points, each a jump to its code below), .text $0B00 (code and data), .ctab $1F61 (the 53-slot jump table, three bytes per `jp nn`, ending exactly at $1FFF).
 * Files: defs.inc (ports, RAM, header), vdp.S, ctrl.S, timer.S, snd.S, util.S, obj.S (objects), mobile.S (the mobile object and PM2), pascal.S (the Pascal slots), boot.S, and boot_data.inc (generated
 * by gen_boot.py from branding/ at every build, never committed).
 */
	.include "defs.inc"
	.macro slot name
	jp \name
	.endm

	.section .vect,"ax"
	.global reset
reset:	jp reset_main		/* the rest of the reset path is in .text: RST 08h sits eight bytes on */
	.org 0x08
	jp 0x800C		/* RST 08h soft vector in the cartridge header (public name RST_8H_RAM) */
	.org 0x10
	jp 0x800F
	.org 0x18
	jp 0x8012
	.org 0x20
	jp 0x8015
	.org 0x28
	jp 0x8018
	.org 0x30
	jp 0x801B
	.org 0x38
	jp 0x801E		/* IRQ_INT_VECT */
	.org 0x66
nmi:	jp 0x8021		/* NMI_INT_VECT: a bare jump, no register saved, no status read */
	.org 0x69
	.global america
america:	.byte 0x3C	/* 60 = NTSC, 50 = PAL. Emulator cores overwrite this byte at reset. */
	.global ascii_table_ptr
ascii_table_ptr:	.word br_chars+(65-BR_FIRST_CODE)*8
	.global number_table_ptr
number_table_ptr:	.word br_chars+(48-BR_FIRST_CODE)*8

	/* Fixed-address entry points outside the jump table (pins.toml [[symbol]]). Each group is its own section so the code in between can use the gaps
	 * (bios.ld places .fx1 to .fx10 at the pinned addresses and .gap1 to .gap3 in the space between them). */
	.section .fx1,"ax"
	.global FREQ_SWEEP
FREQ_SWEEP:	jp FREQ_SWEEP_
	.section .fx2,"ax"
	.global ATN_SWEEP
ATN_SWEEP:	jp ATN_SWEEP_
	.section .fx3,"ax"
	.global DECLSN
DECLSN:	jp DECLSN_
	.org 0x019B-0x0190
	.global DECMSN
DECMSN:	jp DECMSN_
	.org 0x01A6-0x0190
	.global MSNTOLSN
MSNTOLSN:	jp MSNTOLSN_
	.org 0x01B1-0x0190
	.global ADD816
ADD816:	jp ADD816_
	.section .fx4,"ax"
	.global LEAVE_EFFECT
LEAVE_EFFECT:	jp LEAVE_EFFECT_
	.section .fx5,"ax"
	.global EFXOVER
EFXOVER:	jp EFXOVER_
	.section .fx6,"ax"
	.global PX_TO_PTRN_POS
PX_TO_PTRN_POS:	jp PX_TO_PTRN_POS_
	.section .fx7,"ax"
	.global PUT_FRAME
PUT_FRAME:	jp PUT_FRAME_
	.section .fx8,"ax"
	.global GET_BKGRND
GET_BKGRND:	jp GET_BKGRND_
	.section .fx9,"ax"
	.global CALC_OFFSET
CALC_OFFSET:	jp CALC_OFFSET_
	.section .fx10,"ax"
	.global PM2
PM2:	jp PUT_MOBILE_PM2_

	.text
reset_main:
	di
	ld sp,STACK
	ld a,(CARTRIDGE)
	cp 0x55
	jp nz,boot_screen
	ld a,(CARTRIDGE+1)
	cp 0xAA
	jp nz,boot_screen
	ld hl,(START_GAME)	/* a 55 AA cartridge: A = $AA, F from CP, HL = START_GAME, nothing else touched */
	jp (hl)

	.include "vdp.S"
	.include "ctrl.S"
	.include "timer.S"
	.include "snd.S"
	.include "gfx.S"
	.include "util.S"
	.include "obj.S"
	.include "pascal.S"
	.include "mobile.S"
	.include "boot.S"
	.include "boot_data.inc"

	.section .ctab,"ax"
	slot PLAY_SONGS
	slot ACTIVATEP
	slot PUTOBJP
	slot REFLECT_VERTICAL
	slot REFLECT_HORIZONTAL
	slot ROTATE_90
	slot ENLARGE
	slot CONTROLLER_SCAN
	slot DECODER
	slot GAME_OPT
	slot LOAD_ASCII
	slot FILL_VRAM
	slot MODE_1
	slot UPDATE_SPINNER
	slot INIT_TABLEP
	slot GET_VRAMP
	slot PUT_VRAMP
	slot INIT_SPR_ORDERP
	slot WR_SPR_NM_TBLP
	slot INIT_TIMERP
	slot FREE_SIGNALP
	slot REQUEST_SIGNALP
	slot TEST_SIGNALP
	slot WRITE_REGISTERP
	slot WRITE_VRAMP
	slot READ_VRAMP
	slot INIT_WRITERP
	slot SOUND_INITP
	slot PLAY_ITP
	slot INIT_TABLE
	slot GET_VRAM
	slot PUT_VRAM
	slot INIT_SPR_ORDER
	slot WR_SPR_NM_TBL
	slot INIT_TIMER
	slot FREE_SIGNAL
	slot REQUEST_SIGNAL
	slot TEST_SIGNAL
	slot TIME_MGR
	slot TURN_OFF_SOUND
	slot WRITE_REGISTER
	slot READ_REGISTER
	slot WRITE_VRAM
	slot READ_VRAM
	slot INIT_WRITER
	slot WRITER
	slot POLLER
	slot SOUND_INIT
	slot PLAY_IT
	slot SOUND_MAN
	slot ACTIVATE
	slot PUTOBJ
	slot RAND_GEN
