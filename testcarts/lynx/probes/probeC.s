; SPDX-License-Identifier: MPL-2.0
; Probe C, hardware copy: copy Suzy $FC00-$FCFF to $1200 (skipping RCART0/1, whose reads advance the cart) and Mikey $FD00-$FDFF to $1300,
; then spin. The CPU-visible hardware state at hand-off is then plain RAM. Nothing here reads $FE00-$FFFF.
        .setcpu "65C02"
        .include "lynx.inc"
        ldx #0
suzy:   cpx #<RCART0
        beq next
        cpx #<RCART1
        beq next
        lda $FC00,x
        sta $1200,x
next:   inx
        bne suzy
mikey:  lda $FD00,x
        sta $1300,x
        inx
        bne mikey
spin:   jmp spin
