/* SPDX-License-Identifier: MPL-2.0
 *
 * reliaBIOS for the Sega Saturn: one 512 KiB image at address 0 of the master SH-2. This file holds what has to be assembly (the vector
 * table, both CPUs' reset paths, the SCU interrupt routine, the hand-off) and includes the C layer (bios.c, compiled by build.sh).
 * Assembled for the SH-2, big-endian.
 */
	.equ	BOOT_STACK, 0x06002000       /* the default master stack */
	.equ	PLAYER_STACK, 0x06002000
	.equ	VEC_SLAVE, 0x06000400
	.equ	SLAVE_ENTRY, 0x06000250      /* the master's vector 0x94: SYS_SETSINT(0x94, entry) before SSHON */
	.equ	SLAVE_SP_WORD, 0x06000984
	.equ	SCU_FUNCS, 0x06000900
	.equ	SCU_EXTRA, 0x06000980
	.equ	MASK_WORD, 0x06000348
	.equ	PRI_TABLE, 0x06000A80
	.equ	SCU_IMS, 0x25FE00A0

/* ---- the table at address 0: power-on PC and SP, manual-reset PC and SP, then one word per vector ---- */
	.section .vectors,"a"
	.global	power_on_vectors
power_on_vectors:
	.long	reset, BOOT_STACK           /* vector 0, 1: power-on reset PC, SP */
	.long	reset, BOOT_STACK           /* vector 2, 3: manual reset PC, SP */
	.long	loop_forever                /* 4: general illegal instruction */
	.long	do_nothing
	.long	loop_forever                /* 6: slot illegal instruction */
	.long	do_nothing, do_nothing
	.long	loop_forever                /* 9: CPU address error */
	.long	do_nothing
	.long	nmi_entry                   /* 11: NMI (the reset button) */
	.rept	(0x200 - 48) / 4
	.long	do_nothing
	.endr
	/* 0x200, the place of vector 0x80 (TRAPA #0x80 with VBR still 0, which nothing issues). The SH-2 takes its first PC from vector 0,
	 * but one emulator core starts the slave here instead: reset sorts master from slave by itself, so a branch there serves both. */
	bra	power_on_vectors + 0x400    /* reset, the first thing after the table (bios.ld); it sits in another section, so by offset */
	nop
	.rept	(0x400 - 0x204) / 4
	.long	do_nothing
	.endr

	.text
	.align	2
	.global	reset
reset:
	mov.l	.Lsr_masked,r0
	ldc	r0,sr
	mov.l	.Lbcr1,r1                   /* BCR1 bit 15 tells the two SH-2s apart */
	mov.l	@r1,r0
	mov.l	.Lslave_bit,r1
	tst	r1,r0
	bt	master
	bra	slave
	nop

/* The master: cache, bus controller and SDRAM before the first use of work RAM, then the on-chip registers, then
 * zero over the system area (no stack yet: nothing here calls); bios.c zeroes the rest once the picture is up. */
master:
	mov.l	.Lccr,r1
	mov	#0x11,r0
	mov.b	r0,@r1
	mov.l	.Lbsc_master,r4
	mov	#7,r5
	bsr	write_bsc
	nop
	mov.l	.Lsdram_mode,r1
	mov	#0,r0
	mov.w	r0,@r1
	mov.l	.Lbsc_refresh,r4
	mov	#2,r5
	bsr	write_bsc
	nop
	mov.l	.Lrsel,r1
	mov	#1,r0
	mov.l	r0,@r1
	mov.l	.Lonchip_master,r4
	bsr	write_onchip
	nop
	mov.l	.Ldma_vectors,r4
	mov	#3,r5
	bsr	write_bsc
	nop
	mov.l	.Lhigh_ram,r4
	mov.w	.Lsystem_blocks,r5
	bsr	clear_blocks
	nop
	mov.l	.Lboot_sp,r15
	mov.l	.Lmain,r0
	jsr	@r0
	mov	#0,r4                       /* cold start */
	bra	loop_forever
	nop

/* Zero over r5 blocks of 16 bytes from r4 (cache-through). Called from assembly and from C. */
	.global	clear_blocks
clear_blocks:
	mov	#0,r0
1:	mov.l	r0,@r4
	mov.l	r0,@(4,r4)
	mov.l	r0,@(8,r4)
	mov.l	r0,@(12,r4)
	add	#16,r4
	dt	r5
	bf	1b
	rts
	nop
.Lsystem_blocks: .word 0x0200

/* r4 -> pairs of (address, value), r5 = their number; bus controller registers take 32-bit writes with 0xA55A above. Called from assembly
 * and from C, as is write_onchip. */
	.global	write_bsc, write_onchip
write_bsc:
2:	mov.l	@r4+,r1
	mov.l	@r4+,r0
	mov.l	r0,@r1
	dt	r5
	bf	2b
	rts
	nop

/* r4 -> pairs of (address, 16-bit value in a longword), ended by address 0; then TIER. */
write_onchip:
3:	mov.l	@r4+,r1
	tst	r1,r1
	bt	4f
	mov.l	@r4+,r0
	bra	3b
	mov.w	r0,@r1
4:	mov.l	.Ltier,r1
	mov	#0x81,r0
	rts
	mov.b	r0,@r1

	.global	nmi_entry
nmi_entry:
	mov.l	r0,@-r15
	mov.l	r1,@-r15
	mov.l	.Lclock_busy,r1
	mov.l	@r1,r0
	tst	r0,r0
	bt	5f
	mov	#2,r0                       /* the clock change's NMI: note it and go back */
	mov.l	r0,@r1
	mov.l	@r15+,r1
	mov.l	@r15+,r0
	rte
	nop
5:	mov.l	.Lsr_masked,r0              /* the reset button */
	ldc	r0,sr
	mov.l	.Lboot_sp,r15
	mov	#0,r0
	ldc	r0,vbr
	mov.l	.Lccr,r1
	mov	#0x11,r0
	mov.b	r0,@r1
	mov.l	.Lonchip_master,r4
	bsr	write_onchip
	nop
	mov.l	.Lmain,r0
	jsr	@r0
	mov	#1,r4
	bra	loop_forever
	nop

/* The slave, started by SSHON: cache, bus controller and on-chip registers before its stack is used, then its own vector table
 * and stack, every register 0, and the entry the program stored. */
slave:
	mov.l	.Lccr,r1
	mov	#0x11,r0
	mov.b	r0,@r1
	mov.l	.Lbsc_slave,r4
	mov	#4,r5
	bsr	write_bsc
	nop
	mov.l	.Lonchip_slave,r4
	bsr	write_onchip
	nop
	mov.l	.Ldma_vectors,r4
	mov	#2,r5
	bsr	write_bsc
	nop
	mov.l	.Lvec_slave,r0
	ldc	r0,vbr
	mov.l	.Lslave_sp,r1
	mov.l	@r1,r15
	mov.l	.Lslave_entry,r1
	mov.l	@r1,r0
	mov.l	r0,@-r15
	mov	#0,r0
	mov	r0,r1
	mov	r0,r2
	mov	r0,r3
	mov	r0,r4
	mov	r0,r5
	mov	r0,r6
	mov	r0,r7
	mov	r0,r8
	mov	r0,r9
	mov	r0,r10
	mov	r0,r11
	mov	r0,r12
	mov	r0,r13
	mov	r0,r14
	ldc	r0,gbr
	ldc	r0,sr
	lds	r0,pr
	mov.l	@r15+,r0
	jmp	@r0
	mov	#0,r0

	.align	2
.Lsr_masked:	.long 0x000000F0
.Lbcr1:		.long 0xFFFFFFE0
.Lslave_bit:	.long 0x00008000
.Lboot_sp:	.long BOOT_STACK
.Lmain:		.long bios_main
.Lslave_sp:	.long SLAVE_SP_WORD
.Lvec_slave:	.long VEC_SLAVE
.Lccr:		.long 0xFFFFFE92
.Ltier:		.long 0xFFFFFE10
.Lslave_entry:	.long SLAVE_ENTRY
.Lbsc_master:	.long bsc_master
.Lbsc_refresh:	.long bsc_refresh
.Lbsc_slave:	.long bsc_slave
.Lsdram_mode:	.long 0xFFFF8888
.Lrsel:		.long 0x25FE00C4
.Lonchip_master: .long onchip_master
.Lonchip_slave:	.long onchip_slave
.Ldma_vectors:	.long dma_vectors
.Lhigh_ram:	.long 0x26000000
.Lclock_busy:	.long 0x06000988

/* Three longwords at fixed addresses (pins.toml): a disc's licence object calls through them when a program runs it again, and a
 * routine that only returns is enough. What is above must end before 0x5E4, or the assembler refuses the .org; .text starts at 0x400. */
	.org	0x5E4 - 0x400
	.global	rom_call_5e4, rom_call_5e8, rom_call_5ec
rom_call_5e4:	.long return_only
rom_call_5e8:	.long return_only
rom_call_5ec:	.long return_only

/* bsc_master is read as 7 entries: the first four registers, then refresh follows the SDRAM mode set. */
bsc_master:
	.long	0xFFFFFFE0, 0xA55A03F1      /* BCR1 */
	.long	0xFFFFFFE4, 0xA55A00FC      /* BCR2 */
	.long	0xFFFFFFE8, 0xA55A5555      /* WCR */
	.long	0xFFFFFFEC, 0xA55A0078      /* MCR */
bsc_refresh:
	.long	0xFFFFFFF0, 0xA55A0008      /* RTCSR */
	.long	0xFFFFFFF8, 0xA55A0036      /* RTCOR */
bsc_slave:
	.long	0xFFFFFFE0, 0xA55A03F1
	.long	0xFFFFFFE4, 0xA55A00FC
	.long	0xFFFFFFE8, 0xA55A5555
	.long	0xFFFFFFEC, 0xA55A0070

/* IPRB, IPRA, the vector registers; the master also VCRDIV (32-bit, written as two words) and ICR, the slave ICR 0. */
	.macro	onchip_common
	.long	0xFFFFFE60, 0x0F00          /* IPRB */
	.long	0xFFFFFEE2, 0x0000          /* IPRA */
	.long	0xFFFFFE62, 0x6061          /* VCRA */
	.long	0xFFFFFE64, 0x6263          /* VCRB */
	.long	0xFFFFFE66, 0x6465          /* VCRC */
	.long	0xFFFFFE68, 0x6600          /* VCRD */
	.long	0xFFFFFEE4, 0x6869          /* VCRWDT */
	.endm
/* The DMA and divider vector registers take 32-bit writes: written with write_bsc. */
	.global	dma_vectors, onchip_master
dma_vectors:
	.long	0xFFFFFFA0, 0x0000006D      /* VCRDMA0 */
	.long	0xFFFFFFA8, 0x0000006C      /* VCRDMA1 */
	.long	0xFFFFFF0C, 0x0000006E      /* VCRDIV, the master alone */
onchip_master:
	onchip_common
	.long	0xFFFFFEE0, 0x0001          /* ICR: the SCU supplies the vector numbers */
	.long	0
onchip_slave:
	onchip_common
	.long	0xFFFFFEE0, 0x0000
	.long	0

	.global	do_nothing
do_nothing:
	rte
	nop

	.global	return_only
return_only:
	rts
	nop

	.global	loop_forever
loop_forever:
	bra	loop_forever
	nop

/* ---- the hand-off: r4 = the entry, r5 = the program's stack. Every register 0, SR 0. The frame rte takes is built in the
 * system area (the BIOS's own stack), so nothing is written below the program's stack. */
	.align	2
	.global	enter_program
enter_program:
	mov.l	.Lframe,r15
	mov.l	r4,@r15                     /* PC */
	mov	#0,r0
	mov.l	r0,@(4,r15)                 /* SR */
	mov.l	r5,@(8,r15)                 /* r15 */
	mov.l	.Lvec_master,r1
	ldc	r1,vbr
	ldc	r0,gbr
	lds	r0,pr
	lds	r0,mach
	lds	r0,macl
	mov	r0,r1
	mov	r0,r2
	mov	r0,r3
	mov	r0,r4
	mov	r0,r5
	mov	r0,r6
	mov	r0,r7
	mov	r0,r8
	mov	r0,r9
	mov	r0,r10
	mov	r0,r11
	mov	r0,r12
	mov	r0,r13
	mov	r0,r14
	rte
	mov.l	@r15,r15
	.align	2
.Lframe:	.long 0x06001F00
.Lvec_master:	.long 0x06000000

	.global	restart_screen
restart_screen:
	mov.l	.Lplayer_sp,r15
	mov.l	.Lplayer,r0
	jsr	@r0
	nop
	bra	loop_forever
	nop
	.align	2
.Lplayer_sp:	.long PLAYER_STACK
.Lplayer:	.long player_main

/* ---- the SCU interrupt routine: one 8-byte stub per vector 0x40-0x5F, then the common part ---- */
	.align	3
	.global	scu_stubs
scu_stubs:
	.set	n, 0
	.rept	32
	mov.l	r0,@-r15
	mov.l	r1,@-r15
	bra	scu_common
	mov	#n,r1
	.set	n, n + 1
	.endr

/* r1 = vector - 0x40. Saves what a C function may change, masks by the priority table, calls, restores. */
scu_common:
	mov.l	r2,@-r15
	mov.l	r3,@-r15
	mov.l	r4,@-r15
	mov.l	r5,@-r15
	mov.l	r6,@-r15
	mov.l	r7,@-r15
	sts.l	pr,@-r15
	sts.l	mach,@-r15
	sts.l	macl,@-r15
	stc.l	gbr,@-r15
	shll2	r1                          /* table offset */
	mov.l	.Lextra,r2
	mov.l	@r2,r3
	mov.l	r3,@-r15                    /* the extra mask to restore */
	mov.l	.Lpri,r4
	mov	r1,r0
	mov.l	@(r0,r4),r5                 /* SR in bits 16-23, mask in bits 0-15 */
	extu.w	r5,r6
	or	r6,r3
	mov.l	r3,@r2
	mov.l	.Lmask,r4
	mov.l	@r4,r4
	or	r4,r3
	mov.l	.Lims,r4
	mov.l	r3,@r4
	mov.l	.Lfuncs,r4
	mov.l	@(r0,r4),r6
	swap.w	r5,r0
	and	#0xF0,r0
	ldc	r0,sr                       /* higher levels may now interrupt */
	jsr	@r6
	nop
	mov.l	.Lsr_block,r0
	ldc	r0,sr
	mov.l	@r15+,r3
	mov.l	.Lextra,r2
	mov.l	r3,@r2
	mov.l	.Lmask,r4
	mov.l	@r4,r4
	or	r4,r3
	mov.l	.Lims,r4
	mov.l	r3,@r4
	ldc.l	@r15+,gbr
	lds.l	@r15+,macl
	lds.l	@r15+,mach
	lds.l	@r15+,pr
	mov.l	@r15+,r7
	mov.l	@r15+,r6
	mov.l	@r15+,r5
	mov.l	@r15+,r4
	mov.l	@r15+,r3
	mov.l	@r15+,r2
	mov.l	@r15+,r1
	mov.l	@r15+,r0
	rte
	nop
	.align	2
.Lextra:	.long SCU_EXTRA
.Lpri:		.long PRI_TABLE
.Lmask:		.long MASK_WORD
.Lims:		.long SCU_IMS
.Lfuncs:	.long SCU_FUNCS
.Lsr_block:	.long 0x000000F0

/* ---- the C layer ---- */
	.include "bios_c.s"
