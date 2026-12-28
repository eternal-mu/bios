; SPDX-License-Identifier: MPL-2.0
; The boot jingle on the TIA, NTSC only (branding/jingles/converge.json as a write stream, jingle_data.inc, generated at build time): the falling line on
; channel 0, the climbing line on channel 1; the chip has no third voice for the late A or the noise. show calls JingleTick in place of its vwait at the top
; of every frame: it writes that frame's registers and goes on to the wait, so nothing it takes moves what follows. No RAM: the frame's writes are found by
; their marker ($80 | frame; registers and values are all below $80). The last frame of the stream leaves every sound register at zero.
; Timing: vwait polls in loops of 6 cycles, so which cycle it sees the blank on depends on when it was entered, and that carries on to the hand-off. Every
; way through JingleTick therefore costs a multiple of 6 cycles (its final JMP counted, the JSR was there before): each pass of either loop is a multiple of
; 6 and the padding makes up the rest. Nothing here may cross a page: the segment starts one and the data starts the next. test_jingle.py measures it.
        .export JingleTick, vwait
        .segment "JINGLE"
        .include "jingle_data.inc"      ; JingleData, on a page of its own

JingleTick:                             ; FRAME = the frame about to be drawn
        ldx #$00
@find:  lda JingleData,x                ; 18 cycles a byte
        inx
        cmp #$FF
        beq @none
        eor #$80
        cmp FRAME
        bne @find
@write: ldy JingleData,x                ; (register, value) pairs, up to the next marker: 24 cycles a pair
        bmi @done
        lda JingleData+1,x
        sta a:$0000,y
        inx
        inx
        nop
        bne @write
@done:  bit FRAME                       ; 3 + 2 + 2: the rest of the way through a frame with writes
        nop
        nop
        jmp vwait
@none:  nop                             ; the same for a frame without
        jmp vwait
