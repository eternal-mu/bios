; SPDX-License-Identifier: MPL-2.0
; Open Atari 5200 system BIOS: 2048 bytes at $F800 (character set $F800-$FBFF, monitor $FC00-$FFF9, vectors $FFFA-$FFFF).
; Written from public documentation only. The routine order:
; reset, NMI, SYSVBL, XITVBL, OSDLI, the IRQ and keypad routines, then the title.
; The character set and every table of the boot animation come from boot_data.inc, generated at build time by boot/gen_boot.py from branding/.
        .setcpu "6502"
        .include "boot_data.inc"
        .export IRQSTUB, SYSIRQ, XITVBL, SYSVBL, VBIBODY, SYSKBD, OSDLI

; page 0 shadows
POKMSK  = $00
RTCLOKH = $01
RTCLOKL = $02
CRITIC  = $03
ATRACT  = $04
SDLSTL  = $05
SDLSTH  = $06
SDMCTL  = $07
PCOLR0  = $08
COLOR0  = $0C
COLOR1  = $0D
PADDL0  = $11
; RAM vectors
VIMIRQ  = $0200
VVBLKI  = $0202
VVBLKD  = $0204
VDSLST  = $0206
VKEYBD  = $0208
VKEYBF  = $020A
VBRK    = $020E
; hardware
COLPM0  = $C012
COLPF0  = $C016
DMACTL  = $D400
DLISTL  = $D402
DLISTH  = $D403
CHBASE  = $D409
WSYNC   = $D40A
NMIEN   = $D40E
NMIST   = $D40F
NMIRES  = $D40F
POT0    = $E800
KBCODE  = $E809
POTGO   = $E80B
IRQEN   = $E80E
IRQST   = $E80E
SKCTL   = $E80F
CARTYR  = $BFFC
CARTSTART = $BFFE
CARTFLAG  = $BFFD
CARTNAME  = $BFE8

; ---------------------------------------------------------------- IRQ
        .segment "IRQSTUB"
IRQSTUB:
        jmp (VIMIRQ)

        .segment "SYSIRQ"
; Each source's path costs a fixed number of cycles (cart timers and the keypad see it): found, a source takes its test plus the same
; 18 cycles (clear its enable, restore the enables from POKMSK, jump through its RAM vector). The first test leaves N and V as IRQST's bits 7 and 6.
        .macro  ACKJMP mask, vec
        lda #(mask ^ $FF)       ; clear the source's enable with every other bit set, then restore the enables from POKMSK (A = POKMSK at the vector)
        sta IRQEN
        lda POKMSK
        sta IRQEN
        jmp (vec)
        .endmacro
SYSIRQ:
        pha
        lda #$20                ; serial input data ready
        bit IRQST
        bne @n1
        ACKJMP $20, $0210
@n1:    bpl @brk                ; N = bit 7: BREAK key
        bvc @key                ; V = bit 6: keyboard
        lda #$10                ; serial output data needed
        bit IRQST
        bne @n4
        ACKJMP $10, $0212
@brk:   ACKJMP $80, $020C
@key:   ACKJMP $40, VKEYBD
@n4:    lda #$08                ; serial output finished: only while POKMSK bit 3 is set
        and POKMSK
        beq @tim
        bit IRQST
        bne @tim
        ACKJMP $08, $0214
@tim:   lda IRQST               ; the timers: bits 0, 1, 2 shifted out in turn
        lsr a
        bcs @t2
        ACKJMP $01, $0216
@t2:    lsr a
        bcs @t4
        ACKJMP $02, $0218
@t4:    lsr a
        bcs @brkchk
        ACKJMP $04, $021A
@brkchk:
        txa                     ; no source pending: a BRK or a spurious interrupt
        pha
        tsx
        lda $0103,x             ; the pushed P
        and #$10
        beq @spur
        jmp (VBRK)              ; A = $10, X = the stack pointer, Z = 0
@spur:  pla
        tax
        pla
        rti

; ---------------------------------------------------------------- vertical blank
        .segment "SYSVBL"       ; XITVBL ($FCB2) and SYSVBL ($FCB8) share a segment so that the VBI can branch to the exit
XITVBL:
        pla
        tay
        pla
        tax
        pla
        rti
SYSVBL:
        pha
        txa
        pha
        tya
        pha
VBIBODY:
        inc RTCLOKL
        bne @crit
        inc ATRACT
        inc RTCLOKH
@crit:  lda CRITIC
        bne XITVBL              ; CRITIC set: nothing but the clock
        lda SDLSTH
        sta DLISTH
        lda SDLSTL
        sta DLISTL
        lda SDMCTL
        sta DMACTL
        ldy ATRACT
        cpy #$80
        bcs @attr
        jmp norm
@attr:  ldy #$80                ; attract: the timer sticks at $80 and the colours are rotated and dimmed
        sty ATRACT
        ldx #8
@att:   lda PCOLR0,x
        eor RTCLOKH
        and #$F6
        sta COLPM0,x
        dex
        bpl @att
        jmp pots

        .segment "VBL2"
norm:   bit CRITIC              ; the colour copy takes 38 cycles longer than the bare loop (our fixed hand-off timing)
        ldx #8                  ; COLBK first, COLPM0 last
@col:   lda PCOLR0,x
        nop
        nop
        sta COLPM0,x
        dex
        bpl @col
pots:   ldx #7                  ; POT7 down to POT0 into $18 down to $11
@pot:   lda POT0,x
        sta PADDL0,x
        dex
        bpl @pot
        sta POTGO
        jmp (VVBLKD)

; ---------------------------------------------------------------- keypad
        .segment "SYSKBD"
SYSKBD:
        txa
        pha
        tya
        pha
        lda KBCODE
        lsr a
        and #$0F
        tax
        lda ktab,x
        jmp (VKEYBF)
ktab:   .byte $FF, $0B, $00, $0A, $0E, $09, $08, $07   ; KBCODE bits 4-1: none # 0 * Reset 9 8 7
        .byte $0D, $06, $05, $04, $0C, $03, $02, $01   ;                    Pause 6 5 4 Start 3 2 1

; ---------------------------------------------------------------- default DLI
        .segment "OSDLI"
OSDLI:
        pha
        txa
        pha
        tya
        pha
        lda PCOLR0
        cmp #$10
        bcs @go
        lda #$FE
@go:    ldx #114
@line:  sta WSYNC
        sta COLPF0
        sec
        sbc #2
        cmp #$10
        bcs @ok
        lda #$FE
@ok:    dex
        bne @line
        inc PCOLR0
        lda PCOLR0
        cmp #$10
        bcs @out
        lda #$10
        sta PCOLR0
@out:   jmp XITVBL

        .segment "NMISEG"
; ---------------------------------------------------------------- NMI
NMI:
        bit NMIST               ; N = DLI flag, V = VBI flag
        sta NMIRES
        bmi @dli
        bvc @none
        jmp (VVBLKI)
@dli:   jmp (VDSLST)
@none:  rti

        .segment "CODE"
; ---------------------------------------------------------------- reset
RESET:
        sei
        cld
        ldx #$FF
        txs
        lda CARTFLAG
        cmp #$FF
        bne @boot
        jmp (CARTSTART)         ; a diagnostic cart: started at once
@boot:  lda #0
        tax
@clr:   sta POT0,x              ; every chip page and page 0, offset by offset
        sta $C000,x
        sta $D400,x
        sta $00,x
        inx
        bne @clr
        ldx #55                 ; $1000-$1036 and $1100-$1136: a fixed non-zero fill
@fix:   txa
        sta $0FFF,x
        sta $10FF,x
        dex
        bne @fix
        lda #$F8
        sta CHBASE
        ldx #11
@vec:   lda vtab,x
        sta VIMIRQ,x
        dex
        bpl @vec
        ldx #4
@col:   lda PAL,x
        sta COLOR0,x
        dex
        bpl @col
        lda #$20
        sta SDLSTH
        lda #$22
        sta SDMCTL
        ldx #DL_LEN-1
@dl:    lda DLDATA,x
        sta DLIST_ADDR,x
        dex
        bpl @dl
        lda #0                  ; blank every buffer of the title
        tay
@wipe:  sta CLEAR_0,y
        sta CLEAR_1,y
        sta CLEAR_2,y
        iny
        bne @wipe
        ldx #19                 ; the cart's title
@name:  lda CARTNAME,x
        sta TBUF,x
        dex
        bpl @name
        lda #$11                ; "19" + the two digits
        sta YBUF+8
        lda #$19
        sta YBUF+9
        lda CARTNAME+20         ; the cart's year digits, at $BFFC
        sta YBUF+10
        lda CARTNAME+21
        sta YBUF+11
        lda #<WORD_DEST         ; the word's rows, one window each
        sta PADDL0
        lda #>WORD_DEST
        sta PADDL0+1
        ldx #0
@row:   ldy #0
@wb:    lda WORDDATA,x
        sta (PADDL0),y
        inx
        iny
        cpy #WORD_BYTES
        bne @wb
        lda PADDL0
        clc
        adc #WORD_STRIDE
        sta PADDL0
        bcc @same               ; the rows cross a page
        inc PADDL0+1
@same:  cpx #WORD_BYTES*WORD_ROWS
        bne @row
        lda #<anim              ; the animation runs as the deferred VBI
        sta VVBLKD
        lda #>anim
        sta VVBLKD+1
        lda #$40                ; VBI only: the title list's DLI line stays quiet until the hand-off
        sta NMIEN
        lda #$02
        sta SKCTL
        jmp title               ; the rest of the reset sits in the gap before OSDLI

        .segment "TAIL"
title:
@wait:  lda RTCLOKL             ; the animation and the hold
        cmp #BOOT_FRAMES
        bne @wait
        ldx #FL_HEAD_LEN-1      ; the display list ANTIC runs from here on: the usual shape (the picture below it is the BIOS's own)
@fh:    lda FLHEAD,x            ; head and tail (equal length), then the plain mode D entries between them; A ends as $0D, the fill's value
        sta DLIST_ADDR+2,x
        lda FLTAIL,x
        sta DLIST_ADDR+2+FL_HEAD_LEN+FL_FILL,x
        dex
        bpl @fh
        ldx #FL_FILL-1
@ff:    sta DLIST_ADDR+2+FL_HEAD_LEN,x
        dex
        bpl @ff
        nop                     ; with the DLI on the first plain picture line, the hand-off stays on 1.0.2's cycle (probe cart, DMA off: same state)
        ldx #8                  ; colour shadows to the hand-off state: all zero but COLOR1, PCOLR0 $1D
        lda #0
@zero:  sta PCOLR0,x
        dex
        bpl @zero
        lda #$0F
        sta COLOR1
        lda #$1B                ; the default DLI adds one in each of the next two frames: $1D at hand-off
        sta PCOLR0
        tay                     ; Y = $1B for the cart; X is already $FF from the loop above
        lda #<XITVBL
        sta VVBLKD
        lda #>XITVBL
        sta VVBLKD+1
        lda #$FF-HANDOFF_SETTLE ; the clock reads $FF at hand-off (a cart can copy $02)
        sta RTCLOKL
        lda #$C0                ; DLI on: the list's DLI line now runs OSDLI each frame, as it does for a cart that never replaces the list
        sta NMIEN
        lda #$02
        clv
@set:   cpx RTCLOKL             ; the vertical blanks count it up and write the colour shadows to the chips; Z and C end set
        bne @set
        nop                     ; the hand-off lands on a fixed cycle of the scanline (2 cycles after the bare loop exit)
        jmp (CARTSTART)

        .segment "CODE"
; ---------------------------------------------------------------- the title animation, one step a vertical blank (deferred VBI)
anim:   ldx #NBARS-1
@bar:   txa
        pha
        lda RTCLOKL
        sec
        sbc BSTART,x
        bcs @a1
        lda #0
@a1:    cmp #GROW_ENTRIES
        bcc @a2
        lda #GROW_ENTRIES-1
@a2:    clc
        adc BTBASE,x
        tay
        lda WTAB,y              ; the bar's width in pixels this frame
        ldy BDEST,x
        pha
        lda BCELLS,x
        tax
        pla
@cell:  pha
        cmp #1
        bcc @st
        cmp #8
        bcc @fl
        lda #8
@fl:    ora #$40                ; $41-$48: the left-fill glyphs
@st:    sta $3000,y
        iny
        pla
        sec
        sbc #8
        bcs @nx
        lda #0
@nx:    dex
        bne @cell
        pla
        tax
        dex
        bpl @bar
        ldx #3                  ; the word's colour: the last step whose frame has come
@step:  lda RTCLOKL
        cmp STEPF,x
        bcc @prev
        lda LUM,x
        sta COLOR0
        bcs @done
@prev:  dex
        bpl @step
@done:  jmp XITVBL

        .segment "RESETTAIL"
        rts

        .segment "VTAB"
vtab:   .word SYSIRQ, SYSVBL, XITVBL, OSDLI, SYSKBD, XITVBL

        .segment "VECTORS"
        .word NMI, RESET, IRQSTUB
