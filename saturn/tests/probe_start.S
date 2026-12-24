! SPDX-License-Identifier: MPL-2.0
! The head of a C probe loaded as the test disc's first-read program: build_disc.py writes the length and word sum at +4.
    .section .start, "ax"
    .align 2
    .global start
start:
    bra     begin
    nop
    .long   0, 0
begin:
    mov.l   .Lmain,r0
    jsr     @r0
    nop
1:  bra     1b
    nop
    .align 2
.Lmain: .long probe_main
