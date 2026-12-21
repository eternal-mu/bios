/* SPDX-License-Identifier: MPL-2.0
 *
 * reliabios-neogeo-card-test: a Neo Geo (MVS and AES) test cartridge for the BIOS call and hand-off checks.
 * Written from the public Neo Geo development wiki alone (68k program header, vector table, BIOS calls, BIOS RAM locations,
 * USER subroutine). It contains no BIOS data, logo or text; the 122-byte block at `$182` is this cart's own (a return-zero routine and padding) whose
 * rotate-and-add sum is the value the reliaBIOS Neo Geo BIOS checks, so the cart boots on that BIOS only (README.md).
 *
 * What it does: the BIOS hands control to the USER subroutine. On the first entry it records the handoff state (registers, SR, SP) in a
 * result block in work RAM. When the USER request equals the case's `run_at_request` it runs ONE case taken from a case block that a host
 * patches into the P ROM at CASE: it presets some RAM, loads every register, calls a BIOS address (from the main context, or from the
 * vblank handler), and stores the registers, SR and SP after the call. Then it jumps to SYSTEM_RETURN like any game. The vblank handler is
 * the usual one: BIOS SYSTEM_INT1 while the BIOS owns the interrupt, the game path (ack, watchdog, SYSTEM_IO) once it is ours.
 * README.md has the byte layout of the case block and the result block.
 */
	.equ SYSTEM_INT1,    0xC00438
	.equ SYSTEM_RETURN,  0xC00444
	.equ SYSTEM_IO,      0xC0044A
	.equ REG_IRQACK,     0x3C000C
	.equ REG_WATCHDOG,   0x300001
	.equ BIOS_SYSTEM_MODE,  0x10FD80
	.equ BIOS_USER_REQUEST, 0x10FDAE

	.equ MARK,      0xCFFFFE        /* write-only marker port inside the BIOS ROM window: 0x10 handoff, 1 call start, 2 call end */
	.equ CASE,      0x00F000        /* case block in the P ROM (patched by a host) */
	.equ RB,        0x100000        /* result block in work RAM */
	.equ R_MAGIC,   RB+0            /* "NGRB" once the first USER entry ran */
	.equ R_PHASE,   RB+4            /* word: 0 none, 1 case started, 2 case done */
	.equ R_CASERUN, RB+6            /* word: how many cases ran */
	.equ R_HN,      RB+8            /* word: USER request history length */
	.equ R_HIST,    RB+0x200        /* 64 bytes: USER request history (request codes), then 64 words of R_FRAMES low words */
	.equ R_HFR,     RB+0x240
	.equ R_SRUSER,  RB+0x12         /* word: SR at the first USER entry */
	.equ R_FRAMES,  RB+0x14         /* long: vblanks seen by the game path of the cart's handler */
	.equ R_SPUSER,  RB+0x18         /* long: SP at the first USER entry */
	.equ R_ARMV,    RB+0x1C         /* word: run the case in the vblank handler */
	.equ R_COIN,    RB+0x1E         /* word: COIN_SOUND calls */
	.equ R_START,   RB+0x20         /* word: PLAYER_START calls */
	.equ R_DEMOEND, RB+0x22         /* word: DEMO_END calls */
	.equ R_PASS,    RB+0x24         /* long: "RBOK" once the BIOS has reached the game's normal USER requests (the CI pass marker) */
	.equ R_REGS0,   RB+0x40         /* 15 longs d0-d7,a0-a6 at the first USER entry */
	.equ R_SPBEF,   RB+0x80         /* long: SP just before the call */
	.equ R_SPAFT,   RB+0x84         /* long: SP just after the call */
	.equ R_OUTSR,   RB+0x88         /* word: SR just after the call */
	.equ R_OUT,     RB+0x100        /* 15 longs d0-d7,a0-a6 just after the call */

	.text
	.org 0
	.long 0x0010F300, 0x00C00402, 0x00C00408, 0x00C0040E
	.long 0x00C0040E, trap_rte, trap_rte, trap_rte
	.long 0x00C0041A, 0x00C00420, trap_rte, trap_rte
	.long 0x00C00426, 0x00C00426, 0x00C00426, 0x00C0042C
	.long 0x00C00426, 0x00C00426, 0x00C00426, 0x00C00426
	.long 0x00C00426, 0x00C00426, 0x00C00426, 0x00C00426
	.long 0x00C00432, vblank, irq2, 0x00C00426
	.long 0x00C00426, 0x00C00426, 0x00C00426, 0x00C00426
	.long trap_rte, trap_rte, trap_rte, trap_rte
	.long trap_rte, trap_rte, 0xFFFFFFFF, 0xFFFFFFFF
	.org 0x100
	.ascii "NEO-GEO"
	.byte 0
	.word 0x0999                    /* NGH, BCD */
	.long 0x00010000                /* P ROM size */
	.long 0x0010E000                /* backup RAM block pointer */
	.word 0x0100                    /* backup RAM block size */
	.byte 0x02                      /* eye-catcher flag: 0 system, 1 game, 2 none (patched by a host) */
	.byte 0x00                      /* eye-catcher sprite bank */
	.long jp_dips, us_dips, eu_dips
	.org 0x122
	jmp user_entry
	jmp player_start
	jmp demo_end
	jmp coin_sound
	.org 0x182
	.long security
security:
	.word 0x7000, 0x4E75, 0x7265, 0x6C69, 0x6142, 0x494F, 0x5320, 0x7465
	.word 0x7374, 0x2063, 0x6172, 0x743A, 0x206F, 0x776E, 0x2068, 0x6561
	.word 0x6465, 0x7220, 0x626C, 0x6F63, 0x0314, 0x0315, 0x0316, 0x0317
	.word 0x0318, 0x0319, 0x031A, 0x031B, 0x031C, 0x031D, 0x031E, 0x031F
	.word 0x0320, 0x0321, 0x0322, 0x0323, 0x0324, 0x0325, 0x0326, 0x0327
	.word 0x0328, 0x0329, 0x032A, 0x032B, 0x032C, 0x032D, 0x032E, 0x032F
	.word 0x0330, 0x0331, 0x2BE0, 0x0333, 0x0334, 0x0335, 0x0336, 0x0337
	.word 0x0338, 0x0339, 0x033A, 0x033B, 0xE0C6

	.org 0x300
trap_rte:
	rte
irq2:
	move.w #2,REG_IRQACK
	rte

vblank:
	btst #7,BIOS_SYSTEM_MODE
	bne.s 1f
	jmp SYSTEM_INT1
1:	movem.l %d0-%d7/%a0-%a6,-(%sp)
	move.w #4,REG_IRQACK
	addq.l #1,R_FRAMES
	move.b %d0,REG_WATCHDOG
	tst.w R_ARMV
	beq.s 2f
	clr.w R_ARMV
	bsr run_case
2:	jsr SYSTEM_IO
	movem.l (%sp)+,%d0-%d7/%a0-%a6
	rte

player_start:
	addq.w #1,R_START
	rts
demo_end:
	addq.w #1,R_DEMOEND
	rts
coin_sound:
	addq.w #1,R_COIN
	rts

user_entry:
	/* the handoff state, once */
	cmp.l #0x4E475242,R_MAGIC
	beq.s 1f
	movem.l %d0-%d7/%a0-%a6,R_REGS0
	move.w %sr,%d1
	move.l %sp,%d2
	move.w #0x10,MARK
	lea RB,%a0
	moveq #0,%d0
	move.w #15,%d3
7:	move.l %d0,(%a0)+
	dbf %d3,7b
	lea RB+0x80,%a0
	move.w #239,%d3
8:	move.l %d0,(%a0)+
	dbf %d3,8b
	move.w %d1,R_SRUSER
	move.l %d2,R_SPUSER
	move.l #0x4E475242,R_MAGIC
1:	moveq #0,%d0
	move.b BIOS_USER_REQUEST,%d0
	move.w R_HN,%d1
	cmp.w #64,%d1
	bcc.s 2f
	lea R_HIST,%a0
	tst.w %d1                       /* record a request only when it differs from the previous one */
	beq.s 10f
	cmp.b -1(%a0,%d1.w),%d0
	beq.s 2f
10:	move.b %d0,0(%a0,%d1.w)
	lea R_HFR,%a0
	add.w %d1,%d1
	move.w R_FRAMES+2,0(%a0,%d1.w)
	addq.w #1,R_HN
2:	tst.b %d0
	bne.s 3f
	/* request 0: clear the game's backup RAM block */
	lea 0x10E000,%a0
	move.w #63,%d1
	moveq #0,%d2
4:	move.l %d2,(%a0)+
	dbf %d1,4b
3:	cmp.l #0x43415345,CASE          /* "CASE" */
	bne.s 5f
	move.w CASE+10,%d1
	cmp.b %d1,%d0
	bne.s 5f
	tst.w R_CASERUN
	bne.s 5f
	tst.w CASE+8
	bne.s 6f
	bsr run_case
	bra.s 5f
6:	move.w #1,R_ARMV
	move.w #1,R_CASERUN             /* claimed; the vblank handler runs it */
5:	moveq #0,%d0
	move.b BIOS_USER_REQUEST,%d0
	cmp.b #2,%d0
	bcs.s 9f
	move.w #0x2000,%sr              /* let interrupts in for about a frame, as a game's attract loop does */
	move.w #9999,%d1
8:	move.b %d0,REG_WATCHDOG
	dbf %d1,8b
	move.w #0x2700,%sr
	move.l #0x52424F4B,R_PASS       /* "RBOK": the boot reached request 2 or later with the game's vblank handler running */
9:	move.b %d0,REG_WATCHDOG
	jmp SYSTEM_RETURN

run_case:
	move.w #1,MARK
	move.w #1,R_PHASE
	lea CASE,%a6
	move.w 76(%a6),%d7
	lea 78(%a6),%a5
1:	tst.w %d7
	beq.s 4f
	movea.l (%a5)+,%a4
	move.w (%a5)+,%d6
	beq.s 3f
	subq.w #1,%d6
2:	move.b (%a5)+,(%a4)+
	dbf %d6,2b
3:	move.l %a5,%d6
	addq.l #1,%d6
	and.l #-2,%d6
	movea.l %d6,%a5
	subq.w #1,%d7
	bra.s 1b
4:	move.l %sp,R_SPBEF
	move.l 4(%a6),%d0
	beq.s 5f
	pea ret_here
	move.l %d0,-(%sp)
	movem.l 12(%a6),%d0-%d7/%a0-%a5
	movea.l 68(%a6),%a6
	rts
ret_here:
	movem.l %d0-%d7/%a0-%a6,R_OUT
	move.w %sr,R_OUTSR
	move.l %sp,R_SPAFT
5:	move.w #2,MARK
	addq.w #1,R_CASERUN
	move.w #2,R_PHASE
	rts

	.org 0x800
jp_dips:
us_dips:
eu_dips:
	.ascii "RELIABIOS TEST  "
	.byte 0xFF,0xFF,0xFF,0xFF,0xFF,0xFF
	.byte 0x24,0x02,0,0,0,0,0,0,0,0
	.ascii "LIVES       "
	.ascii "1           "
	.ascii "2           "
	.ascii "3           "
	.ascii "4           "
	.ascii "HOW TO PLAY "
	.ascii "WITH        "
	.ascii "WITHOUT     "

	.org 0xF000
	.long 0                          /* case block: all zero = no case */
