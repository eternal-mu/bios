; SPDX-License-Identifier: MPL-2.0
; The disk calls and the drive engine.
;
; The drive protocol is this BIOS's own. Reading: rewind with $4025 = $26 (motor stopped), start with $25 (scan, read mode), wait until $4032 says ready, then per block
; raise CRC enable and the byte IRQ ($E5) and take every byte through the transfer IRQ ($0101 = $40: IrqTransfer returns the byte to the caller of GetByte); after the data raise the CRC
; transfer bit ($F5), take the two CRC bytes the same way, check $4030 bit 4, and drop bits 7, 6 and 4 again. A block's work stays well inside one gap, so a byte-exact drive keeps its place.
; Writing: switch to write mode ($21) in the gap after a block, raise the gate and send the mark, the block and (bit 4) the CRC bytes, each when $4030 says a byte went out.
;
; An error leaves through Fail: the drive is stopped, the stack goes back to the level kept in $04 at the entry of the public call and the routine returns A = the code.
; Temporaries: see regs.inc (T_*). T_LOADED holds the files matched; T_MODE (bits 7: copy the info to the buffer at ($00), 6: discard it) selects what the info and header routines do with their bytes.

MODE_COPY = $80
MODE_SKIP = $40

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

        .segment "CheckDiskHeader"
        .export CheckDiskHeader
CheckDiskHeader:
        tsx
        stx T_SP
        lda #$00
        sta T_MODE
        jsr DrvStart
        jsr ReadInfo
        jsr DrvStop
        sei                             ; what it leaves: A = $20, X = 1, V and I set, the rest clear
        clc
        bit VMark
        ldx #$01
        lda #$20
        rts

        .segment "GetNumFiles"
        .export GetNumFiles
GetNumFiles:
        jmp GetNumFilesBody

        .segment "SetNumFiles"
        .export SetNumFiles
SetNumFiles:
        tsx
        stx T_SP
        jmp WriteCountRaw

        .segment "FileMatchTest"
        .export FileMatchTest
FileMatchTest:                          ; the file ID in $07 against the list at ($02): $09 = 0 matched, $FF not; $0E counts the matches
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

        .segment "SkipFiles"
        .export SkipFiles
SkipFiles:                              ; $06 files: read their headers and skip their data (the head is after the file amount block or a file)
@l:     lda T_COUNT
        beq @e
        dec T_COUNT
        jsr ReadHeader
        jsr SkipData
        jmp @l
@e:     rts

; The first boot's load, in the free bytes behind SkipFiles (the next pinned address is DriveTail, 650 bytes on): the pinned gaps hold the rarely-called code the HIGH region has no room for.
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
        jmp LoadCoreX
; The hold after the first boot's load: two counters, one CounterLogic call a frame. The first counts a frame each and reloads 9 after it passes 0;
; the second (counted on that reload, with every counter in between) starts at $20 and ends the hold at 0: HANDOFF_FRAMES frames in all. The display is on, NMIs are off between frames.
BootHold:
        lda #HOLD_C1_START
        sta HOLD_C1
        lda #$20
        sta HOLD_C2
        lda #$B0
        sta HOLD_Z83                    ; the counters of the hold: they run out at frames 177, 2 and 13, and set the cost of a frame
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
; The block end: the first CRC byte comes 171 cycles after the last data byte (no pad), is followed by the end-of-head test (error $28) and the $FD write; the second comes 217 after
; (the 46-cycle check between them), then the CRC result (error $27), $2D with the gate down, a read of $4032, and the next block's 5 ms wait in BeginBlock. It sits in the gap behind SkipFiles.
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

; The info block: the string, the ten Disk ID bytes against ($00) ($FF skips one) or copied to ($00) or dropped (T_LOADED bits 7 and 6), the boot read file code to $05.
ReadInfo:
        ldx #$01
        jsr BeginBlock
        ldy #$00
@h:     jsr GetByte
        CyclePad STR_PAD
        cmp HvcString,y
        bne @bad
        iny
        cpy #14
        bne @h
        CyclePad STR_END_PAD
        ldy #$00
        bit T_MODE
        bmi @copy
        bvs @drop
@cmp:   jsr GetByte                     ; X = A = the byte
        lda ($00),y
        cmp #$FF
        beq @skp
        sta T_CMP
        cpx T_CMP
        beq @nx0
        lda IdErrors,y
        jmp Fail
@nx0:   CyclePad CMP_PAD                ; a compared byte is read-to-wait 70, a skipped one 95 to 99 (IdPad)
@nx:    iny
        cpy #10
        bne @cmp
        beq @tail
@skp:   ldx IdPad,y
@p:     dex
        bne @p
        beq @nx
@drop:  jsr GetByte
        iny
        cpy #10
        bne @drop
        beq @tail
@copy:  lda #10
        pha                             ; the count waits on the stack (the transfer returns X = the byte)
@cp:    jsr GetByte
        jsr PutDest
        tsx
        dec $0101,x
        bne @cp
        pla
@tail:  jsr GetByte
        sta T_BOOT
        ldy #30
@s:     jsr GetByte
        dey
        bne @s
        CyclePad LAST_INFO_PAD
        jmp EndBlock
@bad:   lda #$21
        jmp Fail

VMark:  .byte $40                       ; BIT on it sets V
HvcString:
        .byte "*NINTENDO-HVC*"
IdErrors:
        .byte $04, $05, $05, $05, $05, $06, $07, $08, $09, $10
IdPad:                                  ; the loop count of the skipped Disk ID bytes' pad (5 * n - 1 cycles): the read-to-wait the compare gives each byte
        .byte 5, 6, 6, 6, 8, 8, 8, 8, 8, 7

ReadCount:                              ; the file amount block: $06
        ldx #$02
        jsr BeginBlock
        jsr GetByte
        sta T_COUNT
        CyclePad COUNT_PAD
        jmp EndBlock

; A file header: ID to $07 (and, copying, the ID and name to ($00)), the load address to $0A/$0B, the size to $0C/$0D, the type to $0F.
; The cadence of the name is eight bytes through the skip handler (selector 8: it reads and drops them, about 187 cycles apart), and a $4025 write comes before each of the four
; fields (GetField: the write restarts the byte timer, so those reads come about 239 cycles apart). Copying (GetDiskInfo) keeps the name, so it reads it byte by byte.
ReadHeader:
        ldx #$03
        jsr BeginBlock
        CyclePad HDR_ID_PAD
        jsr GetByte                     ; the file number
        jsr GetByte
        sta T_ID
        bit T_MODE
        bpl @skip
        jsr PutDest
        lda #8
        pha
@n:     jsr GetByte
        jsr PutDest
        tsx
        dec $0101,x
        bne @n
        pla
        jmp @f
@skip:  CyclePad NAME_PAD
        lda #8
        sta SEL_IRQ                     ; the skip handler takes eight bytes and leaves the selector at 0
        ldx #$40
        cli
@w:     lda SEL_IRQ
        bne @w
        stx SEL_IRQ
@f:     jsr GetField
        sta T_DEST
        jsr GetField
        sta T_DEST+1
        jsr GetField
        sta T_SIZE
        jsr GetField
        sta T_SIZE+1
        CyclePad TYPE_WAIT_PAD
        jsr GetByte
        sta T_TYPE
        CyclePad TYPE_PAD
        jmp EndBlock

GetField:                               ; the next field byte, the $4025 write first (the same value: the shadow); FIELD_PAD puts the write 69 cycles after the read before
        CyclePad FIELD_PAD
        lda ZP_4025
        sta FDS_CONTROL
        cli                             ; the wait inline: the read-to-wait is 3 cycles shorter than through GetByte, the write stays where it was
@w:     jmp @w

BootDiskId:
        .byte $FF, $FF, $FF, $FF, $FF, $FF, $00, $00, $FF, $FF
BootList:
        .byte $FF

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
        sta T_MODE                      ; the code waits in a temporary: the registers stay the caller's
        jsr DrvStop
        ldx T_SP
        txs
        cli
        bit VMark
        lda T_MODE
        tax
        rts

DrvStop:                                ; motor stopped, scan off, read mode: this also rewinds the drive models
        lda ZP_4025
        and #$08
        ora #CTL_IDLE
        sta ZP_4025
        sta FDS_CONTROL
        rts

; A game-called call that reaches the disk repeats the whole motor start: the pre-sequence (512 ms idle, $27 then $25, 150 ms, the battery check),
; DrvCore (the rewind, the second motor start, the ready wait), then 197 ms and 70 ms. About 55.85 frames pass before the first block. The first boot does the same
; with its own pad before (BootLoadFiles) and the two waits in LoadPass, so it enters below DrvPre.
DrvStart:
        jsr DrvPre
        jsr DrvCore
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

DrvCore:                                ; checks the disk and the power, rewinds, starts the motor and waits until the drive is ready
        lda #$00
        sta FDS_TIMER_CTRL
        sta T_BLK
        lda #$83
        sta FDS_IOENABLE
        lda FDS_DRIVE
        lsr
        bcc @in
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
        lda T_BLK                       ; the wait before the code byte is 5 ms less what the code between the CRC bytes and here costs (the next block's first byte
        asl                             ; comes 9,285 cycles after the info block's second CRC byte, 9,284 after the file amount block's, 9,273 after a header's, 9,288 after data)
        asl
        stx T_BLK
        clc
        adc T_BLK
        sta T_TRIM
        txa
        pha                             ; the ID wanted waits on the stack: the transfer returns X = the byte, so no loader holds X over a wait
        tya
        pha                             ; Y is the caller's
        ldy #4
        jsr Delayms                     ; 4 ms with the gate down before every block start, the rest below
        ldx T_TRIM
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
        .byte 193, 193, 193, 193, 193, 190, 193, 193, 193, 193, 192, 193, 193, 193, 193, 184, 193, 193, 190, 193
TrimB:
        .byte 3, 3, 3, 3, 3, 8, 3, 3, 3, 3, 3, 3, 3, 3, 3, 7, 3, 3, 6, 3

PutDest:                                ; A to ($00), then ($00) moves on; Y is lost
        ldy #$00
        sta ($00),y
        inc $00
        bne @r
        inc $01
@r:     rts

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

SkipData:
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
        ldx #$04
        jsr BeginBlock
        lda T_DEST
        clc
        adc T_SIZE
        lda T_DEST+1
        adc T_SIZE+1
        bcs @dummy
        lda T_TYPE
        bne @ppu
        lda T_DEST+1
        cmp #$02                        ; below page 2 nothing is stored (page zero and the stack); from there the address is stored to as it is, so the RAM mirrors answer
        bcc @dummy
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
@ppu:   lda ZP_PPUMASK                  ; a data block for the PPU turns the display off
        and #$E7
        sta ZP_PPUMASK
        sta PPUMASK
        jsr SizePrep
        bcs @end
        lda PPUSTAT
        lda T_DEST+1
        sta PPUADDR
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
        lda #$00
        sta T_MODE
        jsr DrvCore
        lda T_TRY
        cmp #$03
        bcc LoadBody
        dec T_TRY                       ; the first boot's first pass only: 197 ms, then 70 ms, after the ready loop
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
        jsr FileMatchTest
        lda T_MATCH
        bne @skip
        jsr LoadData
        dec T_COUNT
        jmp @f
@skip:  jsr SkipData
        dec T_COUNT
        jmp @f
@d:     jsr DrvStop
        lda #$00
        rts

; ($00) = the Disk ID, ($02) = the file list: two attempts, $0101 kept, A = error, Y = files loaded.
LoadCore:
        jsr DrvPre
        ldx #$03                        ; the game's first pass is the first boot's: the pre-sequence above, then the ready wait and the 197 ms and 70 ms
LoadCoreX:                              ; X = the attempts (the first boot enters with 3: its first pass makes the waits and counts down to 2)
        lda SEL_IRQ
        pha
        stx T_TRY
        lda #$00
        sta T_LOADED
LoadRetry:
        jsr LoadPass
        beq @good
        dec T_TRY
        bne LoadRetry
        beq @ok                         ; both passes failed: the carry is the last error's
@good:  clc
@ok:    tax
        pla
        sta SEL_IRQ
        ldy T_LOADED
        cli
        bit VMark
        txa
        rts

LoadFilesBody:
        FetchTwoPointers
        jmp LoadCore


; ---- file amounts ----
GetCountRaw:                            ; $06 = the file count
        lda #$00
        sta T_MODE
        jsr DrvStart
        jsr ReadInfo
        jsr ReadCount
        jmp DrvStop

WriteCountRaw:                          ; A = the new count: the disk is checked against ($00) and the file amount block is rewritten (inside a session: the core start)
        sta $0D
        sta T_COUNT
        lda #$00
        sta T_MODE
        jsr DrvCore
        jmp WriteCountBody

WriteCountFull:                         ; the same as the call that starts the session (SetFileCount, SetFileCount1): the whole motor start
        sta $0D
        sta T_COUNT
        lda #$00
        sta T_MODE
        jsr DrvStart
WriteCountBody:
        jsr CheckProtect
        jsr ReadInfo
        lda #$02
        jsr WBegin
        lda $0D
        jsr PutW
        jsr WEnd
        jsr WStop
        jsr DrvStop
        lda #$00
        rts

CheckProtect:
        lda FDS_DRIVE
        and #$04
        beq @ok
        lda #$03
        jmp Fail
@ok:    rts

; The public count calls: the pointer, $0101 kept; the pass's return is A = error.
        .macro CountCall pass
        sta $0C
        jsr FetchDirectPtr
        lda SEL_IRQ
        pha
        jsr pass
        tax
        pla
        sta SEL_IRQ
        ClearCarryRet
        cpx #$31
        bne @n
        ldy #CNT_ERR_Y
        lda #CNT_ERR_P
        pha
        txa
        plp
        rts
@n:     txa
        rts
        .endmacro

CheckFileCountBody:
        CountCall CheckPass
AdjustFileCountBody:
        CountCall AdjustPass
SetFileCount1Body:
        CountCall Set1Pass
SetFileCountBody:
        CountCall SetPass

CheckPass:                              ; the count becomes $0C, which may not exceed the old one
        tsx
        stx T_SP
        lda #$FF
        sta T_MATCH
        jsr GetCountRaw
        lda T_COUNT
        cmp $0C
        bcc @e
        lda $0C
        jmp WriteCountRaw
@e:     lda #$31
        jmp Fail

AdjustPass:                             ; the count falls by $0C
        tsx
        stx T_SP
        lda #$00
        sta T_MATCH                     ; $09 cleared by these three
        jsr GetCountRaw
        lda T_COUNT
        sec
        sbc $0C
        bcc @e
        jmp WriteCountRaw
@e:     lda #$31
        jmp Fail

Set1Pass:                               ; the count becomes $0C + 1
        tsx
        stx T_SP
        lda #$00
        sta T_MATCH                     ; $09 cleared by these three
        lda $0C
        clc
        adc #$01
        jmp WriteCountFull

SetPass:
        tsx
        stx T_SP
        lda #$00
        sta T_MATCH                     ; $09 cleared by these three
        lda $0C
        jmp WriteCountFull

GetNumFilesBody:
        tsx
        stx T_SP
        lda #MODE_SKIP
        sta T_MODE
        jsr DrvCore
        jsr ReadInfo
        jsr ReadCount
        jsr DrvStop
        ClearCarryRet
        lda #$00
        tax
        rts

; ---- GetDiskInfo: the Disk ID, the count, per file its ID and name, then the size (big-endian): the sum of the file sizes plus 261 a file ----
GetDiskInfoBody:
        jsr FetchDirectPtr
        lda $01
        pha                             ; the buffer's address comes back in $00/$01, an error or not
        lda $00
        pha
        lda SEL_IRQ
        pha
        jsr InfoPass
        beq @good
        tay                             ; an error code is also left in Y
        tax
        bne @fin
@good:  clc
        tax
@fin:   pla
        sta SEL_IRQ
        pla
        sta $00
        pla
        sta $01
        cli
        bit VMark
        txa
        rts

InfoPass:
        tsx
        stx T_SP
        lda #$FF
        sta T_MATCH
        lda #MODE_COPY
        sta T_MODE
        lda #$00
        sta $02
        sta $03
        jsr DrvStart
        jsr ReadInfo
        jsr ReadCount
        lda T_COUNT
        jsr PutDest
@f:     lda T_COUNT
        beq @d
        lda #MODE_COPY
        sta T_MODE
        jsr ReadHeader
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
        jsr DrvStop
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

WGate:                                  ; write mode, gate down
        lda ZP_4025
        and #$08
        ora #CTL_WRITE
        sta FDS_CONTROL
        rts

; A = the block ID. WCTL keeps the $4025 value for the re-arm after each byte.
WBegin:
        sei
        pha
        jsr WGate
        ldy #10
        jsr Delayms                     ; 17,911 cycles
        lda #$00
        sta FDS_WRITEDATA
        lda ZP_4025
        and #$08
        ora #CTL_WRITE|$C0
        sta FDS_CONTROL
        sta WCTL
        lda #$80
        jsr PutW                        ; the first byte interrupt: the start mark
        pla
        jmp PutW

PutW:
        pha
@w:     lda FDS_STATUS
        and #$82
        beq @w
        pla
        sta FDS_WRITEDATA
        lda WCTL
        sta FDS_CONTROL
        rts

; After the last byte: its tick, then the CRC gate for two ticks, then the gate down in write mode (the next block's gap, or WStop).
WEnd:
        jsr WaitTick
        lda WCTL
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
@ok:    jmp WGate

WStop:
        lda ZP_4025
        and #$08
        ora #CTL_SCAN
        sta FDS_CONTROL
        lda FDS_STATUS
        cli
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

WriteData:
        jsr SourceSetup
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
@e:     jsr WEnd
        jmp WStop

; Read the file back against the structure: the number, the header fields and every data byte.
VerifyPass:
        lda #$00
        sta T_MODE
        jsr DrvCore
        jsr ReadInfo
        jsr ReadCount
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
        ldx #$04
        jsr BeginBlock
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
        jsr DrvStop
        lda #$00
        rts
@bad:   lda #$26
        jmp Fail

; WriteFile: A = the position ($FF appends), ($00) = Disk ID, ($02) = file header structure.
WriteFileBody:
        sta T_TRY
        sta T_LOADED                    ; the file number (or $FF) stays in $0E
        FetchTwoPointers
        lda SEL_IRQ
        pha
        lda T_TRY
        pha
        jsr WritePass
        tax
        pla
        sta T_MATCH
        pla
        sta SEL_IRQ
        cpx #$26
        bne @r
        lda T_MATCH
        cmp #$FF
        bne @r
        lda T_TRY                       ; an appended file that does not verify is hidden again
        tsx
        stx T_SP
        jsr WriteCountRaw
        ldx #$26
@r:     jmp WriteTail

; The success exit leaves the file number in $06 and $FF in $09, with the usual clean flags.
WriteTail:
        txa
        bne @e
        lda T_TRY
        sta T_COUNT
        lda #$FF
        sta T_MATCH
        lda #$00
        ClearCarryRet
@e:     rts

WritePass:
        tsx
        stx T_SP
        lda #$00
        sta T_MODE
        jsr DrvStart
        jsr CheckProtect
        jsr ReadInfo
        jsr ReadCount
        lda T_TRY
        cmp #$FF
        bne @pos
        lda T_COUNT
        sta T_TRY
@pos:   lda T_TRY
        sta T_COUNT
        jsr SkipFiles
        jsr WriteHeader
        jsr WriteData
        jsr DrvStop
        lda T_TRY
        clc
        adc #$01
        pha
        jsr WriteCountRaw
        pla
        jmp VerifyPass
