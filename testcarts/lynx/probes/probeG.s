; SPDX-License-Identifier: MPL-2.0
; Probe G, zero page and stack copy: copy $0000-$00FF to $1200 and $0100-$01FF to $1300, then spin. What the ROM left in the zero page and the stack
; at hand-off is then plain RAM (the two pages at $1200 and $1300). Absolute addressing only, so the copy itself changes neither page; the stack pointer is not touched.
        .setcpu "65C02"
        ldx #0
loop:   lda $0000,x
        sta $1200,x
        lda $0100,x
        sta $1300,x
        inx
        bne loop
spin:   jmp spin
