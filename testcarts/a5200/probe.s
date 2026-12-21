; SPDX-License-Identifier: MPL-2.0
; Atari 5200 probe cart: one source, one variant per area (VBI, DLI, IRQ, keypad and pots). Build flags (ca65 -D): VBI_SHADOW, VBI_ATTRACT,
; VBI_EXITS, DLI_OSDLI, DLI_CUSTOM, IRQ_TIMERS, IRQ_OTHER, KEYS, POTS. It logs what its handlers see
; (tags.inc), plus the chip registers at every stage change. Nothing here depends on how long the monitor's own code takes: the cart syncs to the
; vertical blank, counts events (never frames) and waits on counters. Result block as vectors.s (README): stage at $0400, 1 at hand-off, $FF when done.
        .setcpu "6502"
        .include "regs.inc"
        .include "tags.inc"
        .export start

R_STAGE = 0
R_A     = 3
R_X     = 4
R_Y     = 5
R_S     = 6
R_P     = 7
R_VEC   = $10
R_ZP    = $30
LOG     = $0500          ; 224 bytes of log entries (tags.inc)
ORD     = $0600          ; scratch: vector order list
SPIN    = $0700          ; RAM spin stub: JMP SPIN; a handler flips the operand's low byte to $04 and the stub at $0704 jumps on
MA = $A5                 ; markers in A, X, Y while the cart waits for an interrupt
MX = $5A
MY = $3C

; zero page (the cart's own: $20 and up)
VBC   = $20     ; immediate VBI count
DEFC  = $21     ; deferred VBI calls
LI    = $22     ; log index
TA    = $23     ; registers captured at a handler's first instruction
TX    = $24
TY    = $25
TP    = $26
TS    = $27
LT    = $28     ; tag, mask, stack bytes for log_entry
PM    = $29
NB    = $2A
FLAG  = $2B     ; one-shot: log the next deferred VBI entry
FLAG1 = $2C     ; one-shot: log the next immediate VBI entry
T1    = $2D
T2    = $2E
T3    = $2F
T4    = $30
T5    = $31
T6    = $32
DLIC  = $33
CNT1  = $34
CNT2  = $35
CNT4  = $36
CNTK  = $37
CNTS  = $38
TGT   = $39
OI    = $3A
F1    = $3B     ; one-shot log flags of the timer vectors
F2    = $3C
F4    = $3D
KI    = $3E
MAXD  = $3F
PREV  = $40
RA    = $41
RX    = $42
RY    = $43
RS    = $44
KF    = $45

.macro STAGE n
        lda #n
        sta RESULT+R_STAGE
.endmacro
.macro SETVEC vec, addr
        lda #<addr
        sta vec
        lda #>addr
        sta vec+1
.endmacro
.macro HDR tag, len
        lda #tag
        jsr logb
        lda #len
        jsr logb
.endmacro
.macro CAPTURE
        sta TA
        stx TX
        sty TY
        php
        pla
        sta TP
        tsx
        stx TS
.endmacro
.macro ARM cont
        lda #<cont
        sta SPIN+5
        lda #>cont
        sta SPIN+6
        lda #0
        sta SPIN+1
.endmacro
.macro SPINNOW
        lda #MA
        ldx #MX
        ldy #MY
        cli
        jmp SPIN
.endmacro
.macro FLIP
        lda #4
        sta SPIN+1
.endmacro
.macro ENTRYLOG tag, mask, nb
        lda #tag
        sta LT
        lda #mask
        sta PM
        lda #nb
        sta NB
        jsr log_entry
.endmacro

; log only P and S of a vector entry whose registers are the interrupted code's (A, X, Y report as zero); ENTRYLOGY zeroes Y alone
.macro ENTRYLOGS tag, mask
        lda TA
        pha
        lda TX
        pha
        lda TY
        pha
        lda #0
        sta TA
        sta TX
        sta TY
        ENTRYLOG tag, mask, 0
        pla
        sta TY
        pla
        sta TX
        pla
        sta TA
.endmacro
.macro ENTRYLOGY tag, mask
        lda TY
        pha
        lda #0
        sta TY
        ENTRYLOG tag, mask, 0
        pla
        sta TY
.endmacro

        .segment "CODE"
start:
        php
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
@v:     lda $0200,x
        sta RESULT+R_VEC,x
        dex
        bpl @v
        ldx #24
@z:     lda $00,x
        sta RESULT+R_ZP,x
        dex
        bpl @z
        ; the spin stub: JMP SPIN at SPIN, and JMP <phase> at SPIN+4 (patched by ARM)
        lda #$4C
        sta SPIN
        sta SPIN+4
        lda #<SPIN
        sta SPIN+1
        lda #>SPIN
        sta SPIN+2
        ; clear the cart's zero page and log
        lda #0
        ldx #$20
@c:     sta $00,x
        inx
        cpx #$50
        bne @c
        tay
@l:     sta LOG,y
        iny
        bne @l
        jsr init_common
.ifdef VBI_SHADOW
        jmp t_vbi_shadow
.endif
.ifdef VBI_ATTRACT
        jmp t_vbi_attract
.endif
.ifdef VBI_EXITS
        jmp t_vbi_exits
.endif
.ifdef DLI_OSDLI
        jmp t_osdli
.endif
.ifdef DLI_CUSTOM
        jmp t_dli_custom
.endif
.ifdef IRQ_TIMERS
        jmp t_irq_timers
.endif
.ifdef IRQ_OTHER
        jmp t_irq_other
.endif
.ifdef KEYS
        jmp t_keys
.endif
.ifdef POTS
        jmp t_pots
.endif
        jmp finish

; ---- common ----
init_common:
        SETVEC VVBLKD, vbd
        SETVEC VVBLKI, vbi_imm
        lda #<dlistA
        sta SDLSTL
        lda #>dlistA
        sta SDLSTH
        lda #$22
        sta SDMCTL
        jsr setcolA
        lda #0
        sta POKMSK
        sta IRQEN
        lda #$C0
        sta NMIEN
        rts

setcolA:
        ldx #8
@l:     lda colsA,x
        sta PCOLR0,x
        dex
        bpl @l
        rts
setcolB:
        ldx #8
@l:     lda colsB,x
        sta PCOLR0,x
        dex
        bpl @l
        lda #<dlistB
        sta SDLSTL
        lda #>dlistB
        sta SDLSTH
        lda #$20
        sta SDMCTL
        rts

logb:   ldy LI
        sta LOG,y
        inc LI
        rts

; log_entry: tag LT, P mask PM, NB stack bytes above the captured S
log_entry:
        ldy LI
        cpy #$D0
        bcs @full
        lda LT
        sta LOG,y
        iny
        lda NB
        clc
        adc #5
        sta LOG,y
        iny
        lda TA
        sta LOG,y
        iny
        lda TX
        sta LOG,y
        iny
        lda TY
        sta LOG,y
        iny
        lda TP
        and PM
        sta LOG,y
        iny
        lda TS
        sta LOG,y
        iny
        ldx TS
@s:     lda NB
        beq @d
        dec NB
        inx
        lda $0100,x
        sta LOG,y
        iny
        jmp @s
@d:     sty LI
@full:  rts

wait_v:                         ; A = number of vertical blanks to wait (counted by the immediate VBI handler)
        sta T1
        lda VBC
        sta T2
@l:     lda VBC
        sec
        sbc T2
        cmp T1
        bcc @l
        rts
sync_v:                         ; return just after a vertical blank
        lda VBC
@l:     cmp VBC
        beq @l
        rts

finish:
        sei
        lda #0
        sta NMIEN
        sta IRQEN
        STAGE $FF
fin:    jmp fin

; default immediate VBI: log the first entry, count, chain to the monitor's routine
vbi_imm:
        CAPTURE
        inc VBC
        lda FLAG1
        beq @n
        lda #0
        sta FLAG1
        ENTRYLOGS TAG_VBI_IMM, $C0
@n:     lda TA
        ldx TX
        ldy TY
        jmp SYSVBL

; deferred VBI: count, log the first entry, exit through XITVBL
vbd:
        CAPTURE
        inc DEFC
        lda FLAG
        beq @n
        lda #0
        sta FLAG
        ENTRYLOG TAG_VBI_DEF, $C3, 0
@n:     jmp XITVBL

log_rtc:                        ; T5 = RTCLOK low delta, T6 = deferred calls delta
        HDR TAG_RTC, 2
        lda T5
        jsr logb
        lda T6
        jmp logb
mark:                           ; T3 = RTCLOK low, T4 = DEFC
        lda RTCLOK+1
        sta T3
        lda DEFC
        sta T4
        rts
delta:
        lda RTCLOK+1
        sec
        sbc T3
        sta T5
        lda DEFC
        sec
        sbc T4
        sta T6
        rts

; ======== the default VBI ========
.ifdef VBI_SHADOW
t_vbi_shadow:
        lda #1
        sta FLAG
        sta FLAG1
        cli
        lda #4
        jsr wait_v
        STAGE 2                 ; chips = set A
        lda #4
        jsr wait_v
        jsr sync_v
        jsr mark
        lda #1
        sta CRITIC
        jsr setcolB
        lda #5
        jsr wait_v
        jsr delta
        jsr log_rtc
        STAGE 3                 ; CRITIC held: chips still set A
        lda #4
        jsr wait_v
        STAGE 4                 ; CRITIC released
        lda #0
        sta CRITIC
        lda #4
        jsr wait_v
        STAGE 5                 ; chips = set B
        lda #4
        jsr wait_v
        jmp finish
.endif

.ifdef VBI_ATTRACT
t_vbi_attract:
        cli
        lda #4
        jsr wait_v
        jsr sync_v
        lda #$5A
        sta RTCLOK
        lda #$10
        sta RTCLOK+1
        lda #$80
        sta ATRACT
        STAGE 2                 ; attract: colours = (shadow xor clock high) and $F6
        lda #4
        jsr wait_v
        lda #1
        sta FLAG                ; deferred entry in attract: Y = $80, C = 1
        lda #$FF
        sta ATRACT              ; forced back to $80
        lda #3
        jsr wait_v
        HDR TAG_ATR, 3
        lda ATRACT
        jsr logb
        lda RTCLOK
        jsr logb
        lda RTCLOK+1
        jsr logb
        jsr sync_v              ; the clock low byte wraps: attract timer +1, clock high +1
        lda #0
        sta ATRACT
        lda #$20
        sta RTCLOK
        lda #$FE
        sta RTCLOK+1
        lda #4
        jsr wait_v
        HDR TAG_ATR, 3
        lda ATRACT
        jsr logb
        lda RTCLOK
        jsr logb
        lda RTCLOK+1
        jsr logb
        jsr sync_v              ; the timer reaches $80 at a wrap: attract starts in the same blank
        lda #$7F
        sta ATRACT
        lda #$FF
        sta RTCLOK+1
        STAGE 3
        lda #4
        jsr wait_v
        STAGE 4
        lda #4
        jsr wait_v
        jmp finish
.endif

.ifdef VBI_EXITS
.macro VBIGEN name, mode
name:
        CAPTURE
        inc VBC
        lda FLAG1
        beq @n
        lda #0
        sta FLAG1
        ENTRYLOGS TAG_VBI_IMM, $C0
@n:
  .if mode = 0
        lda TA
        pha
        lda TX
        pha
        lda TY
        pha
        jmp XITVBL              ; the cart ends its own handler: nothing else of the monitor runs
  .endif
  .if mode = 1
        lda TA
        pha
        lda TX
        pha
        lda TY
        pha
        jmp SYSBODY             ; the body of the default routine, entered after the cart's own pushes
  .endif
  .if mode = 2
        lda TA
        ldx TX
        ldy TY
        jmp SYSVBL
  .endif
.endmacro
        VBIGEN vbiA, 0
        VBIGEN vbiB, 1
        VBIGEN vbiC, 2
.macro EXITPHASE handler, stg, colset
        SETVEC VVBLKI, handler
        lda #1
        sta FLAG
        sta FLAG1
        jsr sync_v
        jsr mark
        jsr colset
        lda #4
        jsr wait_v
        jsr delta
        jsr log_rtc
        STAGE stg
        lda #3
        jsr wait_v
.endmacro
t_vbi_exits:
        cli
        EXITPHASE vbiA, 2, setcolB
        EXITPHASE vbiB, 3, setcolA
        EXITPHASE vbiC, 4, setcolB
        STAGE 5
        lda #3
        jsr wait_v
        jmp finish
.endif

; ======== the DLI ========
.ifdef DLI_OSDLI
t_osdli:
        lda #<dlistD
        sta SDLSTL
        lda #>dlistD
        sta SDLSTH
        cli
        lda #4
        jsr wait_v
        jsr sync_v
        lda #$40
        sta PCOLR0
        lda VBC
        sta T2
        lda #0
        sta MAXD
        lda VCOUNT
        sta PREV
@m:     lda VCOUNT
        tax
        sec
        sbc PREV
        bcc @s
        cmp MAXD
        bcc @s
        sta MAXD
@s:     stx PREV
        lda VBC
        sec
        sbc T2
        cmp #4
        bcc @m
        lda PCOLR0
        sta T5
        HDR TAG_OSDLI, 1
        lda T5
        jsr logb
        HDR TAG_APX_STALL, 1
        lda MAXD
        jsr logb
        STAGE 2                 ; the video frame shows every line the default DLI coloured
        lda #4
        jsr wait_v
        STAGE 3
        lda #3
        jsr wait_v
        lda #0
        sta KI
@nx:    jsr sync_v              ; one start value of PCOLR0 after another: odd and even, below and at $10, high
        ldx KI
        lda osd_starts,x
        sta PCOLR0
        lda #3
        jsr wait_v
        jsr sync_v
        lda PCOLR0
        sta T5
        HDR TAG_OSDLI, 1
        lda T5
        jsr logb
        lda KI
        clc
        adc #$60
        sta RESULT+R_STAGE      ; stage $60 + i: the video frame shows the 114 colours of the DLI that started from this value
        lda #3
        jsr wait_v
        inc KI
        lda KI
        cmp #OSD_N
        bcc @nx
        jmp finish
.endif

.ifdef DLI_CUSTOM
dli_h:
        CAPTURE
        inc DLIC
        lda F1
        beq @n
        lda #0
        sta F1
        ENTRYLOG TAG_DLI, $C0, 3
@n:     lda DLIC
        cmp #12
        bne @r
        FLIP
@r:     ldy TY
        ldx TX
        lda TA
        rti
dli_x:
        CAPTURE
        inc DLIC
        lda F1
        beq @n
        lda #0
        sta F1
        ENTRYLOG TAG_DLI, $C0, 3
@n:     lda DLIC
        cmp #12
        bne @r
        FLIP
@r:     lda TA
        pha
        lda TX
        pha
        lda TY
        pha
        jmp XITVBL
.macro DLIPHASE handler
        .local cont
        SETVEC VDSLST, handler
        lda #0
        sta DLIC
        lda #1
        sta F1
        ARM cont
        SPINNOW
cont:   sta RA
        stx RX
        sty RY
        HDR TAG_REGS, 3
        lda RA
        jsr logb
        lda RX
        jsr logb
        lda RY
        jsr logb
        jsr sync_v
        lda #0
        sta DLIC
        lda #4
        jsr wait_v
        HDR TAG_DLICNT, 1
        lda DLIC
        jsr logb
.endmacro
t_dli_custom:
        lda #<dlistD3
        sta SDLSTL
        lda #>dlistD3
        sta SDLSTH
        cli
        DLIPHASE dli_h
        STAGE 2
        lda #3
        jsr wait_v
        DLIPHASE dli_x
        STAGE 3
        lda #3
        jsr wait_v
        jmp finish
.endif

; ======== IRQ routing ========
.ifdef IRQ_TIMERS
.macro TIMERH name, tag, cnt, flg, idx
name:
        CAPTURE
        inc cnt
        lda flg
        beq @n
        lda #0
        sta flg
        ENTRYLOG tag, $86, 4
@n:     ldy OI
        lda #idx
        sta ORD,y
        inc OI
        lda cnt
        cmp TGT
        bne @r
        FLIP
@r:     lda OI
        cmp TGT2
        bne @q
        FLIP
@q:     ldx TX
        ldy TY
        pla
        rti
.endmacro
TGT2 = $46
        TIMERH tim1, TAG_IRQ_T1, CNT1, F1, 1
        TIMERH tim2, TAG_IRQ_T2, CNT2, F2, 2
        TIMERH tim4, TAG_IRQ_T4, CNT4, F4, 4
.macro TIMERPHASE mask, flg, cnt, tgt
        .local cont
        lda #0
        sta cnt
        sta OI
        lda #1
        sta flg
        lda #tgt
        sta TGT
        lda #$FF
        sta TGT2
        ARM cont
        lda #mask
        sta POKMSK
        sta IRQEN
        sta STIMER
        SPINNOW
cont:   sei
        lda #0
        sta POKMSK
        sta IRQEN
.endmacro
t_irq_timers:
        SETVEC VTIMR1, tim1
        SETVEC VTIMR2, tim2
        SETVEC VTIMR4, tim4
        lda #0
        sta AUDCTL
        sta AUDC1
        sta AUDC2
        sta AUDC4
        lda #$FF
        sta AUDF1
        sta AUDF2
        sta AUDF4
        cli
        TIMERPHASE $01, F1, CNT1, 3
        STAGE 2
        TIMERPHASE $02, F2, CNT2, 3
        STAGE 3
        TIMERPHASE $04, F4, CNT4, 3
        ; all three at once: the order the vectors fire in
        lda #0
        sta CNT1
        sta OI
        lda #$FF
        sta TGT
        lda #9
        sta TGT2
        ARM @c
        lda #$07
        sta POKMSK
        sta IRQEN
        sta STIMER
        SPINNOW
@c:     sei
        lda #0
        sta POKMSK
        sta IRQEN
        HDR TAG_ORDER, 9
        ldx #0
@o:     lda ORD,x
        jsr logb
        inx
        cpx #9
        bne @o
        STAGE 4
        ; IRQEN set but POKMSK zero: the acknowledge rewrites IRQEN from POKMSK, so timer 1 fires once
        lda #0
        sta CNT1
        sta OI
        lda #1
        sta TGT
        lda #$FF
        sta TGT2
        ARM @d
        sta POKMSK              ; A = 0
        lda #$01
        sta IRQEN
        sta STIMER
        SPINNOW
@d:     cli
        lda #6
        jsr wait_v
        HDR TAG_NOMASK, 1
        lda CNT1
        jsr logb
        STAGE 5                 ; IRQEN reads zero
        lda #3
        jsr wait_v
        jmp finish
.endif

.ifdef IRQ_OTHER
brk_h:
        CAPTURE
        ENTRYLOG TAG_BRK, $CF, 5
        ldy TY
        pla
        tax
        pla
        rti
brk_r:                          ; BREAK key vector
        CAPTURE
        lda #2
        ldy OI
        sta ORD,y
        inc OI
        lda F1
        beq @n
        lda #0
        sta F1
        ENTRYLOG TAG_BREAK, $86, 4
@n:     lda OI
        cmp TGT
        bne @r
        FLIP
@r:     ldx TX
        ldy TY
        pla
        rti
key_o:                          ; keypad continuation: order only
        CAPTURE
        lda #5
        ldy OI
        sta ORD,y
        inc OI
        lda OI
        cmp TGT
        bne @r
        FLIP
@r:     jmp XITVBL
sero_h:
        CAPTURE
        inc CNTS
        lda F2
        beq @n
        lda #0
        sta F2
        ENTRYLOG TAG_SEROUT, $86, 4
@n:     lda CNTS
        cmp TGT
        bne @r
        FLIP
@r:     ldx TX
        ldy TY
        pla
        rti
xmt_h:
        CAPTURE
        inc CNTS
        lda F4
        beq @n
        lda #0
        sta F4
        ENTRYLOG TAG_XMT, $86, 4
@n:     lda #0
        sta SEROUT              ; clears the finished flag (the core keeps it until the next write)
        lda CNTS
        cmp TGT
        bne @r
        FLIP
@r:     ldx TX
        ldy TY
        pla
        rti
t_irq_other:
        cli
        SETVEC VBRK, brk_h
        lda #MA
        ldx #MX
        ldy #MY
        brk
        .byte $EA
        sta RA
        stx RX
        sty RY
        HDR TAG_REGS, 3
        lda RA
        jsr logb
        lda RX
        jsr logb
        lda RY
        jsr logb
        STAGE 2
        ; BREAK alone (the top side button is pressed at stage 3)
        SETVEC VBREAK, brk_r
        SETVEC VKYBDF, key_o
        lda #0
        sta OI
        sta F1
        lda #1
        sta F1
        sta TGT
        ARM @b
        lda #$80
        sta POKMSK
        sta IRQEN
        STAGE 3
        SPINNOW
@b:     sei
        lda #0
        sta POKMSK
        sta IRQEN
        STAGE 4                 ; button released
        lda #3
        jsr wait_v
        ; BREAK and a keypad key at once (stage 5): the order of the two vectors
        lda #0
        sta OI
        sta F1
        lda #2
        sta TGT
        ARM @k
        lda #$C0
        sta POKMSK
        sta IRQEN
        STAGE 5
        SPINNOW
@k:     sei
        lda #0
        sta POKMSK
        sta IRQEN
        HDR TAG_BRKORD, 2
        lda ORD
        jsr logb
        lda ORD+1
        jsr logb
        STAGE 6
        lda #3
        jsr wait_v
        ; serial output needed
        SETVEC VSEROC, sero_h
        SETVEC VSEROX, xmt_h
        lda #0
        sta CNTS
        lda #1
        sta F2
        sta F4
        sta TGT
        ARM @s1
        lda #$10
        sta POKMSK
        sta IRQEN
        sta SEROUT
        SPINNOW
@s1:    sei
        lda #0
        sta POKMSK
        sta IRQEN
        STAGE 7
        lda #3
        jsr wait_v
        ; serial output finished, only while POKMSK bit 3 is set
        lda #0
        sta CNTS
        lda #2
        sta TGT
        ARM @s2
        lda #$08
        sta POKMSK
        sta IRQEN
        sta SEROUT
        SPINNOW
@s2:    sei
        lda #0
        sta POKMSK
        sta IRQEN
        STAGE 8
        lda #3
        jsr wait_v
        ; finished flag raised with POKMSK bit 3 clear: nothing serviceable, the monitor returns with A and X intact
        lda VBC
        clc
        adc #3
        sta T2
        lda #0
        sta POKMSK
        lda #$08
        sta IRQEN
        sta SEROUT
        lda #MA
        ldx #MX
@w:     cmp #MA
        bne @bad
        cpx #MX
        bne @bad
        ldy VBC
        cpy T2
        bne @w
@bad:   sei
        sta RA
        stx RX
        tsx
        stx RS
        lda #0
        sta IRQEN
        HDR TAG_SPUR, 3
        lda RA
        jsr logb
        lda RX
        jsr logb
        lda RS
        jsr logb
        jmp finish
.endif

; ======== keypad and pots ========
.ifdef KEYS
key_h:
        CAPTURE
        inc CNTK
        lda KF
        bne @one
        inc KF
        ENTRYLOGY TAG_KEY, $82
        jmp XITVBL
@one:   ENTRYLOGY TAG_KEY, $82
        jmp XITVBL
t_keys:
        SETVEC VKYBDF, key_h
        lda #$40
        sta POKMSK
        sta IRQEN
        cli
        lda #3
        jsr wait_v
        lda #0
        sta KI
@next:  lda CNTK
        sta T3
        lda KI
        asl
        clc
        adc #$20
        sta RESULT+R_STAGE
        lda VBC
        sta T2
@w:     lda CNTK
        cmp T3
        bne @got
        lda VBC
        sec
        sbc T2
        cmp #14
        bcc @w
        HDR TAG_KEY, 1
        lda #$EE
        jsr logb
@got:   lda KI
        asl
        clc
        adc #$21
        sta RESULT+R_STAGE
        lda #3
        jsr wait_v
        inc KI
        lda KI
        cmp #15
        bcc @next
        jmp finish
.endif

.ifdef POTS
t_pots:
        lda #$04
        sta CONSOL              ; bit 2 enables the pots (the monitor leaves CONSOL zero)
        cli
        lda #3
        jsr wait_v
        lda #0
        sta KI
@next:  lda KI
        clc
        adc #$50
        sta RESULT+R_STAGE
        lda #4
        jsr wait_v
        HDR TAG_POTS, 13
        lda KI
        jsr logb
        ldx #0
@p:     lda PADDL0,x
        jsr logb
        inx
        cpx #8
        bne @p
        ldx #0
@t:     lda TRIG0,x
        jsr logb
        inx
        cpx #4
        bne @t
        inc KI
        lda KI
        cmp #12
        bcc @next
        jmp finish
.endif

        .segment "RODATA"
osd_starts: .byte $40, $41, $0F, $00, $10, $11, $12, $FF, $F0, $20, $0E
OSD_N = 11
colsA:  .byte $62, $74, $86, $98, $14, $26, $38, $4A, $5C
colsB:  .byte $A2, $B4, $C6, $D8, $E4, $F6, $18, $2A, $3C
dlistA: .byte $70, $70, $70, $70, $70, $70, $70, $70
        .byte $41
        .word dlistA
dlistB: .byte $70, $70, $70, $70, $70, $70, $70, $70, $70
        .byte $41
        .word dlistB
dlistD: .byte $70, $70, $70
        .byte $CD               ; graphics 7 rows (two scanlines each), the first with a DLI: 80 rows of colour 1, 46 scanlines longer than the default DLI's 114 lines, so a line count that is off by one shows in the picture
        .word screenD
        .res 79, $0D
        .byte $41
        .word dlistD
screenD: .res 3200, $55         ; every pixel colour 1 (COLPF0)
dlistD3: .byte $70, $F0, $70, $F0, $70, $F0, $70
        .byte $41
        .word dlistD3

        .segment "PALFLAG"
        .byte $02
        .segment "NAME"
        .byte "RELIABIOS PROBE     "
        .segment "YEAR"
        .byte "73"
        .segment "ENTRY"
        .word start
