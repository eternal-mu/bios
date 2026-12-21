; SPDX-License-Identifier: MPL-2.0
; FDS test disk "vectors": what a game sees of the BIOS's interrupt dispatch, and what the dispatch and some calls cost.
; Records (records.py): six NMI selector values ($0100), fourteen cycle probes, eight IRQ selector values ($0101) and the DRAM watchdog service.
; Cycles are counted on the machine itself: the one-shot disk timer is armed with a reload T, the thing under test runs, and `$4030` bit 0 says whether the
; timer expired first. A binary search over T finds the largest T for which it had; the cart prints that T for this BIOS, so a change in the BIOS's own
; cost shows as a change in T. NMI and IRQ dispatch: the first instruction of the handler reads the flag (NMI) or the vblank flag (IRQ).
NMI12 = 1
        .include "common.inc"

TIMER_CYCLES = 4000

hit     = $40           ; which handlers ran: bit 0 NMI 1, 1 NMI 2, 2 NMI 3, 3 IRQ
bad     = $41           ; the spin loop saw a changed register
mainc   = $42           ; 2
startc  = $44
irqn    = $45
e_a     = $46           ; the first entry's registers and stack bytes
e_x     = $47
e_y     = $48
e_p     = $49
e_s     = $4A
e_st    = $4B           ; 4
c_a     = $4F
c_x     = $50
c_y     = $51
c_p     = $52
c_s     = $53
usetimer = $54
tlo     = $55
thi     = $56
lo      = $57           ; 2
hi      = $59           ; 2
dd      = $5B           ; 2
mm      = $5D           ; 2
phase   = $5F
mode    = $60           ; 0 NMI cost probe, 1 IRQ cost probe
cflag   = $61
result  = $62
pvec    = $63           ; 2
ca      = $65           ; inputs of the call probes
cx      = $66
cy      = $67
tramp_n = $68

        .segment "CODE"

reset:  sei
        cld
        ldx #$FF
        txs
        jsr begin
        lda #0
        sta PPUMASK
        sta PPUCTRL
        ; --- NMI selectors ---
        lda #$00
        jsr nmi_test
        lda #$40
        jsr nmi_test
        lda #$80
        jsr nmi_test
        lda #$C0
        jsr nmi_test
        lda #$C1
        jsr nmi_test
        lda #$FF
        jsr nmi_test
        ; --- cycle probes ---
        jsr cycle_setup
        lda #$40
        jsr nmi_cost
        lda #$80
        jsr nmi_cost
        lda #$C0
        jsr nmi_cost
        jsr irq_cost
        jsr irq_xfer_cost
        ldx #0
@probe: stx tramp_n
        jsr mark
        lda probe_addr_lo,x
        sta ctramp+1
        lda probe_addr_hi,x
        sta ctramp+2
        lda probe_a,x
        sta ca
        lda probe_x,x
        sta cx
        lda probe_y,x
        sta cy
        lda #<pred_call
        sta pvec
        lda #>pred_call
        sta pvec+1
        cpx #3                  ; probe 3 is VINTWait itself
        bne @n
        lda #<pred_vint
        sta pvec
        lda #>pred_vint
        sta pvec+1
@n:     jsr bsearch
        jsr put_t
        ldx tramp_n
        inx
        cpx #NPROBES
        bne @probe
        ; --- IRQ selectors ---
        jsr restore_vectors
        lda #1
        sta usetimer
        lda #$00
        jsr irq_test
        lda #$01
        jsr irq_test
        lda #$3F
        jsr irq_test
        lda #$40
        jsr irq_test
        lda #$80
        jsr irq_test
        lda #$81
        jsr irq_test
        lda #$C0
        jsr irq_test
        lda #$FF
        jsr irq_test
        lda #0                  ; the DRAM watchdog: no timer, the default handler
        sta usetimer
        lda #$80
        jsr irq_test
        jmp finish

; ---- the spin loop: registers A, X, Y hold known values; a handler that returns to it must have kept them ---------------------------------------
spin:   lda startc
        sta mainc+1
        lda #0
        sta mainc
        lda #$A1
        ldx #$B2
        ldy #$C3
@s:     cmp #$A1
        bne @bad
        cpx #$B2
        bne @bad
        cpy #$C3
        bne @bad
@ok:    inc mainc
        bne @s
        inc mainc+1
        bit mainc+1
        bvc @s
        rts
@bad:   inc bad
        lda #$A1
        ldx #$B2
        ldy #$C3
        jmp @ok

clear_state:
        lda #0
        sta hit
        sta bad
        sta irqn
        ldx #8
@c:     sta e_a,x
        dex
        bpl @c
        rts

; ---- NMI selector test: A = $0100 (selector $00 is run through VINTWait, the others spin until a handler has run) -------------------------------------------------------------------------------------------------------
nmi_test:
        sta $0100
        pha
        jsr mark
        lda #0
        sta startc
        jsr clear_state
        pla
        pha
        bne @spin
        lda #$80                ; selector $00 means "inside VINTWait": the BIOS's handler unwinds VINTWait's frame, so it is tested through the call
        sta $FF
        lda #$A1
        ldx #$B2
        ldy #$C3
        jsr $E1B2
        cmp #$A1                ; VINTWait keeps A, X and Y
        bne @bad
        cpx #$B2
        bne @bad
        cpy #$C3
        beq @done
@bad:   inc bad
        jmp @done
@spin:  lda #$80
        sta PPUCTRL
        jsr spin
@done:  lda #0
        sta PPUCTRL
        sta $FF
        pla
        jmp record_entry

record_entry:                   ; the first entry's state into a "vectors" record
        lda hit
        sta pl+0
        lda e_a
        sta pl+1
        lda e_x
        sta pl+2
        lda e_y
        sta pl+3
        lda e_p
        sta pl+4
        lda e_s
        sta pl+5
        ldx #3
@s:     lda e_st,x
        sta pl+6,x
        dex
        bpl @s
        lda mainc+1
        sta pl+10
        lda #1
        ldx bad
        beq @k
        lda #0
@k:     sta pl+11
        lda $4030
        and #3
        sta pl+12               ; a timer or watchdog flag still pending
        jmp next_record

next_record:
        lda RES+3
        clc
        adc #1                  ; tag = records so far + 1
        jmp put_record

mark:                           ; RES+4 = the tag of the record the next test writes (a hang is named by it); keeps X
        lda RES+3
        clc
        adc #1
        sta RES+4
        rts

; ---- IRQ selector test: A = $0101 --------------------------------------------------------------------------------------------------------
irq_test:
        sta $0101
        pha
        jsr mark
        lda #$3C
        sta startc
        jsr clear_state
        pla
        cmp #$40
        beq @xfer
        ldx #3                  ; enabled, repeating
        ldy #0
        bcs @arm
        ldx #2                  ; selectors below $40 never acknowledge the timer: one-shot, and the next NMI (nmi2 acknowledges) ends the interrupt storm
        ldy #$80
        lda #$80
        sta $0100               ; NMI 2
@arm:   lda usetimer
        beq @nt
        lda #<TIMER_CYCLES
        sta $4020
        lda #>TIMER_CYCLES
        sta $4021
        stx $4022
@nt:    sty PPUCTRL
        cli
        jsr spin
        sei
        lda #0
        sta PPUCTRL
        sta $4022
        beq @rec
@xfer:  lda #<TIMER_CYCLES      ; selector $40: the byte-transfer handler returns to the caller of the waiting routine, as it does inside the BIOS
        sta $4020
        lda #>TIMER_CYCLES
        sta $4021
        lda #2
        sta $4022
        lda #0
        sta mainc+1
        jsr wait_irq
        sei
        lda #0
        sta $4022
        lda $4030
@rec:   lda irqn
        sta pl+13               ; IRQs seen by our own handler
        lda $0101
        sta pl+14               ; what the BIOS left in the selector
        jmp record_entry

wait_irq:
        cli
@w:     jmp @w

restore_vectors:                ; the cost probes pointed the vectors at their own handlers
        lda #<nmi1
        sta $DFF6
        lda #>nmi1
        sta $DFF7
        lda #<nmi2
        sta $DFF8
        lda #>nmi2
        sta $DFF9
        lda #<nmi
        sta $DFFA
        lda #>nmi
        sta $DFFB
        lda #<irq
        sta $DFFE
        lda #>irq
        sta $DFFF
        rts

; ---- handlers ---------------------------------------------------------------------------------------------------------------------------
.macro CAPTURE flag
        sta c_a
        stx c_x
        sty c_y
        php
        pla
        sta c_p
        tsx
        stx c_s
        lda hit
        bne @done
        lda c_a
        sta e_a
        lda c_x
        sta e_x
        lda c_y
        sta e_y
        lda c_p
        sta e_p
        lda c_s
        sta e_s
        ldx c_s
        lda $0101,x
        sta e_st
        lda $0102,x
        sta e_st+1
        lda $0103,x
        sta e_st+2
        lda $0104,x
        sta e_st+3
@done:  lda hit
        ora #flag
        sta hit
        lda c_a
        ldx c_x
        ldy c_y
.endmacro

nmi1:   CAPTURE 1
        rti
nmi2:   CAPTURE 2
        pha
        lda $4030               ; acknowledges a timer interrupt the BIOS left asserted
        pla
        rti
nmi:    CAPTURE 4
        rti
nmi_other:
        rti
irq:    CAPTURE 8
        pha
        lda $4030               ; acknowledges the timer and the watchdog
        pla
        inc irqn
        rti

; ---- cycle probes --------------------------------------------------------------------------------------------------------------------------
cycle_setup:                    ; all three NMI vectors and the IRQ vector go to the cost handlers
        lda #<cnmi
        sta $DFF6
        sta $DFF8
        sta $DFFA
        lda #>cnmi
        sta $DFF7
        sta $DFF9
        sta $DFFB
        lda #<cirq
        sta $DFFE
        lda #>cirq
        sta $DFFF
        rts

put_t:                          ; the search result into a "cycles" record
        lda lo
        sta pl+0
        lda lo+1
        sta pl+1
        jmp next_record

tarm:                           ; stop, acknowledge, reload T, start the one-shot timer
        lda #0
        sta $4022
        lda $4030
        lda tlo
        sta $4020
        lda thi
        sta $4021
        lda #2
        sta $4022
        rts

bsearch:                        ; the largest T in 1..$FFFF for which the predicate at pvec returns carry set; result in lo
        lda #1
        sta lo
        lda #0
        sta lo+1
        lda #$FF
        sta hi
        sta hi+1
@loop:  sec
        lda hi
        sbc lo
        sta dd
        lda hi+1
        sbc lo+1
        sta dd+1
        bne @go
        lda dd
        cmp #2
        bcc @done
@go:    lda dd+1
        lsr a
        sta mm+1
        lda dd
        ror a
        sta mm
        clc
        lda mm
        adc lo
        sta tlo
        lda mm+1
        adc lo+1
        sta thi
        jsr dpred
        bcc @below
        lda tlo
        sta lo
        lda thi
        sta lo+1
        jmp @loop
@below: lda tlo
        sta hi
        lda thi
        sta hi+1
        jmp @loop
@done:  rts

dpred:  jmp (pvec)

pred_call:                      ; timer, the call, the flag
        jsr tarm
        lda ca
        ldx cx
        ldy cy
        jsr ctramp
        lda $4030
        lsr a
        rts
ctramp: jsr $0000
        rts

pred_vint:                      ; one frame is waited for to line up, then one more is timed
        lda #$80
        sta $FF
        jsr $E1B2
        jsr tarm
        lda #$80
        sta $FF
        jsr $E1B2
        lda $4030
        lsr a
        rts

nmi_cost:                       ; A = $0100: dispatch cost of that selector
        sta $0100
        lda #0
        sta mode
        lda #<pred_nmi
        sta pvec
        lda #>pred_nmi
        sta pvec+1
        jsr mark
        jsr bsearch
        jmp put_t

irq_cost:
        lda #$C0
        sta $0100
        sta $0101
        lda #1
        sta mode
        lda #<pred_nmi
        sta pvec
        lda #>pred_nmi
        sta pvec+1
        jsr mark
        jsr bsearch
        jmp put_t

irq_xfer_cost:                  ; the byte-transfer selector ($40): the IRQ's cost to the landing after the transfer's RTS
        lda #$C0
        sta $0100
        lda #$40
        sta $0101
        lda #2
        sta mode
        lda #<pred_nmi
        sta pvec
        lda #>pred_nmi
        sta pvec+1
        jsr mark
        jsr bsearch
        jmp put_t

pred_nmi:                       ; arm in the vblank of one NMI, take a second NMI (or an IRQ) at once, read the flag in its first instruction
        lda #0
        sta phase
        sta PPUCTRL
        sta $4022
        lda $4030
        lda #$80
        sta PPUCTRL
@w:     lda phase
        cmp #2
        bne @w
        lda result
        lsr a
        rts

cnmi:   lda $4030               ; the first instruction: the timer flag
        sta cflag
        lda phase
        bne @p1
        lda mode
        bne @irq
        lda #0                  ; phase 0, NMI probe: the vblank flag is still set, so enabling NMIs again takes another NMI at once
        sta PPUCTRL
        lda tlo
        sta $4020
        lda thi
        sta $4021
        lda #2
        sta $4022
        lda #$80
        sta PPUCTRL
        inc phase
        rti
@irq:   lda #0                  ; phase 0, IRQ probe: arm the timer, let it interrupt the wait, read $2002 in the IRQ's first instruction
        sta PPUCTRL
        inc phase
        lda tlo
        sta $4020
        lda thi
        sta $4021
        lda #2
        sta $4022
        lda mode
        cmp #2
        beq @xfer
        cli
@spin:  lda phase
        cmp #2
        bne @spin
        sei
        lda #0
        sta $4022
        rti
@xfer:  jsr wait_irq            ; mode 2: the BIOS's transfer handler pops the interrupt frame and returns here, to the caller of the waiting routine
        lda PPUSTAT             ; the first instruction after the return: the vblank flag, the ruler (the interrupt flag is still set from the IRQ entry)
        asl a
        lda #0
        rol a
        sta result
        lda $4030               ; acknowledge the timer
        lda #0
        sta $4022
        lda #2
        sta phase
        rti
@p1:    lda cflag               ; phase 1, NMI probe
        and #1
        sta result
        lda #0
        sta PPUCTRL
        sta $4022
        lda #2
        sta phase
        rti

cirq:   lda PPUSTAT             ; the first instruction: the vblank flag, the ruler
        asl a
        lda #0
        rol a
        sta result
        lda $4030
        lda #2
        sta phase
        rti

; the call probes, in the order of the labels in records.py: Delay131, Delayms Y=1, Delayms Y=3, VINTWait (pred_vint), ReadPads, SpriteDMA, DisPFObj, Random, MemFill
probe_addr_lo:
        .byte <$E149, <$E153, <$E153, <$E1B2, <$E9EB, <$E9C8, <$E161, <$E9B1, <$EAD2
probe_addr_hi:
        .byte >$E149, >$E153, >$E153, >$E1B2, >$E9EB, >$E9C8, >$E161, >$E9B1, >$EAD2
probe_a:
        .byte 0, 0, 0, 0, 0, 0, 0, 0, 0
probe_x:
        .byte 0, 0, 0, 0, 0, 0, 0, $70, $7B           ; Random shifts three bytes from X: $70, clear of the record pointer at $10
probe_y:
        .byte 0, 1, 3, 0, 0, 0, 0, 2, $7B
NPROBES = 9

        .include "boot.inc"
