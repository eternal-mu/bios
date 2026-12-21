; SPDX-License-Identifier: MPL-2.0
; Atari 5200 test cart "vectors": the entry probe and the vector exerciser.
; At its first instruction it records the CPU registers, copies page 0 ($00-$18) and the RAM vectors ($0200-$021B) into the result block,
; then enables the vertical blank, the display-list interrupt, POKEY timer 1 and the keyboard IRQ, with handlers on the deferred VBI,
; the DLI, timer 1 and the keypad continuation vector. Every handler ends the way a game's would. Stage 2 is written once the DLI and the VBI have fired
; 5 times, stage 3 once timer 1 has too. Variants (ca65 -D): DIAG (header byte $BFFD = $FF: a diagnostic cart), MINIMAL (stop after the entry record),
; CHAIN_SYSVBL (an immediate VBI handler that chains to SYSVBL), NOIRQ (no IRQ source enabled: the NMI side only).
; Stack shapes the handlers assume: the deferred VBI and the keypad continuation are entered with Y, X, A pushed
; (end with a jump to XITVBL); a timer vector is entered with A pushed (end with PLA, RTI); the DLI is entered with nothing pushed.
        .setcpu "6502"
        .include "regs.inc"
        .export start

; the screen codes of ANTIC's text modes: ASCII $20-$5F maps to $00-$3F
        .repeat 64, I
        .charmap I+$20, I
        .endrepeat

; result block offsets (README: the block is at RESULT = $0400)
R_STAGE = 0          ; 0 nothing, 1 hand-off reached, 2 DLI and VBI fired 5 times, 3 timer 1 fired 5 times too
R_TICK  = 1          ; 2 bytes: deferred VBI count, little endian (the frame counter)
R_A     = 3          ; registers at the cart's first instruction
R_X     = 4
R_Y     = 5
R_S     = 6          ; S after the PHP that saves P (entry S minus 1)
R_P     = 7
R_DLI   = 8
R_TIMER = 9
R_KEYS  = 10
R_KEY   = 11         ; last keypad code the continuation vector received in A
R_IMM   = 12         ; immediate VBI count (CHAIN_SYSVBL only)
R_VEC   = $10        ; copy of $0200-$021B (28 bytes)
R_ZP    = $30        ; copy of $00-$18 (25 bytes)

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
        sei
        cld
        lda #1
        sta RESULT+R_STAGE
        ldx #27
vloop:  lda $0200,x
        sta RESULT+R_VEC,x
        dex
        bpl vloop
        ldx #24
zloop:  lda $00,x
        sta RESULT+R_ZP,x
        dex
        bpl zloop
.ifdef MINIMAL
spin0:  jmp spin0
.endif

        ; our own display list and colour, through the shadows the monitor applies every frame
        lda #<dlist
        sta SDLSTL
        lda #>dlist
        sta SDLSTH
        lda #$22
        sta SDMCTL
        lda #$94
        sta COLOR4
        ; vectors
        lda #<vbd
        sta VVBLKD
        lda #>vbd
        sta VVBLKD+1
        lda #<dli
        sta VDSLST
        lda #>dli
        sta VDSLST+1
        lda #<tim
        sta VTIMR1
        lda #>tim
        sta VTIMR1+1
        lda #<key
        sta VKYBDF
        lda #>key
        sta VKYBDF+1
.ifdef CHAIN_SYSVBL
        lda #<vbi_imm
        sta VVBLKI
        lda #>vbi_imm
        sta VVBLKI+1
.endif
        ; POKEY timer 1, silent, then the IRQ sources through the shadow the monitor keeps in POKMSK
        lda #0
        sta AUDCTL
        sta AUDC1
        lda #$FF
        sta AUDF1
        sta STIMER
.ifndef NOIRQ
        lda #$41                ; timer 1 (bit 0) and the keyboard (bit 6)
        sta POKMSK
        sta IRQEN
.endif
        lda #$C0                ; VBI and DLI
        sta NMIEN
        cli

wait:   lda RESULT+R_DLI        ; stage 2: the NMI side fired (DLI and VBI, 5 each)
        cmp #5
        bcc wait
        lda RESULT+R_TICK
        cmp #5
        bcc wait
        lda #2
        sta RESULT+R_STAGE
wait2:
.ifdef NOIRQ
spin2:  jmp spin2               ; NOIRQ: the NMI side only; stage 2 is final
.endif
        lda RESULT+R_TIMER      ; stage 3: the IRQ side fired too
        cmp #5
        bcc wait2
        lda #3
        sta RESULT+R_STAGE
spin:   jmp spin

; deferred VBI: entered by SYSVBL with A, X, Y pushed
vbd:    inc RESULT+R_TICK
        bne vbd1
        inc RESULT+R_TICK+1
vbd1:   jmp XITVBL

.ifdef CHAIN_SYSVBL
; immediate VBI that does its own work and chains to the default routine (entered by the NMI routine with nothing pushed)
vbi_imm: inc RESULT+R_IMM
        jmp SYSVBL
.endif

; display-list interrupt: entered by the NMI routine, nothing pushed
dli:    pha
        inc RESULT+R_DLI
        pla
        rti

; POKEY timer 1: entered by the IRQ routine with A pushed
tim:    inc RESULT+R_TIMER
        pla
        rti

; keypad continuation: A = the keypad code, Y, X, A pushed by the monitor's keyboard routine
key:    sta RESULT+R_KEY
        inc RESULT+R_KEYS
        jmp XITVBL

        .segment "RODATA"
; three blank lines (the last with the DLI bit), then a text line from $0600, then the jump back to the top
dlist:  .byte $70, $70, $F0
        .byte $42
        .word $0600
        .byte $41
        .word dlist

        .segment "PALFLAG"
        .byte $02

        .segment "NAME"
        .byte "RELIABIOS PROBE     "     ; 20 characters

        .segment "YEAR"
.ifdef DIAG
        .byte "7", $FF                   ; $BFFD = $FF: a diagnostic cart, entered at once
.else
        .byte "73"                       ; shown as 1973
.endif

        .segment "ENTRY"
        .word start
