/* SPDX-License-Identifier: MPL-2.0
 *
 * Open Neo Geo BIOS (68000 side), MVS and AES from one source (-DMVS=1 builds the MVS image).
 * Written from the public Neo Geo development wiki; see README.md.
 *
 * This file: the vector table, the BIOS call table at $C00400, and the includes.
 */
	.include "defs.inc"

/* ---- vector table (ROM offset 0; mirrored at $C00000) ---- */
	.section .vectors,"a"
	.long STACKTOP, 0x00C00402          /* initial SSP, initial PC */
	.long 0x00C00408, 0x00C0040E        /* bus error, address error */
	.long 0x00C0040E, 0x00C00426        /* illegal instruction, divide by zero */
	.long 0x00C00426, 0x00C00426        /* CHK, TRAPV */
	.long 0x00C0041A, 0x00C00420        /* privilege violation, trace */
	.long 0x00C00426, 0x00C00426        /* line A, line F */
	.long 0x00C00426, 0x00C00426, 0x00C00426, 0x00C0042C   /* reserved, uninitialised interrupt */
	.long 0x00C00426, 0x00C00426, 0x00C00426, 0x00C00426
	.long 0x00C00426, 0x00C00426, 0x00C00426, 0x00C00426
	.long 0x00C00432                    /* spurious interrupt */
	.long boot_irq1                     /* level 1: vertical blank (the BIOS's own, until the cartridge's table is swapped in) */
	.long int2_entry                    /* level 2: timer */
	.long 0x00C00426                    /* level 3 */
	.long 0x00C00426, 0x00C00426, 0x00C00426, 0x00C00426   /* levels 4-7 */
	.fill 16, 4, 0x00C00426             /* TRAP #0-#15 */
	.fill 16, 4, 0x00C00426             /* reserved */

/* ---- region word and the BIOS call table ($C00400, six bytes per slot) ---- */
	.section .calltable,"a"
	.word REGION                        /* $C00400: country code of this image (0 Japan, 1 USA, 2 Europe), a build define */
	.macro slot target
	.word 0x4EF9                        /* jmp abs.l */
	.long \target
	.endm
	slot reset                          /* $C00402 reset entry */
	slot err_loop                       /* $C00408 bus error */
	slot err_loop                       /* $C0040E address error / illegal instruction */
	slot err_loop                       /* $C00414 */
	slot err_loop                       /* $C0041A privilege violation */
	slot err_loop                       /* $C00420 trace */
	slot ignore_rte                     /* $C00426 default for interrupts and traps */
	slot ignore_rte                     /* $C0042C uninitialised interrupt */
	slot ignore_rte                     /* $C00432 spurious interrupt */
	slot system_int1                    /* $C00438 */
	slot system_int2                    /* $C0043E */
	slot system_return                  /* $C00444 */
	slot system_io                      /* $C0044A */
	slot credit_check                   /* $C00450 */
	slot credit_down                    /* $C00456 */
	slot read_calendar                  /* $C0045C */
	slot setup_calendar                 /* $C00462 */
	slot card                           /* $C00468 */
	slot card_error                     /* $C0046E */
	slot how_to_play                    /* $C00474 */
	slot just_return                    /* $C0047A checksum then loop forever on some boards; a plain return here */
	slot just_return                    /* $C00480 */
	slot just_return                    /* $C00486 */
	slot just_return                    /* $C0048C */
	slot just_return                    /* $C00492 */
	slot just_return                    /* $C00498 */
	slot just_return                    /* $C0049E */
	slot just_return                    /* $C004A4 */
	slot just_return                    /* $C004AA */
	slot just_return                    /* $C004B0 */
	slot just_return                    /* $C004B6 */
	slot just_return                    /* $C004BC */
	slot fix_clear                      /* $C004C2 */
	slot lsp_1st                        /* $C004C8 */
	slot mess_out                       /* $C004CE */
	slot controller_setup               /* $C004D4 */
	slot just_return                    /* $C004DA CD only */

	.text
	.include "boot.S"
	.include "calls.S"
	.include "sysio.S"
	.include "eyecatch.S"
	.include "jingle.S"
