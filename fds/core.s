; SPDX-License-Identifier: MPL-2.0
; Reset, the cold and soft start, the delays and rendering switches, and the interrupt entries.
; Everything is written from public documentation only.

; ---------------------------------------------------------------------------------------------------------------------------------------
; Delays and rendering switches
; ---------------------------------------------------------------------------------------------------------------------------------------
        .segment "Delay131"
        .export Delay131
Delay131:                               ; 131 cycles from the JSR to the return, registers and the stack kept
        jmp Delay131Body                ; 3

        .segment "Delayms"
        .export Delayms
Delayms:                                ; Y milliseconds (0 = 256) of 1790 cycles each, the last one a cycle short; leaves X = Y = 0, carry clear
@ms:    ldx #198
@l:     dex
        nop
        nop
        bne @l                          ; 198 * 9 - 1
        clc                             ; the caller gets carry clear
        dey
        bne @ms
        rts

        .segment "DisPFObj"
        .export DisPFObj
DisPFObj:                               ; rendering off: both sprites and background
        lda ZP_PPUMASK
        and #$E7
RenderSet:
        sta ZP_PPUMASK
        sta PPUMASK
        rts

        .segment "EnPFObj"
        .export EnPFObj
EnPFObj:
        lda ZP_PPUMASK
        ora #$18
        FarBne RenderSet

        .segment "DisObj"
        .export DisObj
DisObj:
        lda ZP_PPUMASK
        and #$EF
        jmp RenderSet

        .segment "EnObj"
        .export EnObj
EnObj:
        lda ZP_PPUMASK
        ora #$10
        FarBne RenderSet

        .segment "DisPF"
        .export DisPF
DisPF:
        lda ZP_PPUMASK
        and #$F7
        jmp RenderSet

        .segment "EnPF"
        .export EnPF
EnPF:
        lda ZP_PPUMASK
        ora #$08
        FarBne RenderSet

; ---------------------------------------------------------------------------------------------------------------------------------------
; Interrupts: the NMI dispatch by $0100, the VINTWait pair, the IRQ dispatch by $0101 and its three handlers
; ---------------------------------------------------------------------------------------------------------------------------------------
        .segment "NMIEntry"
        .export NMIEntry
NMIEntry:                               ; the byte at $E18C is read by an emulator: this instruction is 3 bytes
        bit SEL_NMI                     ; N = bit 7, V = bit 6
        bpl @low
        bvc @ten
        jmp (GAME_NMI3)                 ; 11
@ten:   jmp (GAME_NMI2)                 ; 10
@low:   FarBvc NmiVintWait              ; 00
        jmp (GAME_NMI1)                 ; 01

        .segment "NmiVintWait"
        .export NmiVintWait
NmiVintWait:                            ; selector 00: only valid inside VINTWait, whose frame it unwinds (46 cycles with the RTS)
        lda ZP_PPUCTRL                  ; the PPUCTRL clear and the status read come first, then the frame is dropped
        and #$7F
        sta ZP_PPUCTRL
        sta PPUCTRL
        lda PPUSTAT
        pla                             ; the interrupt frame: P, PCL, PCH (not restored: I stays set)
        pla
        pla
        pla                             ; the caller's selector, saved by VINTWait
        sta SEL_NMI
        pla                             ; the caller's A: N and Z come from it
        rts                             ; to VINTWait's caller

        .segment "VINTWait"
        .export VINTWait
VINTWait:                               ; wait for the next vertical blank NMI, then NMIs are off again; A, X and Y are kept (28 cycles to the PPUCTRL write)
        pha
        lda SEL_NMI
        pha
        lda #$00
        sta SEL_NMI
        lda ZP_PPUCTRL
        ora #$80
        sta ZP_PPUCTRL
        sta PPUCTRL
@w:     bne @w                          ; one instruction, 3 cycles a turn: the NMI handler of selector 00 unwinds this frame

        .segment "IrqEntry"
        .export IrqEntry
IrqEntry:                               ; the IRQ vector's target: the dispatcher is inline. Selector $C0 costs 14 cycles to the game's vector (4 + 3 + 2 + 5)
        bit SEL_IRQ                     ; N = bit 7, V = bit 6
        FarBmi IrqHi                    ; 1x: the second level
        FarBvc IrqSkipBytes             ; 00nnnnnn: skip; 01 falls into the transfer right behind

        .segment "IrqTransfer"
        .export IrqTransfer
IrqTransfer:                            ; selector 01: the byte is read at +11 from IrqEntry and written to $4024 at +15, the caller resumes at +36
        ldx FDS_READDATA                ; X = A = the byte at return: a loader holds no X over the wait
        stx FDS_WRITEDATA
        pla
        pla
        pla                             ; the interrupt frame is dropped: the return goes to the caller of the routine that waits
        txa
        rts

        .segment "IrqSkipBytes"
        .export IrqSkipBytes
IrqSkipBytes:                           ; selector 00nnnnnn: one byte of the n to skip
        pha
        lda SEL_IRQ
        beq @e
        dec SEL_IRQ
        nop                             ; the byte is read 2 cycles later: the skipped name bytes come 187 apart
        lda FDS_READDATA
@e:     pla
        rti

        .segment "IrqHi"
        .export IrqHi
IrqHi:                                  ; 10 acknowledge and delay, 11 the game's vector
        FarBvc IrqAckDelay              ; 10; 11 falls through, the branch not taken
        jmp (GAME_IRQ)

        .segment "IrqAckDelay"
        .export IrqAckDelay
IrqAckDelay:                            ; selector 10: acknowledge the timer and the watchdog, then the 131-cycle refresh delay
        pha
        lda FDS_STATUS
        jsr Delay131
        pla
        rti

        .segment "ResetEntry"
        .export ResetEntry
ResetEntry:                             ; the reset entry: a game that resets by jumping here
        jmp Reset

        .segment "HIGH"
Delay131Body:                           ; 116 cycles of delay for the JSR (6) + JMP (3) + RTS (6) around it: 131 in all
        pha
        lda #20
        sec
@l:     sbc #1
        bne @l
        nop
        nop
        nop
        nop
        nop
        pla
        clc                             ; the routine returns with the carry clear (a borrow ended its loop)
        rts

; ---------------------------------------------------------------------------------------------------------------------------------------
; Reset
; ---------------------------------------------------------------------------------------------------------------------------------------
        .segment "LOW"
        .byte $00                       ; the window's first byte reads $00 (a game that sums the window sees it); the reset entry sits at $E001
Reset:
        sei
        cld
        CyclePad RESET_PAD
        ldx #$FF
        txs
        lda #$10
        sta PPUCTRL                     ; NMIs off, background patterns at $1000
        lda #$06
        sta PPUMASK                     ; rendering off
        ldx #2                          ; the PPU's warm-up: two vertical blanks
@vb:    lda PPUSTAT
        bpl @vb
        dex
        bne @vb
        lda #$00
        sta FDS_TIMER_CTRL              ; timer off, its reload value kept
        sta FDS_IOENABLE
        lda #$83
        sta FDS_IOENABLE                ; disk I/O, sound and the watchdog on, for good
        lda #$00
        sta ZP_4016
        sta JOY1
        sta ZP_SCROLLY
        sta ZP_SCROLLX
        lda #$2E
        sta ZP_4025
        sta FDS_CONTROL                 ; motor stopped, vertical arrangement
        lda FDS_STATUS                  ; acknowledge what a drive that was running left (the byte-transfer flag)
        lda #$FF
        sta ZP_4026
        sta FDS_EXTOUT
        lda #$00
        sta SQ_DMC_FREQ
        lda #$C0
        sta JOY2                        ; APU frame counter: 5-step, no IRQ
        lda #$0F
        sta APUSTAT
        lda #$80
        sta FDS_VOLUME
        lda #$E8
        sta FDS_ENVSPEED
        lda #$06
        sta ZP_PPUMASK
        lda #$10
        sta ZP_PPUCTRL
        ldx #$FF
        txs
        lda RESET_FLAG
        cmp #$35
        bne Cold
        lda RESET_TYPE
        cmp #$53
        beq Soft
        cmp #$AC
        bne Cold
Soft:                                   ; a soft reset: the selectors, the type, the scroll, then the game
        lda #$C0
        sta SEL_NMI
        lda #$80
        sta SEL_IRQ
        lda #$53
        sta RESET_TYPE
        CyclePad PHASE_CYCLES
        jsr SetScroll                   ; leaves A = $10 (the PPUCTRL mirror), X is $FF, Y untouched
        sec
        cli
        jmp (GAME_RESET)

Cold:                                   ; a first start: clear page zero ($01-$F8), set the buffers and selectors, show the title, load the boot files
        lda #$00
        ldx #$F8
@zp:    sta $00,x
        dex
        bne @zp
        lda #$7D
        sta VRAMBUF
        lda #$00
        sta VRAMBUF+1
        lda #$FF
        sta VRAMBUF+2
        lda #$C0
        sta SEL_NMI
        lda #$80
        sta SEL_IRQ
@boot:  lda FDS_DRIVE
        lsr
        bcc @in
        jsr ShowInsert                  ; no disk: the prompt, until one is in
@in:    jsr BootTitle                   ; the animation and its hold: the whole brand length, NMIs off
        bcs @boot                       ; the disk came out during it: the prompt, then the animation again
        lda #FE_LOAD
        sta ZP_PPUMASK
        jsr BootLoadFiles               ; A = 0 or the error that stopped it
        beq @loaded
        jsr ShowError                   ; its number, until the disk is taken out
        lda #$00
        sta RESET_FLAG                  ; the whole reset path again: the cold one
        jmp Reset
@loaded:
        lda PPUSTAT                     ; nametable 2 is left filled with tile $24 (a game can observe it)
        lda #$28
        sta PPUADDR
        lda #$00
        sta PPUADDR
        lda #$24
        ldx #$00
@fill:  sta PPUDATA
        dex
        bne @fill
        lda #$C0
        sta SEL_NMI
        lda #$80
        sta SEL_IRQ
        lda #$2F
        sta ZP_4025
        sta FDS_CONTROL
        lda #IDLE_MASK                  ; the display is on while the hand-off waits, then off again ($FE is $0E in the idle and $06 at the hand-off)
        sta ZP_PPUMASK
        sta PPUMASK
        jsr BootHold                    ; the hold: HANDOFF_FRAMES vertical blanks
        ldx #PHASE_D1_X
@d1:    dex
        bne @d1                         ; PHASE_D1 cycles: the display goes off about 1,238 cycles after the last NMI
        lda #$06
        sta ZP_PPUMASK
        sta PPUMASK
        ldy #PHASE_D2_Y
        jsr Delayms
        ldx #PHASE_D2_X
@d2m:   dex
        bne @d2m                        ; PHASE_D2 cycles: the hand-off comes 49,844 cycles after the last NMI, with the display off for the last 48,606
        lda #$35                        ; the warm-restart marker, only now: until the hand-off a reset starts the boot again
        sta RESET_FLAG
        lda #$AC
        sta RESET_TYPE
        ldx #$FF
        txs
        CyclePad PHASE_CYCLES
        nop                             ; the hand-off's in-frame cycle
        jsr SetScroll
        ldx #$00
        ldy #$FF
        lda #$10
        clc
        clv
        cli
        jmp (GAME_RESET)
