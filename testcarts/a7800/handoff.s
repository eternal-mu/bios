; SPDX-License-Identifier: MPL-2.0
; Atari 7800 test cart "handoff": the entry probe.
; At its first instruction it records A, X, Y, S, P and every register a cart can read (MSTAT, INPT0-5, the RIOT ports, INTIM, the timer status) into the
; result block at RAM $1800 and writes stage 1. It then runs the startup a cart does for itself (SEI, CLD, the control register,
; MARIA CTRL with DMA off, OFFSET, the stack), builds a display list list of 15 sixteen-line zones (the first raises the NMI), turns DMA on, and counts NMIs and
; vertical-blank edges; stage 2 is written once five of each have been seen. The footer is the public one: $FFF8 = $FF, $FFF9 = $F7 (last 4 KiB signed range), no signature.
; Defines (ca65 -D): PAL=1 sets the header's TV type to PAL (the libretro core then asks for the PAL BIOS).
        .setcpu "6502"
        .include "regs.inc"
ROMSIZE = $4000
        .include "header.inc"

PREV    = $40                   ; page 0: the last vertical-blank state seen by the main loop

        .segment "CODE"
start:
        php                     ; P first: nothing before it may change a flag
        sta RESULT+R_A
        stx RESULT+R_X
        sty RESULT+R_Y
        tsx
        stx RESULT+R_S
        pla
        sta RESULT+R_P
        lda MSTAT
        sta RESULT+R_MSTAT
        ldx #5
sample: lda INPT0,x             ; INPT0..INPT5 into R_INPT0..R_INPT0+5
        sta RESULT+R_INPT0,x
        dex
        bpl sample
        lda SWCHA
        sta RESULT+R_SWCHA
        lda SWCHB
        sta RESULT+R_SWCHB
        lda CTLSWA
        sta RESULT+R_CTLSWA
        lda CTLSWB
        sta RESULT+R_CTLSWB
        lda INTIM
        sta RESULT+R_INTIM
        lda TIMINT
        sta RESULT+R_TIMINT
        ldx #3                  ; the tag: the sampled block is complete (a BIOS's own RAM at $1800 is not a stage byte)
tagl:   lda tag,x
        sta RESULT+R_TAG,x
        dex
        bpl tagl
        lda #1
        sta RESULT+R_STAGE

        sei                     ; the cart's own startup
        cld
        lda #$07
        sta INPTCTRL
        lda #$7F
        sta CTRL
        ldx #0
        stx OFFSET
        stx INPTCTRL
        stx RESULT+R_FRAME
        stx RESULT+R_FRAME+1
        stx RESULT+R_NMI
        stx PREV
        dex
        txs

        ldx #0                  ; the display list list: 15 zones of 16 lines, the first with the DLI flag
        ldy #0
dll:    lda #$0F
        cpx #0
        bne :+
        lda #$0F|DLL_DLI
:       sta DLLBASE,y
        lda #>DLBASE
        sta DLLBASE+1,y
        lda #<DLBASE
        sta DLLBASE+2,y
        iny
        iny
        iny
        inx
        cpx #15
        bne dll
        lda #0                  ; an empty display list: a header whose second byte is zero ends it
        sta DLBASE
        sta DLBASE+1
        sta BACKGRND
        sta P0C1
        sta P0C2
        sta P0C3
        sta CHARBASE
        lda #>DLLBASE
        sta DPPH
        lda #<DLLBASE
        sta DPPL
        lda #CTRL_DMA_ON|CTRL_BLKBORDER
        sta CTRL

main:   lda MSTAT               ; count vertical-blank edges
        bpl low
        lda PREV
        bne check
        inc PREV
        inc RESULT+R_FRAME
        bne check
        inc RESULT+R_FRAME+1
        jmp check
low:    lda #0
        sta PREV
check:  lda RESULT+R_NMI
        cmp #5
        bcc main
        lda RESULT+R_FRAME
        cmp #5
        bcc main
        lda #2
        sta RESULT+R_STAGE
        jmp main

nmi:    inc RESULT+R_NMI
        rti
irq:    rti
tag:    .byte "RBP1"            ; also how a host knows a cart is the probe (the string is in the ROM)

        .segment "FOOTER"
        .byte $FF, $F7          ; region byte (all regions), signed range from $F000 with the start screen on

        .segment "VECTORS"
        .word nmi, start, irq
