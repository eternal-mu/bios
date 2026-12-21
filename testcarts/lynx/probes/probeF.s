; SPDX-License-Identifier: MPL-2.0
; Probe F, RAM scan: for every 8th page from $08 to $F8, count the bytes that are not zero and store the count (256 reads as 0) at $1200 + page, then spin.
; It shows what the boot ROM left in RAM outside the loader without copying a byte of it. Uses zero page $F0-$F2 as scratch.
        .setcpu "65C02"
        ldx #$08
page:   stz $F0
        stz $F2
        stx $F1
        ldy #0
loop:   lda ($F0),y
        beq zero
        inc $F2
zero:   iny
        bne loop
        lda $F2
        sta $1200,x
        txa
        clc
        adc #8
        tax
        cpx #$F8
        bcc page
spin:   jmp spin
