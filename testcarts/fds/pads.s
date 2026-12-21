; SPDX-License-Identifier: MPL-2.0
; FDS test disk "pads": every pad and keyboard read routine of the BIOS under scripted input. The script presses buttons by the frame (cases.PAD_SCRIPT,
; repeating in windows of PAD_WINDOW frames, counted from the frame the disk shows stage 1); the disk calls one routine per frame and folds what it returns
; ($F1-$F8, $00, $01, A) into a Fletcher digest per routine, keeping the last frame's raw $F5-$F8. One record per routine (records.py kind "pads").
; ReadKeyboard runs with no keyboard attached: A is expected to be 0.
        .include "common.inc"

frame   = $40           ; set by the NMI handler
win     = $41           ; frames left in this window
var     = $42           ; routine index
dg1     = $43
dg2     = $44
tvec    = $45           ; 2

        .segment "CODE"

reset:  sei
        cld
        ldx #$FF
        txs
        jsr begin
        lda #0
        sta PPUMASK
        sta var
        sta $FB                 ; the latch mirror the routines read
        lda #$80                ; NMIs on: selector $C0 sends them to `nmi` (the bypass installed it)
        sta PPUCTRL
        sta $FF
@var:   lda var
        sta RES+4
        asl a
        tax
        lda addrs,x
        sta tramp+1
        lda addrs+1,x
        sta tramp+2
        lda #<tramp
        sta tvec
        lda #>tramp
        sta tvec+1
        lda #0
        sta dg1
        sta dg2
        lda #PAD_WINDOW
        sta win
@frame: lda #0
        sta frame
@wait:  lda frame
        beq @wait
        jsr dispatch
        sta r_a
        sta pl+8                ; A of the last call
        ldx #0
@fold:  lda $F1,x               ; $F1-$F8 then $00 and $01
        jsr fold
        inx
        cpx #8
        bne @fold
        lda $00
        jsr fold
        lda $01
        jsr fold
        lda r_a
        jsr fold
        dec win
        beq @done
        jmp @frame
@done:
        lda dg1
        sta pl+0
        lda dg2
        sta pl+1
        lda $F5
        sta pl+2
        lda $F6
        sta pl+3
        lda $F7
        sta pl+4
        lda $F8
        sta pl+5
        lda $00
        sta pl+6
        lda $01
        sta pl+7
        lda #PAD_WINDOW
        sta pl+9
        lda var
        clc
        adc #1
        jsr put_record
        inc var
        lda var
        cmp #8
        beq @end
        jmp @var
@end:
        lda #0
        sta PPUCTRL
        cli
        jmp finish

fold:   clc                     ; Fletcher step into dg1, dg2
        adc dg1
        sta dg1
        clc
        adc dg2
        sta dg2
        rts

dispatch:
        jmp (tvec)
tramp:  jsr $0000
        rts

addrs:  PAD_ADDRS

nmi:    pha
        lda #1
        sta frame
        inc RES+1
        bne @r
        inc RES+2
@r:     pla
        rti
nmi_other:
        rti
irq:    rti

        .include "boot.inc"
