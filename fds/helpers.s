; SPDX-License-Identifier: MPL-2.0
; The VRAM, OAM, pad, keyboard, random, counter, fill and tileset helpers, written from the public documentation.
; Each pinned slot holds the whole routine when it fits, else a JMP to a body in HIGH.

; ---------------------------------------------------------------------------------------------------------------------------------------
; Small routines that fit their slot exactly
; ---------------------------------------------------------------------------------------------------------------------------------------
        .segment "SetScroll"
        .export SetScroll
SetScroll:
        lda PPUSTAT
        lda ZP_SCROLLX
        sta PPUSCROLL
        lda ZP_SCROLLY
        sta PPUSCROLL
        lda ZP_PPUCTRL
        sta PPUCTRL
        rts

        .segment "SpriteDMA"
        .export SpriteDMA
SpriteDMA:
        lda #$00
        sta OAMADDR
        lda #$02
        sta OAMDMA
        rts

        .segment "JumpEngine"
        .export JumpEngine
JumpEngine:                             ; A = entry; the table of little-endian addresses follows the JSR
        asl
        tay
        iny
        pla
        sta $00
        pla
        sta $01
        lda ($00),y
        tax
        iny
        lda ($00),y
        sta $01
        stx $00
        jmp ($0000)

        .segment "Random"
        .export Random
Random:                                 ; X = first zero-page byte, Y = number of bytes: shifts the register right, the new top bit is bit 1 xor bit 9
        lda $00,x
        and #$02
        sta $00
        lda $01,x
        and #$02
        eor $00
        clc
        beq @s
        sec
@s:     ror $00,x
        inx
        dey
        bne @s
        rts

        .segment "OrPads"
        .export OrPads
OrPads:
        lda $00
        ora ZP_PAD1
        sta ZP_PAD1
        lda $01
        ora ZP_PAD2
        sta ZP_PAD2
        rts

        .segment "ReadDownPads"
        .export ReadDownPads
ReadDownPads:
        jsr ReadPads
        FarBeq PadsDown                 ; ReadPads ends with X = 0

        .segment "ReadOrDownPads"
        .export ReadOrDownPads
ReadOrDownPads:
        jsr ReadPads
        jsr OrPads
PadsDown:                               ; new = (new xor held) and new, held = new, for pad 1 and pad 2
        ldx #$01
@l:     ldy ZP_PAD1,x
        tya
        eor ZP_PAD1HELD,x
        and ZP_PAD1,x
        sta ZP_PAD1,x
        sty ZP_PAD1HELD,x
        dex
        bpl @l
        rts

        .segment "ReadDownVerifyPads"
        .export ReadDownVerifyPads
ReadDownVerifyPads:                     ; re-read until two reads agree
        jsr ReadPads
@r:     lda ZP_PAD2
        pha
        ldy ZP_PAD1
        jsr ReadPads
        pla
        cmp ZP_PAD2
        bne @r
        cpy ZP_PAD1
        bne @r
        FarBeq PadsDown

        .segment "FetchDirectPtr"
        .export FetchDirectPtr
FetchDirectPtr:                         ; the pointer after the JSR of the caller's caller: to $00/$01, that return address moves past it
        tsx                             ; X = the stack pointer at entry (a result)
        lda $0103,x
        sta $05
        lda $0104,x
        sta $06
        ldy #$01
        lda ($05),y
        sta $00
        iny                             ; Y = 2 (a result)
        lda ($05),y
        sta $01
        lda $05
        clc
        adc #$02
        sta $0103,x
        lda $06
        adc #$00                        ; A = the high byte, C and V from this add (results)
        sta $0104,x
        rts

        .segment "ReadVRAMBuffer"
        .export ReadVRAMBuffer
ReadVRAMBuffer:                         ; X = start, Y = structures: address (2 bytes, big-endian) then the byte read
        lda PPUSTAT
@l:     lda $0300,x
        sta PPUADDR
        inx
        lda $0300,x
        sta PPUADDR
        lda PPUDATA
        lda PPUDATA
        inx
        sta $0300,x
        inx
        dey
        bne @l
        rts
        .assert .hibyte(ReadVRAMBuffer) = .hibyte(* - 1), lderror, "ReadVRAMBuffer must sit in one page"

        .segment "GetVRAMBufferByte"
        .export GetVRAMBufferByte
GetVRAMBufferByte:                      ; X = start, Y = entry (from 1), $00/$01 = address wanted: A = the byte, carry clear if it was read
        txa
        sec
        sbc #$03                        ; three below X: the loop adds the entry number times three
@l:     clc
        adc #$03
        dey
        bne @l
        tax
        tay                             ; Y = the entry
        clv
        lda $0300,x
        cmp $00
        FarBne GvFirstDiffers
        lda $0301,x
        cmp $01
        FarBne GvSecondDiffers
        inx
        inx
        lda $0300,x
        clc
        rts
GvEnd:
        .assert GvEnd - GvFirstDiffers <= 128, lderror, "GetVRAMBufferByte: its misses must be within a branch"

; ---------------------------------------------------------------------------------------------------------------------------------------
; Slots with a JMP to a body in HIGH
; ---------------------------------------------------------------------------------------------------------------------------------------
        .segment "MemFill"
        .export MemFill
MemFill:                                ; A = value, X = first page, Y = last page
        jmp MemFillBody

        .segment "CounterLogic"
        .export CounterLogic
CounterLogic:                           ; X = first counter, A = last counter that always counts, Y = last counter of the group that counts on the wrap (both above X)
        stx $00
        dec $00,x
        bpl @n
        lda #$09
        sta $00,x
        tya
@n:     tax                             ; the last counter of the group
@l:     lda $00,x
        beq @z
        dec $00,x
@z:     dex
        cpx $00
        bne @l
        rts                             ; X = the first counter, Z and C set, N clear
        .assert .hibyte(CounterLogic) = .hibyte(* - 1), lderror, "CounterLogic must sit in one page"

        .segment "Pixel2NamConv"
        .export Pixel2NamConv
Pixel2NamConv:                          ; $02 = y, $03 = x: $00/$01 = the nametable address; A = $01, C = bit 2 of x
        lda #$08                        ; two shifts make it $20, with the top bits of y below
        sta $00
        lda $02
        asl
        rol $00
        asl
        rol $00
        and #$E0
        sta $01
        lda $03
        lsr
        lsr
        lsr
        ora $01
        sta $01
        rts

        .segment "Nam2PixelConv"
        .export Nam2PixelConv
Nam2PixelConv:                          ; $00/$01 = a nametable address: $02 = y, $03 = x; A = $02, C = bit 1 of $01
        lda $01
        asl
        asl
        asl
        sta $03
        lda $00
        lsr                             ; carry = bit 0 of $00, bit 0 left = its bit 1
        sta $02
        lda $01
        ror
        lsr $02
        ror                             ; both bits of $00 on top of $01 shifted down two
        and #$F8
        sta $02
        CyclePad 6
        rts

        .segment "ReadPads"
        .export ReadPads
ReadPads:
        jmp ReadPadsBody

        .segment "ReadOrDownVerifyPads"
        .export ReadOrDownVerifyPads
ReadOrDownVerifyPads:
        jmp ReadOrDownVerifyBody

        .segment "ReadDownExpPads"
        .export ReadDownExpPads
ReadDownExpPads:
        jmp ReadDownExpBody

        .segment "VRAMFill"
        .export VRAMFill
VRAMFill:
        jmp VRAMFillBody

        .segment "VRAMStructWrite"
        .export VRAMStructWrite
VRAMStructWrite:
        jmp VRAMStructBody

        .segment "WriteVRAMBuffer"
        .export WriteVRAMBuffer
WriteVRAMBuffer:
        jmp WriteVRAMBufferBody

; $02/$03 address (low, high), $04 length (0 is 256), Y = the index of the first byte of the data at ($00). Every byte put moves the fill index up, and one that reaches the limit in $0300 ends the call:
; $FF goes to the old fill index, which stays in $0301, and A = 1, C = 1, X = $0301. Else $0301 = the new index, A = $FF, Y = the offset of the last byte, the address
; one row on (its high-byte add leaves C and V), $05 = 0 (the count) and $06 = 0.
; A macro because it is assembled twice: PrepareVRAMStrings' rows use it as it is, PrepareVRAMString's copy costs `spin` cycles more a byte.
.macro AddStringBody spin, pad1, pad2, lpad, dpad, row, lead
; One string into the VRAM buffer: address, length, text, then the end byte. spin pads each text byte. A full buffer leaves by an exit of its own, padded by
; pad1 (no room for the address's high byte), pad2 (its low byte), lpad (the length) or dpad (in the text, where the string's last byte costs one cycle less);
; the first three step Y back to the last text byte taken. lead pads a string that has room for its first three bytes. row: the form
; PrepareVRAMStrings uses, without the DEY and the LDA #$FF of a single string's return, and without the LDA #$01 its caller does.
        .local cbyte, more, full1, full2, lfull, short, dfull, done
        ldx $0301
        inx
        cpx $0300
        bcs full1
        lda $03
        sta $0301,x                     ; X is one past it already
        lda $02
        sta $0302,x
        inx
        cpx $0300
        bcs full2
        lda $04
        sta $0302,x
        inx
        cpx $0300
        bcs lfull
        PadA lead
        lda $04
        sta $05                         ; the bytes left: 0 is 256
cbyte:  lda ($00),y
        sta $0302,x
        inx
        cpx $0300
        bcs dfull
        iny
        CyclePad spin                   ; A, N and Z are free here: the next instructions set them
        dec $05
        bne cbyte
        .assert .hibyte(cbyte) = .hibyte(*), lderror, "PrepareVRAMString: the byte loop must sit in one page"
        lda #$FF
        sta $0302,x
        stx $0301
        .if .not row
        dey                             ; the index of the last byte
        .endif
        lda $02
        clc
        adc #$20
        sta $02
        lda $03
        adc #$00
        sta $03
        lda #$00
        sta $06
        .if row
        CyclePad 3
        .else
        lda #$FF
        .endif
        rts
full1:  PadN pad1
short:  dey
done:   ldx $0301
        lda #$FF
        sta $0302,x
        .if .not row
        lda #$01
        .endif
        rts
dfull:  lda $05
        cmp #$01
        bne more                        ; taken in the middle of a string, not at its last byte: the one cycle between them
more:   PadN dpad
        sec
        jmp done
full2:  PadN pad2
        jmp short
lfull:  PadN lpad
        jmp short
.endmacro

        .segment "PrepareVRAMString"
        .export PrepareVRAMString
PrepareVRAMString:
        jmp PrepareStringBody
AddStringReady:                         ; behind $E8DB: the jump here is three of its cycles
        ldy #$00
        jmp AddStringSlow

        .segment "PrepareVRAMStringZp"
        .export PrepareVRAMStringZp
PrepareVRAMStringZp:                    ; $00/$01 = the text, $02/$03 = the address (low, high), $04 = the length: PrepareVRAMString without its parameter fetch
        jmp AddStringReady

        .segment "PrepareVRAMStrings"
        .export PrepareVRAMStrings
PrepareVRAMStrings:
        jmp PrepareStringsBody
        .res 110 - 3 - 26 - 11              ; to the 26 bytes under GetVRAMBufferByte
GvFirstDiffers:                         ; the key goes into the entry: A = its second byte, N and Z from it, carry set
        lda $00
        sta $0300,x
        iny
        lda $01
        sta $0301,x
        sec
        rts
GvSecondDiffers:
        inx
        iny
        lda $01
        sta $0300,x
        CyclePad 8
        sec
        rts
        .assert .hibyte(GvFirstDiffers) = .hibyte(GetVRAMBufferByte), lderror, "GetVRAMBufferByte: its misses must share its page"

        .segment "ReadKeyboard"
        .export ReadKeyboard
ReadKeyboard:
        jmp ReadKeyboardBody

; The buffer at $0302 is a VRAM structure without fill, step 32 or calls; afterwards it is empty. 43 cycles, 40 a record, 15 a byte, 15 more for a record at $3Fxx.
; The end sits right behind the loop's test, so that the end costs one branch less than a record; carry out says the last record's high byte was $3F or more.
        .macro VramRun                  ; the rest of the address, then the record's bytes (a count of 0 is 256): X = 0 afterwards, Z set
        iny
        lda $0302,y
        sta PPUADDR
        iny
        lda $0302,y
        iny
        tax
:       lda $0302,y
        sta PPUDATA
        iny
        dex
        bne :-                          ; the pinned gap holds it in one page
        .endmacro

        .segment "ReadKeyboard"         ; the gap behind its entry
WriteVRAMBufferBody:
        lda ZP_PPUCTRL
        and #$FB
        sta ZP_PPUCTRL
        sta PPUCTRL
        ldx PPUSTAT
        ldy #$00
WvbNext:
        lda $0302,y
        bpl @rec
        sta $0302
        lda #$00
        sta $0301
        rts
@rec:   sta PPUADDR
        cmp #$3F
        bne @plain
        VramRun
        lda #$3F                        ; the palette-mirror reset
        sta PPUADDR
        stx PPUADDR
        stx PPUADDR
        stx PPUADDR
        jmp WvbNext
@plain: VramRun
        nop
        jmp WvbNext
        .assert .hibyte(WriteVRAMBufferBody) = .hibyte(* - 1), lderror, "WriteVRAMBuffer must sit in one page"

        .segment "LoadTileset"
        .export LoadTileset
LoadTileset:
        jmp LoadTilesetBody
; The rest of the slot (to the next pinned entry, UploadObject) holds two plane routines and the dispatch tables. The tables sit so that TileLo crosses
; a page from index 8 on: the read of TileLo,x then costs one cycle more for plane types 2 and 3, as in the code this replaces (TileHi never crosses).
PlXor:  ldx #$08
@l:     lda ($00),y
        eor $03
        sta PPUDATA
        iny
        dex
        bne @l
        rts
PlFill: ldx #$08
        lda $03
@l:     sta PPUDATA
        dex
        bne @l
        rts
RdSkip: ldx #$08
@l:     lda PPUDATA
        dex
        bne @l
        rts
        .res 45 - 9
TileLo: .lobytes TWr0-1, TWr0-1, TRd0-1, TRd0-1, TWr1-1, TWr1-1, TRd1-1, TRd1-1, TWr2-1, TWr2-1, TRd2-1, TRd2-1, TWr3-1, TWr3-1, TRd3-1, TRd3-1
TileHi: .hibytes TWr0-1, TWr0-1, TRd0-1, TRd0-1, TWr1-1, TWr1-1, TRd1-1, TRd1-1, TWr2-1, TWr2-1, TRd2-1, TRd2-1, TWr3-1, TWr3-1, TRd3-1, TRd3-1
        .assert TileLo = $EBF8, error, "LoadTileset: TileLo must sit at $EBF8 (it crosses a page from index 8)"

        .segment "UploadObject"
        .export UploadObject
UploadObject:
        jmp UploadObjectBody
; The free space up to ResetEntry holds what PrepareVRAMString and PrepareVRAMStrings cost in time, and VRAMStructWrite's body;
; the bodies left in HIGH keep their size.
AddStringSlow:                          ; PrepareVRAMString: 224 cycles and 41 a byte when the string fits
        AddStringBody 13, 21, 23, 39, 12, 0, 36

        .res 64                         ; the routine below starts a page: a branch across one costs a cycle
; The VRAM structure: address (big-endian), a control byte (bit 7 step 32, bit 6 fill, bits 5-0 length, 0 is 64), the data; $4C calls a substructure, $60 returns, bit 7 set ends.
; The status is read before every record (X keeps the last), PPUCTRL is written once per record, and a record at $3Fxx ends with the palette-mirror reset.
; A call leaves carry set; the pointer add keeps its carry and overflow for the exit flags. Page zero: only the pointer at $00/$01 (and $05/$06 from FetchDirectPtr).
VRAMStructBody:
        jsr FetchDirectPtr
@rec:   ldx PPUSTAT
        ldy #$00
        lda ($00),y
        bpl @r2
        rts                             ; the end: A = its byte, X = the status, Y = 0, N = 1
@r2:    cmp #$4C
        beq @call
        cmp #$60
        beq @ret
        sta PPUADDR
        pha                             ; the high byte, for the palette rule
        iny
        lda ($00),y
        sta PPUADDR
        iny
        lda ($00),y
        tax                             ; the control byte
        lda ZP_PPUCTRL                  ; step 32 from bit 7: it costs one cycle less than step 1
        ora #$04
        cpx #$80
        bcs @s1
        and #$FB
@s1:    sta ZP_PPUCTRL
        sta PPUCTRL
        iny
        txa
        asl                             ; N = fill
        php
        txa
        and #$3F
        bne @l1
        lda #$40
@l1:    tax                             ; the count
        plp
        bmi @fill
@c:     lda ($00),y                     ; 18 cycles a byte, and one more when the read crosses a page
        sta PPUDATA
        iny
        nop
        dex
        bne @c
        beq @adv
@adv:   pla
        cmp #$3F                        ; 19 cycles with the palette-mirror reset, 5 without: 14 apart
        beq @pal
        jmp @np
@pal:   sta PPUADDR
        stx PPUADDR
        stx PPUADDR
        stx PPUADDR
@np:    tya
        clc
        adc $00
        sta $00
        lda $01
        adc #$00
        sta $01
        jmp @rec
@call:  lda $01
        pha
        lda $00
        pha
        iny
        lda ($00),y
        tax
        iny
        lda ($00),y
        sta $01
        stx $00
        sec
        jmp @rec
@ret:   jmp @r2x                        ; 11 cycles: a call and its return cost 115
@r2x:   nop
        nop
        nop
        nop
        pla
        clc
        adc #$03
        sta $00
        pla
        adc #$00
        sta $01
        jmp @rec
@fill:  lda ($00),y                     ; 17 cycles a byte
@f:     sta PPUDATA
        nop
        nop
        nop
        nop
        dex
        bne @f
        pla                             ; a fill's own end: the carry set stands for the INY of the data byte, two cycles less
        cmp #$3F
        beq @fpal
        jmp @fnp
@fpal:  sta PPUADDR
        stx PPUADDR                     ; X = 0
        stx PPUADDR
        stx PPUADDR
@fnp:   tya
        sec
        adc $00
        sta $00
        lda $01
        adc #$00
        sta $01
        jmp @rec
        .assert .hibyte(VRAMStructBody) = .hibyte(* - 1), lderror, "VRAMStructWrite: the body must sit in one page"

; ---------------------------------------------------------------------------------------------------------------------------------------
; Bodies
; ---------------------------------------------------------------------------------------------------------------------------------------
        .segment "HIGH"

        .res 14                         ; what follows keeps its address
MemFillBody:                            ; (last - first + 1) mod 256 pages from the last down, index 0 first and then $FF down to 1, 29 + 2825 cycles a page.
        sty $01                         ; The pointer in $00/$01 is read at every store and a fill can go through it, so the pages are counted in X
        tay                             ; the value
        txa
        clc
        sbc $01                         ; first - last - 1: C set only if the first page is above the last; the count runs from here up to 0
        tax
        tya
        ldy #$00
        sty a:$0000                     ; absolute, for its cycle
@page:  sta ($00),y
        ldy #$FF
@b:     sta ($00),y
        dey
        bne @b
        dec $01
        inx
        bne @next
        clv                             ; what it leaves: X = Y = 0, Z set, N and V clear, $01 = the first page minus one
        rts
@next:  jmp @page                       ; Y is 0
        .assert .hibyte(MemFillBody) = .hibyte(* - 1), lderror, "MemFill: the fill loop must sit in one page"

        .res 25                         ; what follows keeps its address

        .res 30                         ; Pixel2NamConv too

        .res 28                         ; and Nam2PixelConv

ReadPadsBody:                           ; latch with $FB, then 8 bits: $F5 pad 1, $00 expansion 1, $F6 pad 2, $01 expansion 2
        lda $00                         ; three cycles; V stays the caller's
        lda ZP_4016
        ora #$01
        sta JOY1
        lda ZP_4016
        sta JOY1
        ldx #$08
@l:     lda JOY1
        lsr
        rol ZP_PAD1
        lsr
        rol $00
        lda JOY2
        lsr
        rol ZP_PAD2
        lsr
        rol $01
        dex
        bne @l
        rts

ReadOrDownVerifyBody:                   ; all four reads must agree before they are OR'ed
        jsr ReadPadsBody
@r:     lda ZP_PAD1
        sta $02
        lda $00
        sta $03
        lda ZP_PAD2
        sta $04
        lda $01
        sta $05
        jsr ReadPadsBody
        lda ZP_PAD1
        cmp $02
        bne @r
        lda $00
        cmp $03
        bne @r
        lda ZP_PAD2
        cmp $04
        bne @r
        lda $01
        cmp $05
        bne @r
        jsr OrPads
        jmp PadsDown

ReadDownExpBody:                        ; pads, then the expansion bits to $F7/$F8; four edge bytes against the raw values kept in $F1-$F4
        jsr ReadPadsBody
        lda $00
        sta ZP_PAD1HELD
        lda $01
        sta ZP_PAD2HELD
        ldx #$03
@l:     ldy ZP_PAD1,x                   ; the raw value
        tya
        eor $F1,x
        and ZP_PAD1,x                   ; new = current and not previous
        sta ZP_PAD1,x
        sty $F1,x
        dex
        bpl @l
        rts                             ; A = the pad 1 edges, X = $FF, Y = the raw pad 1, C from the read

VRAMFillBody:                           ; A = high address: below $20 pattern data, Y x 256 bytes of X; else a nametable of X and its attributes of Y
        sta $00
        stx $01
        sty $02
        lda ZP_PPUCTRL
        and #$FB
        sta ZP_PPUCTRL
        sta PPUCTRL
        lda PPUSTAT
        lda $00
        sta PPUADDR
        ldy #$00
        sty PPUADDR
        cmp #$20
        bcc @pat
        txa                             ; a name table: four pages of X, then the attribute table of the last page
        ldx #$04
@a:     sta PPUDATA
        dey
        bne @a
        dex
        bne @a
        lda $00
        adc #$02                        ; C is set: the high byte plus 3
        sta PPUADDR
        lda #$C0
        sta PPUADDR
        lda $02
        ldy #$40
@c:     sta PPUDATA
        dey
        bne @c
        lda #$C0
        ldy $02
        ldx $01                         ; N and Z from X, C from the high byte plus 3
        rts
@pat:   lda $00                         ; 5 cycles of pad: the table costs 71 and 2,308 a page
        nop
        ldx $02                         ; pattern data: Y pages (0 is 256)
        lda $01
@p:     sta PPUDATA
        dey
        bne @p
        dex
        bne @p
        lda $00                         ; A = the high byte, C clear from the compare
        ldy $02
        ldx $01                         ; N and Z from X
        rts

; UploadObject's pass 2. One tile a sprite; the pad is in front of each loop, so that the first sprite does not take it. A column's end: matched flips (00, 11)
; left no column count and leave at once; the others (10, 01) step $0A and go round again.

; flags 00 and 10, sequential tiles: Y = the tile number, X = the slot
UoAsPad:
        CyclePad 30
UoAsFirst:
        tya
        sta $0201,x
        inx
        inx
        inx
        inx
        iny
        dec $0B
        bne UoAsPad
        lda $05
        beq UoEnd00
        lda $04
        sta $0B
        tya
        clc
        adc $0A
        tay
        nop
        nop
        dec $05
        bne UoAsPad
        ldy $07                         ; flags 10: A = Y = the last tile number, C set
        dey
        tya
        sec
        ldx #$00
        rts
UoEnd00:
        inx                             ; A = 4 x sprites + 1 + offset; Y = the loop's: one past the last tile
        txa
        ldx #$00
        clc
        rts
        .assert .hibyte(UoAsPad) = .hibyte(* - 1), lderror, "UploadObject: pass 2 must sit in one page"


Uo10:   ldy #$0A                        ; flags 10: the columns from the last one, each ascending
        lda ($00),y
        and #$0F
        sta $05
        ldy $03
        beq @s
        lda $0B                         ; the sprites
        sec
        sbc $04
        tay                             ; the last column's first index
        lda $04
        sta $0B
        asl
        eor #$FF
        clc
        adc #$01
        sta $0A                         ; -2 x rows from one column's end to the next one's start
        ldx $0C
        PadA 32
        jmp UoBnFirst
@s:     lda $0B
        clc
        adc $02
        sta $07                         ; one past the last tile
        sec
        sbc $04
        tay
        lda $04
        sta $0B
        asl
        eor #$FF
        clc
        adc #$01
        sta $0A
        ldx $0C
        PadA 31
        jmp UoAsFirst


; flags 00 and 10, table tiles: Y = the index, X = the slot
UoBnPad:
        CyclePad 26
UoBnFirst:
        lda ($02),y
        sta $0201,x
        inx
        inx
        inx
        inx
        iny
        dec $0B
        bne UoBnPad
        lda $05
        beq UoBnEnd00
        lda $04
        sta $0B
        tya
        clc
        adc $0A
        tay
        nop
        nop
        dec $05
        bne UoBnPad
        ldy #$FF                        ; flags 10: A = Y = $FF
        tya
        clc
        ldx #$00
        rts
UoBnEnd00:
        inx
        txa
        ldx #$00
        clc
        rts
        .assert .hibyte(UoBnPad) = .hibyte(* - 1), lderror, "UploadObject: pass 2 must sit in one page"
        .res 229 - 201

; A = high address, X = low address, Y = length, then the pointer: the string goes to the buffer if it fits ($0300 holds the biggest index). The address is kept
; at $02 (low) and $03 (high), and the text pointer stays at its start.
PrepareStringBody:
        sta $03
        stx $02
        sty $04
        jsr FetchDirectPtr
        ldy #$00
        jmp AddStringSlow

; flags 11 and 01, sequential tiles: Y = the tile number; X steps down before each tile
UoEsPad:
        CyclePad 27
UoEsFirst:
        dex
        dex
        dex
        dex
        tya
        sta $0201,x
        iny
        dec $0B
        bne UoEsPad
        lda $05
        beq UoEsEnd11
        lda $04
        sta $0B
        txa
        clc
        adc $0A
        tax
        nop
        nop
        dec $05
        bne UoEsPad
        tya                             ; flags 01: A = Y = one past the last tile
        ldx #$00
        clc
        rts
UoEsEnd11:
        ldx $07                         ; flags 11: A = 4 x sprites + 1 + offset; Y = the last tile number
        inx
        txa
        dey
        ldx #$00
        clc
        rts
        .assert .hibyte(UoEsPad) = .hibyte(* - 1), lderror, "UploadObject: pass 2 must sit in one page"

; flags 11 and 01, table tiles: Y = the index
UoFbPad:
        CyclePad 23
UoFbFirst:
        dex
        dex
        dex
        dex
        lda ($02),y
        sta $0201,x
        iny
        dec $0B
        bne UoFbPad
        lda $05
        beq UoFbEnd11
        lda $04
        sta $0B
        txa
        clc
        adc $0A
        tax
        nop
        nop
        dec $05
        bne UoFbPad
        tya                             ; flags 01: A = Y = the sprites
        ldx #$00
        clc
        rts
UoFbEnd11:
        ldx $07
        inx
        txa
        ldy #$FF
        ldx #$00
        clc
        rts
        .assert .hibyte(UoFbPad) = .hibyte(* - 1), lderror, "UploadObject: pass 2 must sit in one page"
        .res 145 - 120

        .res 31                         ; ReadVRAMBuffer sits at its entry

        .res 54 - 4                     ; GetVRAMBufferByte sits at its entry; 3 of its bytes go to the keyboard read below, 1 to LoadTileset

ReadKeyboardBody:                       ; the Famicom keyboard peripheral: nine rows from $08 down to $00, two nibbles each; a row with no answer ends the read
        lda ZP_4016
        and #$F8
        sta ZP_4016
        tay                             ; Y = the latch mirror
        ora #$05
        sta JOY1
        jsr KbRts                       ; 12 cycles for the keyboard to reset
        ldx #$08
@row:   tya
        ora #$04
        sta JOY1
        jsr KbWait
        lda JOY2
        lsr                             ; carry = bit 0
        and #$0F
        beq @none                       ; the low nibble of the row: nothing answered
        sta $09
        tya
        ora #$06
        sta JOY1
        jsr KbWait
        lda JOY2
        asl
        asl
        asl
        and #$F0
        ora $09
        eor #$FF
        sta $00,x
        dex
        bpl @row
        .assert .hibyte(@row) = .hibyte(*), lderror, "ReadKeyboard: the row loop must sit in one page"
        sty JOY1
        lda #$FF                        ; X = $FF
        rts
@none:  nop
        sty JOY1                        ; A = 0, X = the row
        rts

KbWait:                                 ; 50 cycles with the call; A is lost, V is kept
        lda #$40
@w:     lsr
        bne @w
        .assert .hibyte(@w) = .hibyte(*), lderror, "KbWait: the loop must sit in one page"
        nop
KbRts:  rts

; LoadTileset: A = low address nibble in bits 7-4 and flags in 3-0 (bit 0 fill, bit 1 read, bits 3-2 plane type), Y = high address, X = tiles, the pointer after the JSR
; Page zero: $00/$01 the source pointer, $02 the tile count, $03 the fill byte, $04 the flags; $05 and $06 are not touched. The pointer is fetched inline (the
; FetchDirectPtr sequence, same reads, without its scratch). Exit: A = the pointer's high byte, $02 = 0, $03 = the fill byte, $04 = A as passed,
; X = Y = 0, Z set, N clear, carry = the read flag.
; Cost, entry to return: a fixed part by plane type, read flag (+3) and fill bit (+4), a cost per tile by type and read flag, and one cycle for each page cross
; of a source read. Every other path takes the same time whatever the data, so no branch here or in the plane routines may cross a page.
LoadTilesetBody:
        pha                             ; the whole of A: it gives the low address now and goes back to $04 at the exit
        and #$0F
        sta $04                         ; the flags: the table index (bit 1 is the read flag, bits 3-2 the type)
        stx $02
        lda ZP_PPUCTRL
        and #$FB
        sta ZP_PPUCTRL
        sta PPUCTRL
        lda PPUSTAT
        sty PPUADDR                     ; both address bytes go out ahead of the pointer fetch
        tsx
        lda $0101,x                     ; the pushed A
        and #$F0
        sta PPUADDR
        lda $0102,x
        sta $00
        clc
        adc #$02
        sta $0102,x
        lda $0103,x
        sta $01
        adc #$00
        sta $0103,x
        ldy #$01
        lda ($00),y
        tax
        iny
        lda ($00),y
        sta $01
        stx $00
        lda $04
        lsr                             ; carry = the fill bit
        ldx #$00
        bcc @nf                         ; the set path is 4 cycles longer
        dex
        bcs @nf
@nf:    stx $03                         ; the fill byte
        lsr                             ; carry = the read flag, A = the plane type
        beq @typed                      ; type 0: straight on
        and #$02
        beq @one                        ; type 1: 6 cycles more than type 0
        nop                             ; types 2 and 3: 10 more
        nop
        bne @typed                      ; always
@one:   nop
@typed: bcc @go
        lda PPUDATA                     ; the first read of a buffered address is stale
@go:    ldy #$00                        ; and on into the first tile
TsTile: ldx $04
        lda TileHi,x
        pha
        lda TileLo,x
        pha
        rts
; Each plane routine ends with a per-tile pad (PadN) so a tile costs the documented number of cycles (write +27/+26/+25/+3, read +91/+93/+95/+126 for
; plane types 0 to 3). The pad sits in the tile loop, not after it. The loop's back-branch is a beq over a jmp (the body outgrew a branch's reach).
TWr0:   jsr PlData
        jsr PlData
        PadN 21
        jmp TNext
TWr1:   jsr PlData
        jsr PlFill
        PadN 20
        jmp TNext
TWr2:   jsr PlFill
        jsr PlData
        PadN 19
        jmp TNext
TWr3:   jsr PlXor
        ldy #$00                        ; the same eight source bytes again
        jsr PlData
        PadN 3
        jmp TNext
TRd0:   jsr RdData
        jsr RdData
        PadN 85
        jmp TNext
TRd1:   jsr RdData
        jsr RdSkip
        PadN 87
        jmp TNext
TRd2:   jsr RdSkip
        jsr RdData
        PadN 86
        jmp TNext
TRd3:   jsr PlXor                       ; not read-only: the destination's eight bytes go out first, each XOR the fill byte, one address past the start
        ldy #$00
        jsr RdData                      ; then eight reads into them: the stale one, then the tile's bytes 9 to 15
        PadN 38
TNext:  tya
        clc
        adc $00
        sta $00
        bcc @same                       ; both ways take 10 cycles to @n, with or without a carry into the high byte
        inc $01
        bcs @n
@same:  nop
        nop
        bcc @n
@n:     ldy #$00
        dec $02
        bne @more                       ; the exit is in line: the last tile costs 4 cycles less than the others
        pla
        sta $04                         ; the whole of A as passed
        lsr
        lsr                             ; carry = the read flag
        lda $01
        ldx $02                         ; zero: X = 0, Z set
        rts
@more:  jmp TsTile
PlData: ldx #$08
@l:     lda ($00),y
        sta PPUDATA
        iny
        dex
        bne @l
        rts
RdData: ldx #$08
@l:     lda PPUDATA
        sta ($00),y
        iny
        dex
        bne @l
        rts

; UploadObject: $00/$01 = the 12-byte object (render flag, y, y fraction, x, x fraction, frame, tile pointer big-endian, flags, palette, size nibbles, OAM offset)
; Render flag 0 draws, a negative one hides, a positive one returns at once (77 cycles; no rows 39, no columns 54). Page zero: $02-$0C only.
; A drawn object costs c0 + cn x sprites + cw x columns (and one for a tile table read across a page), by flag bits 4 and 0 and by sequential or table tiles:
;   00: 189/182, 130/129, 26    01: 192/185, 127/126, 57    10: 220/213, 130/129, 57    11: 209/202, 127/126, 26
; Pass 1 writes Y, attribute and X column by column (an object that runs past the OAM page goes on in page 3) and adds frame x sprites to the tile base; the
; first sprite's share is written while the structure is read. Pass 2 writes the tile numbers with an 8-bit offset that wraps inside page 2. A base under $100
; gives the numbers themselves, else they are read from there. Exits: X = 0, Z set, N clear; see each one for A, Y and C.
UoNoRows:                               ; A = 0, X = 0, Y = $0A
        lda #$00
        tax
        nop
        rts
UoNoCols:
        PadN 15
        ldx #$00                        ; A = 0, Y = $0A
        rts

UploadObjectBody:
        ldy #$00
        lda ($00),y
        beq @draw
        bmi @draw
        jmp UoNotDrawn
@draw:  tax                             ; bit 7: hidden
        ldy #$0A
        lda ($00),y
        cmp #$10
        bcc UoNoRows
        and #$0F
        beq UoNoCols
        sta $05                         ; columns
        lda ($00),y
        lsr
        lsr
        lsr
        lsr
        sta $04                         ; rows
        sta $0A                         ; rows left in the first column
        iny
        lda ($00),y
        sta $0C                         ; the OAM offset
        ldy #$01
        lda ($00),y
        cpx #$80
        bcc @y0
        lda #$F4                        ; hidden: every Y stays $F4
@y0:    ldx $0C
        sta $07                         ; the Y of a column's first sprite
        sta $0200,x
        ldy #$08
        lda ($00),y                     ; flags: bit 0 to attribute bit 7, bit 4 to bit 6
        and #$11
        cmp #$10
        and #$01
        ror
        ror
        sta $09
        iny
        lda ($00),y
        and #$23
        ora $09
        sta $09                         ; the attribute, and pass 2's flips
        sta $0202,x
        ldy #$03
        lda ($00),y
        sta $08                         ; the X of the column
        sta $0203,x
        ldy #$05
        lda ($00),y
        sta $06                         ; the frame
        ldy #$07
        lda ($00),y
        clc
        adc $06
        sta $02                         ; the tile base, one frame added for the first sprite
        dey
        lda ($00),y
        adc #$00
        sta $03
        lda #$01
        sta $0B                         ; sprites
        lda $07
        cmp #$F4                        ; $F4 stays $F4, five cycles sooner
        beq @hold
        clc
        adc #$08
        nop
@hold:  tay                             ; Y = the next sprite's Y
        txa
        clc
        adc #$04
        tax
        bcs UoWrap
        bcc UoRowEnd

UoWrap:                                 ; the OAM offset has passed the page: after the last sprite, go on as if it had not (same cycles)
        lda a:$000A
        cmp #$01
        bne @on
        lda $05
        cmp #$01
        bne @on
        dec $05
        jmp UoTiles
@on:    jmp Uo3Next

UoCol:  ldy $07                         ; Y = the sprite's Y
        lda $04
        sta $0A                         ; rows left
UoRow:  tya
        sta $0200,x
        cmp #$F4
        beq @hold                       ; $F4 stays $F4
        clc
        adc #$08
        tay
@hold:  lda $09
        sta $0202,x
        lda $08
        sta $0203,x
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
        bcs UoWrap
UoRowEnd:
        dec $0A
        bne UoRow
        lda $08
        clc
        adc #$08
        sta $08
        dec $05
        bne UoCol
        .assert .hibyte(UoCol) = .hibyte(* - 1), lderror, "UploadObject: pass 1 must sit in one page"

UoTiles:                                ; X = 4 x sprites + the offset
        bit $09
        bmi UoUpward
        bvs @ten
        ldx $0C                         ; flags 00: the tiles ascend from the base, slot after slot
        ldy $03
        beq @s
        ldy #$00
        PadA 36
        jmp UoBnFirst
@s:     lda $02
        tay
        PadA 43
        jmp UoAsFirst
@ten:   jmp Uo10
UoUpward:
        bvs @eleven
        jmp Uo01
@eleven:
        stx $07                         ; flags 11: the tiles ascend from the base, from the last slot back to the first
        ldy $03
        beq @s11
        ldy #$00
        PadA 46
        jmp UoFbFirst
@s11:   lda $02
        tay
        PadA 52
        jmp UoEsFirst
        .res 25                     ; free: what follows keeps its address
