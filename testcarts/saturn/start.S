! SPDX-License-Identifier: MPL-2.0
! First-read program entry: a branch, two fields the builder fills (length and word sum, so the program can tell whether the BIOS loaded the
! whole file), then the C start. Interrupts stay masked for the whole run.
    .include "layout.inc"
    .section .start, "ax"
    .align 2
    bra     start
    nop
    .long   0                           ! +4 length of the program in bytes (patched)
    .long   0                           ! +8 sum of its 32-bit big-endian words, this field counted as zero (patched)
start:
    mov.l   .Lsr,r0
    ldc     r0,sr                       ! mask every maskable interrupt
    mov.l   .Lstk,r15
    mov.l   .Lmain,r0
    jsr     @r0
    nop
1:  bra     1b
    nop
    .align 2
.Lsr:   .long 0x000000F0
.Lstk:  .long MASTER_STACK
.Lmain: .long main
