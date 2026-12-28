; SPDX-License-Identifier: MPL-2.0
; A program's own disk code: it fetches its pointers through FetchArgs (or FetchArgsProtect), which leave in $04 the level an error unwinds to, then calls
; CheckDiskHeader and GetNumFiles, then per file WaitBlock, FileMatchTest and LoadFileData, and stops the motor itself (DriveTail). These routines start the
; motor at most once, leave it running and leave $04 as the program's. The pinned entries are in disk.s; the rest is in free bytes all over, so every part
; names its segment.

; ---- $E3E7 and $E3EA ----
; Called from a routine R whose caller's JSR is followed by one or two little-endian words: A = $FF takes two ($00/$01 and $02/$03), any other A one ($00/$01,
; and $02 = A). R's caller resumes behind them. Back in R: A = 0 (Z), Y = the bytes passed over, X = 1 with C set ($E3E7) or 3 with C clear ($E3EA), I and V as
; they came. With no disk (A = X = 1), or through $E3EA a protected one (A = X = 3), R is left: A = the code, Y = $0E, I clear, at R's caller.
        .segment "GetDiskInfo"
ArgsRead:
        php
        jsr ReadArgs
        ldx #$01
        jmp ArgsCheck

        .segment "SetNumFiles"
ArgsWrite:
        php
        jsr ReadArgs
        ldx #$03
        jmp ArgsCheck

        .segment "UploadObject"
ArgsCheck:
        lda FDS_DRIVE
        lsr
        bcs @none
        cpx #$03
        bne @ok
        and #$02                        ; write protection, one bit down
        bne @out
@ok:    jmp ArgsOk
@none:  ldx #$01
@out:   plp
        pla                             ; R's own return: its caller is next
        pla
        ldy #$0E
        cli
        txa
        rts

        .segment "WriteVRAMBuffer"
ArgsOk:
        plp
        txa
        eor #$02
        lsr                             ; C: set for X = 1, clear for X = 3
        lsr
        lda #$00
        rts

        .segment "AdjustFileCount"
ReadArgs:                               ; behind a PHP: $04 = S - 1 of the entry, $05/$06 = R's caller's return address as it was, then the words
        sta $02
        tsx
        inx
        inx
        stx T_SP
        ldy #$02
        cmp #$FF
        bne @n
        ldy #$04
@n:     lda $0104,x
        sta $05
        lda $0105,x
        sta $06
        tya
        clc
        adc $05
        sta $0104,x
        lda $06
        adc #$00
        sta $0105,x
        tya
        pha
@w:     lda ($05),y
        sta a:$FFFF,y                   ; the address wraps: $00 up
        dey
        bne @w
        pla
        tay
        rts

; ---- FileMatchTest ($E4A0): behind WaitBlock of a header. Reads the number, the ID to $07 and the name, which the skip interrupt drops while the list is
; searched; the head is left before the load address, the transfer selected and I set, so the next byte waits for LoadFileData. ----
        .segment "DriveTail"
FileMatchRead:
        jsr HeaderHead
        lda #8
        sta SEL_IRQ
        cli
        jsr MatchId
        jmp MatchEnd

        .segment "ReadDownExpPads"
MatchEnd:
@w:     lda SEL_IRQ
        bne @w
        lda #$40
        sta SEL_IRQ
        sei
        lda T_MATCH
        rts

; ---- the low-level calls of a program's loop: each runs with its own level in $04, so that the selector is put back after an error too, and leaves through
; RestoreHelper, which gives $04 back and, on an error, unwinds to it. ----
        .segment "CheckDiskHeader"
CheckDiskHeaderCall:                    ; starts the motor, reads and checks the info block, and leaves the motor running
        lda T_SP
        pha
        jsr SaveScratch
        jsr @c
        jsr RestoreHelper
        sei                             ; what it leaves: A = $20, X = 1, V and I set, the rest clear
        clc
        bit VMark
        ldx #$01
        lda #$20
        rts
@c:     tsx
        stx T_SP
        jsr DrvStart0
        jsr ReadInfo
        ldx #$00
        rts

        .segment "VRAMFill"
GetNumFilesCall:
        lda T_SP
        pha
        jsr SaveScratch
        jsr GetNumFilesBody
        jmp GetNumFilesEnd

        .segment "GetVRAMBufferByte"
GetNumFilesEnd:
        jsr RestoreHelper
        ClearCarryRet
        lda #$00
        tax
        rts

        .segment "GetDiskInfo"
GetNumFilesBody:                        ; on from where the head is; with the drive not ready (stopped, or no disk), the start first and the info block again
        tsx
        stx T_SP
        lda FDS_DRIVE
        and #$02
        beq @on
        jsr DrvCore
        jsr ReadInfoDrop
@on:    jsr ReadCount
        ldx #$00
        rts

        .segment "SetFileCount"
SetNumFilesCall:                        ; A = the count
        sta $0D
        lda T_SP
        pha
        jsr SaveScratch
        jsr @c
        jsr RestoreHelper
        lda ZP_4025                     ; what the stop left in A
        and #$FE
        rts
@c:     tsx
        stx T_SP
        lda $0D
        jsr WriteCountRaw
        jsr DrvStop
        ldx #$00
        rts

        .segment "WriteFile"
RestoreHelper:                          ; under the return: the selector, then the program's $04. X = 0 or the code; Y kept, $0A/$0B lost
        pla
        sta $0A
        pla
        sta $0B
        pla
        sta SEL_IRQ
        pla
        sta T_SP
        jmp RestoreEnd

        .segment "AdjustFileCount"
RestoreEnd:                             ; success: back with A = 0; an error unwinds as Fail does (the motor is stopped already)
        txa
        beq @ok
        jmp Unwind
@ok:    lda $0B
        pha
        lda $0A
        pha
        txa
        rts
