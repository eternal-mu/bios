; SPDX-License-Identifier: MPL-2.0
; Probe B, pointer: read 32 bytes with RCART0 (no new address) into $1000, then spin. The bytes after the loader's frames are a counter
; pattern, so $1000 shows where the boot ROM left the cart pointer.
        .setcpu "65C02"
        .include "lynx.inc"
        ldx #0
loop:   lda RCART0
        sta $1000,x
        inx
        cpx #32
        bne loop
spin:   jmp spin
