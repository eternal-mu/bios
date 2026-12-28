; SPDX-License-Identifier: MPL-2.0
; The disk calls and the drive engine.
;
; The drive protocol is this BIOS's own. Reading: rewind with $4025 = $26 (motor stopped), start with $25 (scan, read mode), wait until $4032 says ready, then per block
; raise CRC enable and the byte IRQ ($E5) and take every byte through the transfer IRQ ($0101 = $40: IrqTransfer returns the byte to the caller of GetByte); after the data raise the CRC
; transfer bit ($F5), take the two CRC bytes the same way, check $4030 bit 4, and drop bits 7, 6 and 4 again. A block's work stays well inside one gap, so a byte-exact drive keeps its place.
; Writing: switch to write mode ($21) in the gap after a block, raise the gate and send the mark, the block and (bit 4) the CRC bytes, each when $4030 says a byte went out.
;
; An error leaves through Fail: the drive is stopped, the stack goes back to the level kept in $04 at the entry of the public call and the routine returns A = the code.
; Temporaries: see regs.inc (T_*). T_LOADED holds the files matched. The info and header loaders have one entry for each thing done with their bytes.

; ---------------------------------------------------------------------------------------------------------------------------------------
; Pinned slots
; ---------------------------------------------------------------------------------------------------------------------------------------
        .segment "DriveTail"
        .export DriveTail
DriveTail:                              ; the tail of a drive routine, called by games: X is cleared whatever it was, the control byte comes from the
        ldx #$00                        ; shadow and goes to the register, A = 0 on return with interrupts enabled (the stack stays where it is)
        lda ZP_4025
        and #$09
        ora #$26
        sta ZP_4025
        sta FDS_CONTROL
        cli
        txa
        rts

        .segment "LoadFiles"
        .export LoadFiles
LoadFiles:
        jmp LoadFilesBody

        .segment "AppendFile"
        .export AppendFile
AppendFile:
        lda #$FF                        ; the position: the end of the disk; continues into WriteFile

        .segment "WriteFile"
        .export WriteFile
WriteFile:
        jmp WriteFileBody

        .segment "CheckFileCount"
        .export CheckFileCount
CheckFileCount:
        jmp CheckFileCountBody

        .segment "AdjustFileCount"
        .export AdjustFileCount
AdjustFileCount:
        jmp AdjustFileCountBody

        .segment "SetFileCount1"
        .export SetFileCount1
SetFileCount1:
        jmp SetFileCount1Body

        .segment "SetFileCount"
        .export SetFileCount
SetFileCount:
        jmp SetFileCountBody

        .segment "GetDiskInfo"
        .export GetDiskInfo
GetDiskInfo:
        jmp GetDiskInfoBody
DrvStopWrites:                          ; DrvStop's two writes: A has the motor bit set
        sta FDS_CONTROL
        and #$FE
        sta FDS_CONTROL
        rts

        .segment "CheckDiskHeader"
        .export CheckDiskHeader
CheckDiskHeader:
        jmp CheckDiskHeaderCall

        .segment "GetNumFiles"
        .export GetNumFiles
GetNumFiles:
        jmp GetNumFilesCall

        .segment "SetNumFiles"
        .export SetNumFiles
SetNumFiles:
        jmp SetNumFilesCall

        .segment "FileMatchTest"
        .export FileMatchTest
FileMatchTest:                          ; a program's own loop, behind the wait for a header block: reads the header up to the address (loop.s)
        jmp FileMatchRead
MatchId:                                ; the file ID in $07 against the list at ($02): $09 = 0 matched, $FF not; $0E counts the matches
        ldy #$00
        lda ($02),y
        cmp #$FF
        bne @list
        lda T_BOOT                      ; an empty list: every ID up to the boot read file code
        cmp T_ID
        bcs @yes
        bcc @no
@list:  lda ($02),y
        cmp #$FF
        beq @no
        cmp T_ID
        beq @yes
        iny
        cpy #20
        bne @list
@no:    lda #$FF
        sta T_MATCH
        rts
@yes:   lda #$00
        sta T_MATCH
        inc T_LOADED
        rts

; a program's own disk code (the rest is in loop.s): its inline pointers, the data of the file matched and the wait for a block
        .segment "FetchArgs"
        .export FetchArgs
FetchArgs:
        jmp ArgsRead

        .segment "FetchArgsProtect"
        .export FetchArgsProtect
FetchArgsProtect:
        jmp ArgsWrite

; ---- $E68F: A = the block code expected. The motor runs and the head is in the gap before the block: the same block start as everywhere. A wrong code is error
; $21 + A, unwound through $04; else A = the code, X = Y = $21 + it, the byte interrupt stays up (I set). ----
        .segment "WaitBlock"
        .export WaitBlock
WaitBlock:
        tax
        jsr BeginBlock                  ; leaves $07 = the code
        clc
        adc #$21
        tax
        tay
        lda a:T_BLK
        rts

; ---- $E4F9: behind FileMatchTest. The address to $0A/$0B and the size to $0C/$0D, the header's end, the data block: loaded as LoadFiles loads it ($09 = 0),
; else read and dropped. After a load $0A/$0B point past the last byte and $0C/$0D are $FFFF. ----
        .segment "LoadFileData"
        .export LoadFileData
LoadFileData:
        ldy #$00
@f:     jsr GetByte
        sta a:T_DEST,y
        iny
        cpy #4
        bne @f
        jsr GetByte                     ; the type
        tay
        jsr EndBlock
        sty a:SEL_IRQ                   ; where LoadData takes it from
        lda T_MATCH
        bne @drop
        clc                             ; the end, for afterwards: a load to the PPU does not move $0A
        lda T_DEST
        adc T_SIZE
        pha
        lda T_DEST+1
        adc T_SIZE+1
        pha
        jsr LoadData
        pla
        sta T_DEST+1
        pla
        sta T_DEST
        lda #$FF
        sta T_SIZE
        sta T_SIZE+1
        bne @done
@drop:  jsr SkipData
@done:  lda #$00
        rts

        .segment "SkipFiles"
        .export SkipFiles
SkipFiles:                              ; $06 files: read their headers and skip their data (the head is after the file amount block or a file)
@l:     lda T_COUNT
        beq @e
        dec T_COUNT
        jsr ReadHeader
        CyclePad 4
        jsr SkipData
        jmp @l
@e:     rts

; behind SkipFiles, up to the next pin
VMark:  .byte $40                       ; BIT on it sets V

; A file header: ID to $07 (and, copying, the ID and name to ($00)), the load address to $0A/$0B, the size to $0C/$0D, the type to Y.
; The cadence of the name is eight bytes through the skip handler (selector 8: it reads and drops them, about 187 cycles apart), and a $4025 write comes before each of the four
; fields (GetField: the write restarts the byte timer, so those reads come about 239 cycles apart). Copying (GetDiskInfo) keeps the name, so it reads it byte by byte.
HeaderHead:                             ; behind the block code: the file number and the ID
        CyclePad HDR_ID_PAD
        jsr GetByte                     ; the file number
        jsr GetByte
        sta T_ID
        rts
; ---- behind $E4F9 (LoadFileData, loop.s, stands at its start) ----
        .segment "LoadFileData"
; The first boot's load, in free bytes behind a pinned entry: the pinned gaps hold the code the HIGH region has no room for.
; The motor starts the moment the animation ends (the 512 ms idle is part of the time before the load, not added to it); 150 ms later the
; drive-start's battery check ($4026 written, $4033 read), then DrvStart's rewind and second motor start begin the load.
BootLoadFiles:                          ; the first boot: every field of the Disk ID is any but side and disk number (0), the list is empty
        lda #<BootDiskId
        sta $00
        lda #>BootDiskId
        sta $01
        lda #<BootList
        sta $02
        lda #>BootList
        sta $03
        ldy #BOOT_PAD_MS                ; the frame phase of the load: the first byte IRQ comes at its documented place in the frame
        jsr Delayms
        ldx #BOOT_PAD_X1
@p1:    dex
        bne @p1
        ldx #BOOT_PAD_X2
@p2:    dex
        bne @p2
        nop                             ; 23,0xx + 2: the first IRQ at in-frame 6,076
        lda ZP_4025
        and #$08
        ora #CTL_IDLE|$01               ; the motor bit set ($27) ...
        sta ZP_4025
        sta FDS_CONTROL
        and #$08
        ora #CTL_SCAN                   ; ... then the transfer reset cleared ($25)
        sta ZP_4025
        sta FDS_CONTROL
        ldy #150
        jsr Delayms
        lda ZP_4026                     ; the battery check: $4026 written ($FF), $4033 read; DrvStart tests the bit again and fails with code 2
        sta FDS_EXTOUT
        lda FDS_EXTIN
        ldx #$03                        ; the first pass counts T_TRY down from 3: it waits 197 ms and 70 ms once the drive is ready
        jmp BootCore
; The info block: the string, the ten Disk ID bytes against ($00) ($FF skips one) or copied to ($00) or dropped, the boot read file code to $05.
InfoHead:                               ; behind the block code: the disk string. Each entry starts the block itself: a call in front of BeginBlock would move its writes
        ldy #$00
InfoString:
        jsr GetByte
        CyclePad STR_PAD
        cmp HvcString,y
        bne InfoBad
        iny
        cpy #14
        bne InfoString
        CyclePad STR_END_PAD
        rts
ReadInfo:                               ; the ten Disk ID bytes against ($00)
        ldx #$01
        jsr BeginBlock
        jsr InfoHead
        ldy #$00
        nop                             ; the first compared byte's wait is reached 10 cycles behind the string
InfoCmp:
        jsr GetByte                     ; X = A = the byte
        lda ($00),y
        cmp #$FF
        beq InfoSkip
        sta T_CMP
        cpx T_CMP
        beq InfoMatch
        lda IdErrors,y
        jmp Fail
InfoMatch:
        CyclePad CMP_PAD                ; a compared byte is read-to-wait 70, a skipped one as IdPad and IdSkip give
IdNext:                                 ; plain labels in ReadInfo: IdSkip comes back here from another segment
        iny
        cpy #10
        bne InfoCmp
        beq InfoTail
InfoSkip:
        jmp IdSkip
        .res 5                          ; what follows keeps its address
InfoDrop:
        jsr GetByte
        iny
        cpy #10
        bne InfoDrop
        beq InfoTail
InfoCopy:
        lda #10
        pha                             ; the count waits on the stack (the transfer returns X = the byte)
InfoByte:
        jsr GetByte
        jsr PutDest
        tsx
        dec $0101,x
        bne InfoByte
        pla
InfoTail:
        jsr GetByte
        sta T_BOOT
        ldy #30
InfoLast:
        jsr GetByte
        dey
        bne InfoLast
        CyclePad LAST_INFO_PAD
        jmp EndBlock
InfoBad:
        lda #$21
        jmp Fail

; The block end: the first CRC byte comes 171 cycles after the last data byte (no pad), is followed by the end-of-head test (error $28) and the $FD write; the second comes 217 after
; (the 46-cycle check between them), then the CRC verdict (error $27), $2D with the gate down, a read of $4032, and the next block's 5 ms wait in BeginBlock. It sits in a gap behind a pinned entry.
EndBlock:
        jsr GetByte                     ; CRC byte 1
        lda FDS_STATUS
        and #$40
        bne @eoh
        lda ZP_4025
        and #$08
        ora #$F5                        ; CRC transfer on
        sta ZP_4025
        sta FDS_CONTROL
        jsr GetByte                     ; CRC byte 2
        lda FDS_STATUS
        and #$10
        bne @bad
        lda ZP_4025
        and #$08
        ora #CTL_SCAN                   ; the gate and the CRC bits down: $2D
        sta ZP_4025
        sta FDS_CONTROL
        lda FDS_DRIVE
        ldx #$00
        rts
@eoh:   lda #$28
        jmp Fail
@bad:   lda #$27
        jmp Fail

HvcString:
        .byte "*NINTENDO-HVC*"
IdErrors:
        .byte $04, $05, $05, $05, $05, $06, $07, $08, $09, $10
IdPad:                                  ; the pad of each skipped Disk ID byte, for IdSkip: the loop turns in bits 7-2, extra cycles in bits 1-0
        .byte 14, 13, 13, 13, 16, 16, 16, 16, 16, 15

ReadCount:                              ; the file amount block: $06
        ldx #$02
        jsr BeginBlock
        jsr GetByte
        sta T_COUNT
        CyclePad COUNT_PAD
        jmp EndBlock

BootDiskId:
        .byte $FF, $FF, $FF, $FF, $FF, $FF, $00, $00, $FF, $FF
BootList:
        .byte $FF

; ---- behind $E68F (WaitBlock, loop.s, stands at its start) ----
        .segment "WaitBlock"
ReadHeader:
        ldx #$03
        jsr BeginBlock
        jsr HeaderHead
        CyclePad NAME_PAD
        lda #8
        sta SEL_IRQ                     ; the skip handler takes eight bytes and leaves the selector at 0
        ldx #$40
        cli
@w:     lda SEL_IRQ
        bne @w
        stx SEL_IRQ
HeaderFields:
        jsr GetField
        sta T_DEST
        jsr GetField
        sta T_DEST+1
        jsr GetField
        sta T_SIZE
        jsr GetField
        sta T_SIZE+1
        CyclePad TYPE_WAIT_PAD
        jsr GetByte
        tay                             ; the type, returned in Y: the block's end and the next block's start both keep Y
        CyclePad 4
        jmp EndBlock

GetField:                               ; the next field byte, the $4025 write first (the same value: the shadow); FIELD_PAD puts the write 69 cycles after the read before
        CyclePad FIELD_PAD
        lda ZP_4025
        sta FDS_CONTROL
        cli                             ; the wait inline: the read-to-wait is 3 cycles shorter than through GetByte, the write stays where it was
@w:     jmp @w

; The hold after the first boot's load: two counters, one CounterLogic call a frame. The first counts a frame each and reloads 9 after it passes 0;
; the second (counted on that reload, with every counter in between) starts at $20 and ends the hold at 0: HANDOFF_FRAMES frames in all. The display is on, NMIs are off between frames.
BootHold:
        lda #HOLD_C1_START
        sta HOLD_C1
        lda #$20
        sta HOLD_C2
        lda #$B0
        sta HOLD_Z83                    ; the counters the hold carries: they run out at frames 177, 2 and 13, and set the cost of a frame
        lda #$01
        sta HOLD_Z84
        lda #$0C
        sta HOLD_Z92
        lda #$44
        sta HOLD_ZA1
        lda #$2A
        sta HOLD_ZB1
@idle:  jsr VINTWait                    ; A, X and Y are kept; NMIs are off again after each
        jsr SetScroll                   ; the scroll, the picture on, the scroll ramp (+2 a frame, its store skipped once it would reach $B0), then the two-counter logic
        lda ZP_PPUMASK
        sta PPUMASK
        lda HOLD_RAMP
        clc
        adc #$02
        cmp #$B0
        bcs @noramp
        sta HOLD_RAMP
@noramp:
        CyclePad HOLD_PAD
        ldx #HOLD_C1
        lda #$9F
        ldy #$BF
        jsr CounterLogic
        lda a:HOLD_C2                   ; absolute: 4 cycles (the final frame's work is part of the 1,238 cycles from the last NMI to the display off: PHASE_D1_X counts it out)
        bne @idle
        rts

; ---------------------------------------------------------------------------------------------------------------------------------------
; The engine and the bodies
; ---------------------------------------------------------------------------------------------------------------------------------------
        .segment "HIGH"

; Fetch two inline pointers: the first to $0A/$0B, the second to $00/$01, then both the way a call wants them: Disk ID at $00/$01 and the second at $02/$03.
        .macro FetchTwoPointers
        jsr FetchDirectPtr
        lda $00
        sta $0A
        lda $01
        sta $0B
        jsr FetchDirectPtr
        lda $00
        sta $02
        lda $01
        sta $03
        lda $0A
        sta $00
        lda $0B
        sta $01
        .endmacro

; An error: A = the code. The drive stops, the stack goes back to the level of the public call, A and Z tell the caller.
Fail:
        clc
FailKeepC:                              ; the same with the carry as the caller left it (a wrong block ID leaves "the byte was above the one wanted")
        tax                             ; the code waits in X, which DrvStop keeps
        nop
        jsr DrvStop
Unwind:                                 ; X = the code
        txa
        ldx T_SP
        txs
        cli
        bit VMark
        nop
        tax
        rts

DrvStop:                                ; motor stopped, scan off, read mode: this also rewinds the drive models. Two writes, the motor bit set and then clear;
        lda ZP_4025                     ; the shadow keeps the first ($2F, or $27 with the other arrangement): what a program reads after a disk call
        and #$08
        ora #CTL_IDLE|$01
        sta ZP_4025
        jmp DrvStopWrites
        .res 1                          ; what follows keeps its address

; A game-called call that reaches the disk repeats the whole motor start: the pre-sequence (512 ms idle, $27 then $25, 150 ms, the battery check),
; DrvCore (the rewind, the second motor start, the ready wait), then 197 ms and 70 ms. About 55.85 frames pass before the first block. The first boot does the same
; with its own pad before (BootLoadFiles) and the two waits in LoadPass, so it enters below DrvPre.
DrvStart0:                              ; DrvStart with the call's fixed lead-in
        PadN 6
DrvStart:
        jsr DrvPre
        jsr DrvCore
SpinWait:                               ; after the ready wait: 197 ms, then 70 ms
        ldy #197
        jsr Delayms
        ldy #70
        jmp Delayms

DrvPre:
        lda ZP_4025
        and #$08
        ora #CTL_IDLE
        sta ZP_4025
        sta FDS_CONTROL
        ldy #$00
        jsr Delayms                     ; 256 ms twice (Delayms leaves Y = 0)
        jsr Delayms
        lda ZP_4025
        and #$08
        ora #CTL_IDLE|$01               ; the motor bit set ($27) ...
        sta ZP_4025
        sta FDS_CONTROL
        and #$08
        ora #CTL_SCAN                   ; ... then the transfer reset cleared ($25)
        sta ZP_4025
        sta FDS_CONTROL
        ldy #150
        jsr Delayms
        lda ZP_4026
        ora #$80
        sta ZP_4026
        lda #$FF
        sta FDS_EXTOUT                  ; the battery check: $4026 written, $4033 read (DrvCore tests the bit)
        lda FDS_EXTIN
        rts

DrvCore0:                               ; DrvCore with the same lead-in
        PadN 6
DrvCore:                                ; checks the disk and the power, rewinds, starts the motor and waits until the drive is ready
        lda #$00
        sta FDS_TIMER_CTRL
        sta a:T_BLK
        lda #$83
        sta FDS_IOENABLE
        lda FDS_DRIVE
        lsr
        bcc @in
        dec a:T_BLK                     ; $FF, no block's code: no disk found on entry, before any wait (MayRetry)
@no:    lda #$01
        jmp Fail
@in:    lda ZP_4025
        and #$08
        ora #CTL_IDLE
        sta ZP_4025
        sta FDS_CONTROL
        lda FDS_EXTIN
        bmi @pw
        lda #$02
        jmp Fail
@pw:    lda ZP_4025
        and #$08
        ora #CTL_SCAN
        sta ZP_4025
        sta FDS_CONTROL
@r:     lda FDS_DRIVE
        lsr
        bcs @no
        lsr
        bcs @r
        rts

GetByte:                                ; A = the next byte of the block: IrqTransfer returns here with the byte (the IRQ frame dropped)
        cli
@w:     jmp @w

; X = the block ID wanted: raises the gate and takes the ID byte; a wrong one is error $21 + X
BeginBlock:
        lda ZP_4025
        and #$08
        ora #CTL_SCAN                   ; the gate of the block before comes down here (a write waits in that gap with it up)
        sta ZP_4025
        sta FDS_CONTROL
        txa
        pha                             ; the ID wanted waits on the stack: the transfer returns X = the byte, so no loader holds X over a wait
        tya
        pha                             ; Y is the caller's
        jsr TrimIndex                   ; $07 takes the code wanted; A = the trim's index
        pha                             ; it waits on the stack
        ldy #4
        jsr Delayms                     ; 4 ms with the gate down before every block start, the rest below
        pla
        tax
        lda TrimB-1,x
        pha
        lda TrimA-1,x
        tax
@a:     dex
        nop
        nop
        bne @a                          ; 9 cycles a turn
        pla
        tax
@b:     dex
        bne @b                          ; 5 cycles a turn
        pla
        tay
        lda #$40
        sta SEL_IRQ
        lda ZP_4025
        and #$08
        ora #$65                        ; CRC enable first ($6D), the byte IRQ 31 cycles later ($ED)
        sta ZP_4025
        sta FDS_CONTROL
        CyclePad BLOCK_PAD
        lda ZP_4025
        ora #$80
        sta ZP_4025
        sta FDS_CONTROL
        jsr GetByte
        tsx
        cmp $0101,x                     ; the byte got against the ID wanted: the carry says it was not below
        bne @bad
        CyclePad ID_PAD                 ; the block code byte's read-to-wait (the documented cadence)
        pla
        rts
@bad:   lda $0101,x
        tax
        lda BlockErrors,x               ; the table keeps the carry
        jmp FailKeepC

BlockErrors:
        .byte $00, $22, $23, $24, $25
TrimA:                                  ; the 9-cycle and the 5-cycle turns of the wait's rest, by (block before) * 4 + the block's code
        .byte 188, 193, 193, 193, 193, 189, 186, 193, 193, 193, 189, 193, 193, 193, 193, 181, 193, 193, 187, 193
TrimB:                                  ; a header's and a data block's entries (7, 11, 16, 19) also pay for what finds the block before and keeps a file's type
        .byte 8, 2, 2, 2, 2, 6, 3, 2, 2, 2, 3, 2, 2, 2, 2, 7, 2, 2, 6, 2

PutDest:                                ; A to ($00), then ($00) moves on; Y is lost
        ldy #$00
        sta ($00),y
        inc $00
        bne @r
        inc $01
@r:     rts

SkipData:
        CyclePad 4                      ; every data block starts 8 cycles after its header ends, this one by way of its caller's 4
        ldx #$04
        jsr BeginBlock
        ldy #SKIP_Y                     ; what an interrupted skip leaves in Y (a game that bypasses the licence screen reads it)
        jsr SizePrep
        bcs @e
@l:     jsr GetByte
        dec T_SIZE
        bne @l
        dec T_SIZE+1
        bne @l
@e:     jmp EndBlock

; A file's data: to CPU RAM, to the PPU, or read and dropped (below $2000 outside the RAM window, or past the end of the address space).
LoadData:
        ldy a:SEL_IRQ                   ; the file's type, left there by LoadPass: the block start takes the selector over
        ldx #$04
        jsr BeginBlock
        lda T_DEST
        clc
        adc T_SIZE
        lda T_DEST+1
        tax                             ; X keeps the high byte: the type below is an absolute read, a cycle more, and cpx and stx give the cycles back
        adc T_SIZE+1
        bcs @dummy
        cpy #$00
        bne @ppu
        txa                             ; page zero and the stack are never stored to, through no mirror of theirs (pages $00, $01, $08, $09, $10, $11,
        and #$E6                        ; $18, $19); any other address is stored to as it is, so the RAM mirrors answer
        beq @dummy
@cpu:   jsr SizePrep
        bcs @end
        ldy #$00
@c:     jsr GetByte
        sta (T_DEST),y
        nop                             ; the read-to-wait of the PRG store loop: 87 cycles
        CyclePad LOOP_PAD
        inc T_DEST
        bne @cn
        inc T_DEST+1
@cn:    dec T_SIZE
        bne @c
        dec T_SIZE+1
        bne @c
        jmp @end
@ppu:   nop                             ; the taken branch's two cycles, as the RAM path has
        lda ZP_PPUMASK                  ; a data block for the PPU turns the display off
        and #$E7
        sta ZP_PPUMASK
        sta PPUMASK
        jsr SizePrep
        bcs @end
        lda PPUSTAT
        stx PPUADDR
        lda T_DEST
        sta PPUADDR
@p:     jsr GetByte
        sta PPUDATA
        nop                             ; the PPU store loop's read-to-wait: 77 cycles
        CyclePad LOOP_PAD
        dec T_SIZE
        bne @p
        dec T_SIZE+1
        bne @p
        jmp @end
@dummy: jsr SizePrep
        bcs @end
@d:     jsr GetByte
        dec T_SIZE
        bne @d
        dec T_SIZE+1
        bne @d
@end:   jmp EndBlock

; One pass over the side for LoadFiles: every file in disk order, the matching ones loaded, the rest skipped.
LoadPass:
        tsx
        stx T_SP
        jsr DrvCore0
        lda T_TRY
        cmp #$03
        bcc LoadBody
        dec T_TRY                       ; a first pass: 197 ms, then 70 ms, after the ready loop
LoadWait:
        ldy #197
        jsr Delayms
        ldy #70
        jsr Delayms
LoadBody:
        jsr ReadInfo
        jsr ReadCount
@f:     lda T_COUNT
        beq @d
        jsr ReadHeader
        sty a:SEL_IRQ                   ; the type waits in the BIOS's own selector (restored at the end of the call): no byte interrupt is up between blocks
        jsr MatchId
        lda T_MATCH
        bne @skip
        jsr LoadData
        dec T_COUNT
        jmp @f
@skip:  jsr SkipData
        dec T_COUNT
        jmp @f
@d:     lda #$00                        ; the motor still runs: the caller stops it
        rts

; ($00) = the Disk ID, ($02) = the file list: two attempts, $0101 kept, A = error, Y = files loaded.
LoadCore:
        jsr DrvPre
        ldx #$03                        ; the game's first pass is the first boot's: the pre-sequence above, then the ready wait and the 197 ms and 70 ms
LoadCoreX:                              ; X = the attempts (the first boot enters with 3: its first pass makes the waits and counts down to 2)
        stx T_TRY
        jsr SaveScratch                 ; SEL_IRQ and $0104-$0106: a disk call leaves them as they were
        nop
        lda #$00
        sta T_LOADED
        jsr LoadPass
        beq LoadGood
        jmp LoadSecond
        .res 3                          ; what follows keeps its address
LoadGood:
        clc
LoadDone:                               ; also both attempts failed: the carry is the last error's
        ldy T_LOADED

; The end of a public disk call: A = the code, the four saved bytes on the stack top, the carry and Y as they go back to the caller. The last pass left the
; motor running; the bytes go back, then the drive stops, so that the return comes 39 to 42 cycles after the last $4025 write. X = A = the code, V set, I clear.
CallEnd:
        tax
        PutBack
        cli
        jsr DrvLast
        Level04
        CyclePad 3
        bit VMark
        txa
        rts

LoadFilesBody:
        FetchTwoPointers
        jmp LoadCore


; ---- file amounts ----
; The public count calls: the pointer, $0101 kept; the pass's return is A = error.
        .macro CountCall pass
        sta $0C
        jsr FetchDirectPtr
        jsr SaveScratch
        nop
        jsr pass
        jmp CountEnd
        .endmacro
; A code other than the count check's $31 ends like any call (every such code is below it: the compare leaves the carry clear); $31 leaves all flags clear.
CountEnd:
        cmp #$31
        beq @f
        jmp CallEnd
@f:     tax
        PutBack
        ldy #CNT_ERR_Y
        cli
        jsr DrvLast
        Level04
        lda #CNT_ERR_P
        pha
        txa
        plp
        rts

CheckFileCountBody:
        CountCall CheckPass
AdjustFileCountBody:
        CountCall AdjustPass
SetFileCount1Body:
        CountCall Set1Pass
SetFileCountBody:
        CountCall SetPass

; The count calls: a read pass (CheckFileCount, AdjustFileCount) and a count write pass. PassEnd leaves the stack level a program sees at $04 at the call's own,
; whichever pass ran last.
CheckPass:                              ; the count becomes $0C, which may not exceed the old one
        lda #$FF
        sta T_MATCH
        Twice GetCountRaw
        bne PassEnd
        lda T_COUNT
        cmp $0C
        bcc CountShort
        lda $0C
        jmp PutCountTwice

AdjustPass:                             ; the count falls by $0C
        lda #$00
        sta T_MATCH                     ; $09 cleared by these three
        Twice GetCountRaw
        bne PassEnd
        lda T_COUNT
        sec
        sbc $0C
        bcc CountShort
        jmp PutCountTwice

SetPass:
        lda #$00
        sta T_MATCH                     ; $09 cleared by these three
        lda $0C
        jmp PutCountTwice

Set1Pass:                               ; the count becomes $0C + 1
        lda #$00
        sta T_MATCH                     ; $09 cleared by these three
        lda $0C
        clc
        adc #$01
PutCountTwice:                          ; A = the new count
        sta $0D
        sta T_COUNT
        jsr PutCountPass                ; Twice, with the way out of a write that took
        beq CountDone
        jsr MayRetry
        bcc PassEnd
        jsr PutCountPass
        beq CountDone
PassEnd:
        tsx
        stx T_SP
        rts

; A count call whose write took ends here: the drive stops 974 cycles after the block's CRC enable and the return comes 40 cycles later, so most of what
; CallEnd does after its stop is done before this one. Counted to the cycle.
CountDone:
        pla                             ; the pass's return address: the call ends here
        pla
        PadN 22
        clc
        bit VMark
        lda a:ZP_4025                   ; absolute: the write lands on its cycle
        and #$08                        ; the shadow holds the write path's value here
        ora #$27                        ; $2F, or $27 with the other arrangement
        sta FDS_CONTROL
        sta ZP_4025
        pla
        sta SEL_IRQ
        tsx
        dex
        dex
        dex
        stx T_SP                        ; $04 = the caller's S - 5
        cli
        nop
        lda #$00
        tax
        rts

CountShort:
        lda #$31
        tsx
        stx T_SP
        jmp Fail

; ---- GetDiskInfo: the Disk ID, the count, per file its ID and name, then the size (big-endian): the sum of the file sizes plus 261 a file ----
GetDiskInfoBody:
        jsr FetchDirectPtr
        jsr SaveScratch
        nop
        lda $01
        pha                             ; the buffer's address comes back in $00/$01, an error or not
        lda $00
        pha
        jsr InfoPass
        beq @good
        jsr MayRetry
        bcc @bad
        tsx
        lda $0101,x                     ; the pass moves the buffer's address: back to its start
        sta $00
        lda $0102,x
        sta $01
        jsr InfoPass
        beq @good
@bad:   tay                             ; an error code is also left in Y
        tax
        bne @fin
@good:  clc
        tax
@fin:   pla
        sta $00
        pla
        sta $01
        txa
        jmp CallEnd

InfoPass:
        tsx
        stx T_SP
        lda #$FF
        sta T_MATCH
        PadN 6
        lda #$00
        sta $02
        sta $03
        jsr DrvStart
        jsr ReadInfoCopy
        jsr ReadCount
        lda T_COUNT
        jsr PutDest
@f:     lda T_COUNT
        beq @d
        PadN 6
        jsr ReadHeaderCopy
        CyclePad 4
        lda $02
        clc
        adc T_SIZE
        sta $02
        lda $03
        adc T_SIZE+1
        sta $03
        lda $02
        clc
        adc #$05
        sta $02
        lda $03
        adc #$01
        sta $03
        jsr SkipData
        dec T_COUNT
        jmp @f
@d:     lda $03
        jsr PutDest
        lda $02
        jsr PutDest
        ldy #$02                        ; the two size bytes are written: Y is left at 2
        lda #$00
        rts

; ---- writing ----
; Time is the contract: a block is written after a 10 ms wait in write mode with the gate down, which is about 120 byte times and ends
; where the next mark belongs on a disk with a 122-byte gap. The gap is never counted. The data register is loaded with 0 (the gap's byte), the gate goes up,
; and the first byte interrupt takes the start mark, the next the block ID, then each interrupt one byte.
WaitTick:                               ; carry set when the flag came (reading it clears it), clear after a byte time and a half; Y is kept
        tya
        pha
        ldy #14
@p:     lda FDS_STATUS
        and #$02
        bne @got
        dey
        bne @p
        pla
        tay
        clc
        rts
@got:   pla
        tay
        sec
        rts

SizePrep:                               ; the size as a loop count (pages with a partial one counted): carry set if there is nothing to read
        lda T_SIZE
        ora T_SIZE+1
        beq @none
        lda T_SIZE
        beq @ok
        inc T_SIZE+1
@ok:    clc
        rts
@none:  sec
        rts

WGate:                                  ; write mode, gate down
        lda ZP_4025
        and #$08
        ora #CTL_WRITE
        sta FDS_CONTROL
        rts

; A = the block ID. The $4025 shadow keeps the write value for the re-arm after each byte.
WBegin:
        sei
        pha
        jsr WGate
        jmp GateUp                      ; 10 ms of gap, then the gate up and, 33 cycles later, the byte IRQ
        .res 17                         ; what follows keeps its address
WArmed:
        lda #$80
        jsr PutW                        ; the first byte interrupt: the start mark
        pla
        jmp PutW

PutW:
        pha
@w:     lda FDS_STATUS
        and #$02
        beq @w
        pla
        sta FDS_WRITEDATA
        lda a:ZP_4025
        sta FDS_CONTROL
        rts

; After the last byte: its tick, then the CRC gate for two ticks, then read mode, 915 cycles after the CRC enable, gate down. Write mode comes back only with the
; next block's WBegin. Z is set at return (PutCountPass's success).
WEnd:
        jsr WaitTickCrc                 ; the CRC enable comes 20 cycles after the flag's wait, at the place in the byte time the gap's figures count from
        lda a:ZP_4025
        ora #CTL_CRC
        sta FDS_CONTROL
        ldx #178                        ; 890 cycles: the drive writes the two CRC bytes without a flag
@c:     dex
        bne @c
        lda FDS_DRIVE
        and #$02
        beq @ok
        lda #$30                        ; the drive was not ready at the end of the block
        jmp Fail
@ok:    CyclePad 3
        lda a:ZP_4025                   ; absolute: the write lands on its cycle
        and #$08
        ora #CTL_SCAN
        sta FDS_CONTROL
        ldx #$00
        rts

; The file header block from the structure at ($02): ID, name, load address, size, type (14 bytes), after the file number $08.
WriteHeader:
        lda #$03
        jsr WBegin
        lda T_TRY
        jsr PutW
        ldy #$00
@h:     lda ($02),y
        jsr PutW
        iny
        cpy #14
        bne @h
        jmp WEnd

; The structure's size, source address and source type to $0C/$0D, $0A/$0B and $07.
SourceSetup:
        ldy #11
        lda ($02),y
        sta T_SIZE
        iny
        lda ($02),y
        sta T_SIZE+1
        ldy #14
        lda ($02),y
        sta T_DEST
        iny
        lda ($02),y
        sta T_DEST+1
        ldy #16
        lda ($02),y
        sta T_ID
        rts

        .segment "UploadObject"         ; free space: what HIGH holds keeps its address
IdSkip:                                 ; a skipped Disk ID byte: 20 + 5 cycles a turn + 1 for bit 0 + 2 for bit 1, the JMPs here and back included
        lda IdPad,y
        lsr
        bcs @b0
@b0:    lsr
        bcc @b1
        bcs @b1
@b1:    tax
@p:     dex
        bne @p
        jmp IdNext
DataSetup:                              ; the block after a written header: write mode and then the write gate at fixed cycle counts after the header's CRC enable,
        PadN 15                         ; by where the data comes from (CPU memory or the PPU)
        jsr SourceSetup
        lda T_ID
        beq @cpu
        PadN 46
@cpu:   rts
        .segment "HIGH"

WriteData:
        jsr DataSetup                   ; WriteHeader has just written the block before
        lda #$04
        jsr WBegin
        jsr SizePrep
        bcs @e
        lda T_ID
        beq @ram
        lda PPUSTAT
        lda T_DEST+1
        sta PPUADDR
        lda T_DEST
        sta PPUADDR
        lda PPUDATA
@v:     lda PPUDATA
        jsr PutW
        dec T_SIZE
        bne @v
        dec T_SIZE+1
        bne @v
        beq @e
@ram:   ldy #$00
@r:     lda (T_DEST),y
        jsr PutW
        inc T_DEST
        bne @rn
        inc T_DEST+1
@rn:    dec T_SIZE
        bne @r
        dec T_SIZE+1
        bne @r
@e:     jmp WEnd

; Read the file back against the structure: the number, the header fields and every data byte.
VerifyPass:
        tsx
        stx T_SP
        jsr DrvStart0
        lda T_TRY
        clc
        adc #$01
        sta $0D
        sta T_COUNT
        jsr WriteCountBody              ; the motor keeps running: the files are read on from the count
        jsr WReading
        lda T_TRY
        sta T_COUNT
        jsr SkipFiles
        ldx #$03
        jsr BeginBlock
        jsr GetByte
        cmp T_TRY
        bne @bad
        ldy #$00
@h:     jsr GetByte
        cmp ($02),y
        bne @bad
        iny
        cpy #14
        bne @h
        jsr EndBlock
        jsr SourceSetup
        lda T_ID                        ; the source type, kept over the block start, which takes $07
        pha
        nop                             ; 8 cycles from a header to its data block's start, as everywhere
        ldx #$04
        jsr BeginBlock
        pla
        sta T_ID
        nop                             ; the first data byte's wait is reached at the phase it is tuned to
        jsr SizePrep
        bcs @e
        lda T_ID
        beq @ram
        lda PPUSTAT
        lda T_DEST+1
        sta PPUADDR
        lda T_DEST
        sta PPUADDR
        lda PPUDATA
@v:     jsr GetByte
        sta T_MATCH
        lda PPUDATA
        cmp T_MATCH
        bne @bad
        dec T_SIZE
        bne @v
        dec T_SIZE+1
        bne @v
        beq @e
@ram:   ldy #$00
@r:     jsr GetByte
        cmp (T_DEST),y
        bne @bad
        inc T_DEST
        bne @rn
        inc T_DEST+1
@rn:    dec T_SIZE
        bne @r
        dec T_SIZE+1
        bne @r
@e:     jsr EndBlock
        lda #$00
        rts
@bad:   lda #$26
        jmp Fail

; WriteFile: A = the position ($FF appends), ($00) = Disk ID, ($02) = file header structure.
WriteFileBody:
        sta T_TRY
        sta T_LOADED                    ; the file number (or $FF) stays in $0E
        FetchTwoPointers
        jsr DrvPre                      ; the first drive write comes this soon after the entry
        jsr SaveScratch
        ldy #$00                        ; SaveScratch loses Y: a call that fails before its pass moves Y returns 0 there
        lda T_TRY
        pha                             ; a byte under the passes: a program sees the stack level at $04
        jsr WritePass
        beq @verify
        jsr MayRetry
        bcc @end
        lda T_LOADED
        sta T_TRY                       ; an append reads the count again
        jsr DrvPre                      ; the write pass's whole motor start
        jsr WritePass
        bne @end
@verify:
        Twice VerifyPass
        beq @end
        jsr MayRetry
        bcc @end
        sta T_MATCH                     ; both verify attempts failed: the old count goes back, which hides the file
        pla
        lda T_TRY
        sta $0D
        sta T_COUNT
        jsr PutCountPass                ; one attempt
        bne @h                          ; the write-back failed too: its own error stands
        ldx T_MATCH
@h:     lda T_LOADED
        sta T_MATCH
        cmp #$FF
        beq @hidden
        jmp WriteDone
@hidden:
        jmp HiddenEnd
@end:   tax
        pla
        lda T_LOADED
        sta T_MATCH
        jmp WriteDone

; The boot code follows and keeps its address: which of its branches cross a page sets the cycle of the hand-off.
        .res 10, $FF
        .assert * = $FAA1, lderror, "disk.s outgrew the room in front of the boot code"
