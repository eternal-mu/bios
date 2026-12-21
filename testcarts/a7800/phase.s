; SPDX-License-Identifier: MPL-2.0
; Atari 7800 test cart "phase": where in the frame the hand-off lands.
; It marks the result block like `handoff` (tag, stage 1), then reads MSTAT in a fixed-length loop and stores the loop count at each of the first eight
; vertical-blank edges: the first count is the time from the cart's first instruction to the next edge, the later ones give the blank and frame lengths.
; The loop is 19 CPU cycles per pass with no edge, so a count of N is about 19 N cycles. Table: lo bytes at $1820-$1827, hi bytes at $1828-$182F, the
; initial MSTAT at $1830; stage 2 when eight edges are in. Defines: PAL=1 sets the header's TV type to PAL.
        .setcpu "6502"
        .include "regs.inc"
ROMSIZE = $4000
        .include "header.inc"

CNTLO   = $40
CNTHI   = $41
PREV    = $42
NEDGE   = $43
TABLO   = RESULT+$20
TABHI   = RESULT+$28
INIT    = RESULT+$30

        .segment "CODE"
start:  sei
        cld
        ldx #$FF
        txs
        ldx #3
tagl:   lda tag,x
        sta RESULT+R_TAG,x
        dex
        bpl tagl
        lda #1
        sta RESULT+R_STAGE
        lda #0
        sta CNTLO
        sta CNTHI
        sta NEDGE
        lda MSTAT
        sta PREV
        sta INIT
loop:   lda MSTAT               ; 4
        tax                     ; 2
        eor PREV                ; 3
        bmi edge                ; 2 (3 taken)
        inc CNTLO               ; 5
        bne loop                ; 3 (2 on the carry)
        inc CNTHI
        jmp loop
edge:   stx PREV
        ldy NEDGE
        lda CNTLO
        sta TABLO,y
        lda CNTHI
        sta TABHI,y
        iny
        sty NEDGE
        cpy #8
        bcc loop
        lda #2
        sta RESULT+R_STAGE
done:   jmp done
nmi:    rti
irq:    rti
tag:    .byte "RBP1"

        .segment "FOOTER"
        .byte $FF, $F7

        .segment "VECTORS"
        .word nmi, start, irq
