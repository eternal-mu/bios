; SPDX-License-Identifier: MPL-2.0
; Probe H, ROM entry points: the two routines a cart's loader may call in the boot ROM.
;   $FE00  seek: A = 512-byte page of the cart; returns by RTS.
;   $FE4A  frame loader: reads one frame at the cart pointer into ($05); never returns, ends in JMP $0200.
; The loader runs twice. Pass 1 (entry flag $1280 = 0) records the hand-off registers, calls $FE00 twice with different inputs (flags,
; X, Y, decimal mode), records A X Y P S and the Mikey IODAT after each, reads four bytes after each seek, then seeks page 2 and
; jumps to $FE4A with the destination ($05/$06) $1300. The frame there ends in a zero byte, so the ROM jumps to $0200 again.
; Pass 2 records the registers and ($05/$06) it was entered with, reads six bytes (where the cart pointer stands) and spins.
; Record layout at $1200 (each register record: A X Y P S IODAT):
;   +00 pass-1 entry   +08 after seek 1 (A=3 X=$33 Y=$77 C=0)   +10 four bytes read after it
;   +18 after seek 2 (A=$FE X=0 Y=$FF V=N=1 D=1)   +20 pass-2 entry   +28 ($05,$06)   +30 six bytes read   +40 four bytes read after seek 2
        .setcpu "65C02"
        .include "lynx.inc"
IODAT   = $FD8B
SCR     = $12F0
FLAG    = $1280

.macro  CAPTURE dest
        sta dest
        stx dest+1
        sty dest+2
        php
        pla
        sta dest+3
        tsx
        stx dest+4
        lda IODAT
        sta dest+5
.endmacro

.macro  READ4 dest
        ldx #0
:       lda RCART0
        sta dest,x
        inx
        cpx #4
        bne :-
.endmacro

        CAPTURE SCR
        lda FLAG
        beq pass1
        jmp pass2
pass1:
        ldx #5
:       lda SCR,x
        sta $1200,x
        dex
        bpl :-
        lda #3
        ldx #$33
        ldy #$77
        clc
        jsr $FE00
        CAPTURE $1208
        READ4 $1210
        clc
        lda #$7F
        adc #$7F                ; A=$FE, V=1, N=1, C=0
        ldx #0
        ldy #$FF
        sed
        jsr $FE00               ; A=$FE: page 254
        CAPTURE $1218
        cld
        READ4 $1240
        lda #2
        jsr $FE00               ; the frame to load starts page 2
        lda #0
        sta $02                 ; the frame loader's scratch is assumed zero
        sta $0C
        sta $10
        sta $05
        lda #$13
        sta $06
        lda #1
        sta FLAG
        ldx #$FF
        ldy #2
        lda #8
        jmp $FE4A
pass2:  ldx #5
:       lda SCR,x
        sta $1220,x
        dex
        bpl :-
        lda $05
        sta $1228
        lda $06
        sta $1229
        ldx #0
:       lda RCART0
        sta $1230,x
        inx
        cpx #6
        bne :-
spin:   jmp spin
