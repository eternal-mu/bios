; SPDX-License-Identifier: MPL-2.0
; Bodies that live in the free bytes behind a pinned entry. Included last, so that each segment's pinned entry stays at its start.

        .segment "GetDiskInfo"

AddStringRow:
        AddStringBody 13, 2, 4, 20, 29, 1, 0

        .segment "FetchArgsProtect"     ; behind the entry's jump
; A = high address, X = low address, then the pointer: a byte with the rows in its high nibble and the width in its low (0 is 16 of them, i.e. 256), and the rows'
; text, put as strings one nametable row apart. 119 cycles and 120 + 41 * width a row, one more for each text byte read across a page.
PrepareStringsBody:
        sta $03
        stx $02
        tsx                             ; FetchDirectPtr in line, the same reads and the same $05/$06: its JSR and RTS are what there is no time for
        lda $0101,x
        sta $05
        lda $0102,x
        sta $06
        ldy #$01
        lda ($05),y
        sta $00
        iny
        lda ($05),y
        sta $01
        lda $05
        clc
        adc #$02
        sta $0101,x
        lda $06
        adc #$00
        sta $0102,x
        CyclePad 5
        ldy #$00
        lda ($00),y
        and #$0F
        sta $04
        lda ($00),y
        lsr
        lsr
        lsr
        lsr
        pha                             ; the rows left, on the stack (0 is 256)
        iny                             ; the text index (the size byte is the first): it runs on from row to row
@r:     jsr AddStringRow
        bcs @bad
        tsx
        dec $0101,x
        bne @r
        .assert .hibyte(@r) = .hibyte(*), lderror, "PrepareVRAMStrings: the row loop must sit in one page"
        dey                             ; Y = the index of the last text byte
        pla
        ldx $0301
        lda #$FF
        rts
@bad:   pla                             ; did not fit: A = 1, C = 1, X = $0301, back to the caller at once
        lda #$01
        rts

        .segment "VRAMStructWrite"

UoNotDrawn:                             ; a positive render flag: A = it, X = $40, Y = 0, N, V, Z and C clear
        PadN 43
        lda ($00),y
        clc
        clv
        ldx #$40
        rts

Uo3Row: tya                             ; UploadObject's pass 1 past the OAM page
        sta $0300,x
        cmp #$F4
        beq @hold
        clc
        adc #$08
        tay
@hold:  lda $09
        sta $0302,x
        lda $08
        sta $0303,x
        lda $06
        clc
        adc $02
        sta $02
        lda $03
        adc #$00
        sta $03
        inc $0B
        txa
        clc
        adc #$04
        tax
Uo3Next:
        dec $0A
        bne Uo3Row
        lda $08
        clc
        adc #$08
        sta $08
        dec $05
        beq @done
        ldy $07
        lda $04
        sta $0A
        jmp Uo3Row
@done:  jmp UoTiles

        .segment "HIGH"                 ; behind the boot code: nothing moves

Uo01:   ldy #$0A                        ; flags 01: the columns in order, each from its last slot up
        lda ($00),y
        and #$0F
        sta $05
        lda $04
        sta $0B
        asl
        asl
        tay
        adc $0C
        tax                             ; one past the first column's last slot
        tya
        asl
        sta $0A                         ; 8 x rows from one column's top slot to the next one's end
        ldy $03
        beq @s
        ldy #$00
        PadA 7
        jmp UoFbFirst
@s:     lda $02
        tay
        PadA 14
        jmp UoEsFirst

        .segment "WriteFile"

; LoadFiles' second attempt: the motor stopped by the failure, the whole start again (512 ms idle, the start, 150 ms, then the ready wait, 197 ms and 70 ms).
LoadSecond:
        dec T_TRY
        jsr MayRetry
        bcc @fail
        jsr DrvPre
        jsr LoadAgain
        beq @good
@fail:  dec T_TRY
        jmp LoadDone
@good:  jmp LoadGood
LoadAgain:                              ; a whole pass with the motor start and the waits
        tsx
        stx T_SP
        jsr DrvCore0
        jmp LoadWait

; A disk call takes over the IRQ selector: every disk routine saves it on the stack and puts it back. SaveScratch leaves that byte under its return (A, X, Y
; lost); PutBack or RestoreHelper takes it off again.
        .segment "WriteFile"

SaveScratch:
        PadN 21                         ; the first drive write's place behind the call's entry
        pla
        tax
        pla
        tay
        lda SEL_IRQ
        pha
        tya
        pha
        txa
        pha
        rts

        .segment "DriveTail"

; WriteFile's end: the file number and the flags, then the scratch goes back.
WriteDone:                              ; X = the code. Success leaves the file number in $06 and $FF in $09, the carry clear
        txa
        bne @e
        lda T_TRY
        sta T_COUNT
        lda #$FF
        sta T_MATCH
        lda #$00
        clc
@e:     jmp CallEnd

        .segment "VRAMStructWrite"

; The first boot's own entry into the passes (X = 3): nothing to give back to a game yet, so no save of the stack page, and the hand-off keeps its cycle.
BootCore:
        lda SEL_IRQ
        pha
        stx T_TRY
        lda #$00
        sta T_LOADED
        jsr LoadPass
        beq @good
        dec T_TRY                       ; the second attempt, as LoadSecond makes it
        jsr DrvPre
        jsr LoadAgain
        beq @good
        dec T_TRY
        beq @ok                         ; both passes failed: the carry is the last error's
@good:  jsr DrvStop
        lda #$00
        clc
@ok:    tax
        pla
        sta SEL_IRQ
        ldy T_LOADED
        cli
        bit VMark
        txa
        rts

        .segment "WriteVRAMBuffer"

; WBegin's gap and gate. The gap byte is stored before the gate, which goes up with the byte IRQ off for 33 cycles; the first byte time then takes the start mark.
GateUp:
        ldy #9
        jsr Delayms
        PadN 23
        ldx #250                        ; 1,754 cycles: with the JMP here and the second write, 1,790 more than Delayms(9) before the IRQ goes on
@p:     dex
        nop
        bne @p
        .assert .hibyte(@p) = .hibyte(*), lderror, "GateUp: the pad loop must sit in one page"
        lda $00
        lda #$00
        sta FDS_WRITEDATA
        lda ZP_4025
        and #$08
        ora #CTL_WRITE|$40
        sta FDS_CONTROL
        PadN 23
        bit a:$0000                     ; 4 cycles. Nothing reaches $4024 from the gate to the first byte time: a byte stored here goes out ahead of the start mark
        ora #$80
        sta FDS_CONTROL
        sta a:ZP_4025                   ; the re-arm's value (PutW, WEnd)
        jmp WArmed

WaitTickCrc:                            ; WaitTick and 20 cycles more, carry kept
        jsr WaitTick
        CyclePad 8
        rts

        .segment "PrepareVRAMStrings"

; ---- in the room behind pinned entries: what the drive code only reaches by a call ----
        .segment "LoadFiles"

; A = a failed pass's code. C set: the call makes the second attempt. C clear (and Z, to A): it does not, for the count check's $31, a protected disk, or a disk
; found missing on entry. X is lost.
MayRetry:
        cmp #$31
        beq @final
        cmp #$03
        beq @final
        cmp #$01
        bne @again
        ldx a:T_BLK
        inx
        beq @final
@again: sec
        rts
@final: clc
        tax
        rts

GetCountRaw:                            ; a pass: $06 = the file count
        tsx
        stx T_SP
        jsr DrvStart0
        jsr ReadInfo
        jsr ReadCount
        jsr DrvStop
        lda #$00
        rts

PutCountPass:                           ; a pass: the count in $0D is written
        tsx
        stx T_SP
        jsr DrvStart0
        jmp WriteCountBody

        .segment "CheckDiskHeader"

CheckProtect:
        lda FDS_DRIVE
        and #$04
        beq @ok
        lda #$03
        jmp Fail
@ok:    rts

        .segment "LoadFileData"

WriteCountRaw:                          ; A = the new count: the disk is checked against ($00) and the file amount block is rewritten (inside a session: the core start)
        sta $0D
        sta T_COUNT
        jsr DrvCore0
        jsr WriteCountBody
        jmp WReading

WriteCountFull:                         ; the same as the call that starts the session (SetFileCount, SetFileCount1): the whole motor start
        sta $0D
        sta T_COUNT
        jsr DrvStart0
WriteCountBody:
        jsr CheckProtect
        jsr ReadInfo
        lda $0D
        jmp PutCount

        .segment "ReadKeyboard"

PutCount:                               ; A = the count: the file amount block, written where the head is (behind the info block)
        pha
        PadN WPAD_COUNT                 ; it follows the read info block: the gate comes that much later than behind a written one
        lda #$02
        jsr WBegin
        pla
        jsr PutW
        jmp WEnd

        .segment "VRAMFill"

; WriteFile's and AppendFile's write pass.
WritePass:
        tsx
        stx T_SP
        jsr DrvCore0
        jsr SpinWait
        jsr CheckProtect
        jsr ReadInfo
        lda T_TRY
        cmp #$FF
        beq WpAppend
        jsr PutCount                    ; a given file number: the count becomes it before the file is written
        jsr WReading
        lda T_TRY
        beq WpFirst                     ; number 0: the header follows the count at once
        jmp WpSkip
WpAppend: jsr ReadCount                   ; an append goes behind the files the count names, and writes no count first
        lda T_COUNT
        sta T_TRY
WpSkip: sta T_COUNT
        jsr SkipFiles
        PadN WPAD_HEADER                ; the header follows a block that was read
WpHeader: jsr WriteHeader
        jmp WpData
WpFirst: sta T_COUNT
        PadN WPAD_FIRST
        jmp WpHeader

        .segment "ReadPads"

DrvHalt:                                ; the motor stops with one write, the shadow keeps it
        lda ZP_4025
        and #$08
        ora #CTL_IDLE|$01
        sta ZP_4025
        sta FDS_CONTROL
        rts

DrvLast:                                ; how a disk call ends: one write, the shadow, which stops the motor; no write follows it. The pad
        PadN 9                          ; keeps the write and the return at their cycles (it may take A)
        lda ZP_4025
        and #$08
        ora #CTL_IDLE|$01
        sta ZP_4025
        sta FDS_CONTROL
        rts

        .segment "ReadDownExpPads"

WReading:                               ; behind a written block, before anything is read: the IRQ back on
        lda FDS_STATUS
        cli
        lda #$01                        ; the written block was the count: what is read next follows the info block (BeginBlock)
        sta a:T_BLK
        rts

        .segment "UploadObject"

WpData:                                 ; the write pass's end: the file's data, then the stop
        jsr WriteData
        lda FDS_STATUS
        cli
        PadN 25                         ; the motor bit stops 974 cycles after the last block's CRC enable
        jsr DrvHalt
        PadN 4                          ; and the verify's first write comes 64 later
        lda #$00
        rts

        .segment "DriveTail"

HiddenEnd:                              ; an appended file hidden again: CallEnd with the write-back's stop (X = the code)
        PutBack
        jmp HiddenStop

        .segment "ReadOrDownVerifyPads"

HiddenStop:
        cli
        jsr DrvLast
        txa
        tsx
        dex
        dex
        dex
        stx T_SP                        ; $04 = the caller's S - 5, as every call leaves it
        tax
        CyclePad 3
        bit VMark
        txa
        rts

        .segment "WriteFile"


; ---- more of the block loader (disk.s), in free bytes: its own segments and HIGH are full. Kept last in this file, so that nothing before them in a segment moves ----
        .segment "GetDiskInfo"          ; free bytes: the loader's segment is full
ReadInfoCopy:                           ; the ten Disk ID bytes to the buffer at ($00)
        ldx #$01
        jsr BeginBlock
        jsr InfoHead
        jmp InfoCopy
        .segment "CheckDiskHeader"
ReadInfoDrop:
        ldx #$01
        jsr BeginBlock
        jsr InfoHead
        ldy #$00
        jmp InfoDrop
        .segment "ReadKeyboard"         ; free bytes: the loader's segment is full
ReadHeaderCopy:                         ; the ID and the name also to ($00)
        ldx #$03
        jsr BeginBlock
        jsr HeaderHead
        jsr PutDest
        lda #8
        pha
@n:     jsr GetByte
        jsr PutDest
        tsx
        dec $0101,x
        bne @n
        pla
        jmp HeaderFields
; The wait before a block's code byte is 5 ms less what the code between the CRC bytes and there costs (the next block's first byte comes 9,285 cycles after the
; info block's second CRC byte, 9,284 after the file amount block's, 9,273 after a header's, 9,288 after data), so the trim is chosen by the block before and the
; block wanted. The block before is known from the one wanted, but before a header, where it is the count or a data block and $07 still says which. A program
; that calls SkipFiles itself may have left anything there.
        .segment "WriteFile"            ; free bytes: HIGH has none
TrimIndex:                              ; X = the block code wanted, kept, and stored in $07
        lda PrevBlock-1,x
        bpl @known
        lda a:T_BLK
        cmp #$05
        bcc @known
        lda #$02
@known: asl
        asl
        stx a:T_BLK
        adc a:T_BLK                     ; C is clear: the code shifted was 4 at most
        rts
PrevBlock:                              ; by the block code wanted: the block before it ($80: look in $07)
        .byte 0, 1, $80, 3
