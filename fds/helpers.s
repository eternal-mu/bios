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
ReadVRAMBuffer:
        jmp ReadVRAMBufferBody

        .segment "GetVRAMBufferByte"
        .export GetVRAMBufferByte
GetVRAMBufferByte:
        jmp GetVRAMBufferByteBody

; ---------------------------------------------------------------------------------------------------------------------------------------
; Slots with a JMP to a body in HIGH
; ---------------------------------------------------------------------------------------------------------------------------------------
        .segment "MemFill"
        .export MemFill
MemFill:
        jmp MemFillBody

        .segment "CounterLogic"
        .export CounterLogic
CounterLogic:
        jmp CounterLogicBody

        .segment "Pixel2NamConv"
        .export Pixel2NamConv
Pixel2NamConv:
        jmp Pixel2NamBody

        .segment "Nam2PixelConv"
        .export Nam2PixelConv
Nam2PixelConv:
        jmp Nam2PixelBody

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

        .segment "PrepareVRAMString"
        .export PrepareVRAMString
PrepareVRAMString:
        jmp PrepareStringBody

        .segment "PrepareVRAMStrings"
        .export PrepareVRAMStrings
PrepareVRAMStrings:
        jmp PrepareStringsBody

        .segment "ReadKeyboard"
        .export ReadKeyboard
ReadKeyboard:
        jmp ReadKeyboardBody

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

; ---------------------------------------------------------------------------------------------------------------------------------------
; Bodies
; ---------------------------------------------------------------------------------------------------------------------------------------
        .segment "HIGH"

MemFillBody:                            ; A = value, X = first page, Y = last page: from the last page down, index 0 first and then $FF down to 1
        sty $01
        cpx $01                         ; C = first >= last, Z = equal (carry is set only when the first page is above the last)
        bne @ne
        nop
        nop                             ; four cycles (six before the clv below): the equal-pages path keeps the one page figure of the cycle probe
@go:    ldy #$00
        sty $00
@page:  sta ($00),y
        ldy #$FF
@b:     sta ($00),y
        dey
        bne @b
        cpx $01
        bne @more
        dec $01                         ; $01 = the first page minus one
        clc
        clv                             ; the routine's last subtract leaves V clear
        ldx #$00                        ; Z set, N clear, Y = 0
        rts
@more:  dec $01
        jmp @page                       ; Y is 0
@ne:    bcc @go                         ; first below last
        jsr @go                         ; first above last: down through page zero and wrapping to the first page; C = 0 here
        sec
        rts

CounterLogicBody:                       ; X = first counter, A = last counter that always counts, Y = last counter of the group that counts on the wrap
        stx $00
        dec $00,x
        bpl @n
        lda #$09
        sta $00,x
        tya
@n:     tax                             ; the last counter of the group
        cpx $00
        beq @o
@l:     lda $00,x
        beq @z
        dec $00,x
@z:     dex
        cpx $00
        bne @l
@o:     rts                             ; X = the first counter, Z and C set, N clear

Pixel2NamBody:                          ; $02 = y, $03 = x: $00/$01 = the nametable address; A = $01, C = bit 2 of x
        lda $02
        lsr
        lsr
        lsr
        lsr
        lsr
        lsr
        ora #$20
        sta $00
        lda $02
        asl
        asl
        and #$E0
        sta $01
        lda $03
        lsr
        lsr
        lsr
        ora $01
        sta $01
        rts

Nam2PixelBody:                          ; $00/$01 = a nametable address: $02 = y, $03 = x; A = $02, C = bit 1 of $01
        lda $01
        asl
        asl
        asl
        sta $03
        lda $00
        asl
        asl
        asl
        asl
        asl
        asl
        sta $02
        lda $01
        lsr
        lsr
        and #$38
        ora $02
        sta $02
        rts

ReadPadsBody:                           ; latch with $FB, then 8 bits: $F5 pad 1, $00 expansion 1, $F6 pad 2, $01 expansion 2
        bit $00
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
        jsr ReadPads
@r:     lda ZP_PAD1
        sta $02
        lda $00
        sta $03
        lda ZP_PAD2
        sta $04
        lda $01
        sta $05
        jsr ReadPads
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
        jsr ReadPads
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
        bcs @nt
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
@nt:    lda $01                         ; four pages of X, then the attribute table of the last page
        ldx #$04
@a:     sta PPUDATA
        dey
        bne @a
        dex
        bne @a
        lda $00
        clc
        adc #$03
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
        lda ZP_PPUCTRL
        and #$FB
        cpx #$80
        bcc @s1
        ora #$04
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
@c:     lda ($00),y
        sta PPUDATA
        iny
        dex
        bne @c
        beq @adv
@fill:  lda ($00),y
@f:     sta PPUDATA
        dex
        bne @f
        iny
@adv:   pla
        cmp #$3F
        bne @np
        sta PPUADDR
        lda #$00
        sta PPUADDR
        sta PPUADDR
        sta PPUADDR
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
@ret:   pla
        clc
        adc #$03
        sta $00
        pla
        adc #$00
        sta $01
        jmp @rec

WriteVRAMBufferBody:                    ; the buffer at $0302 is a VRAM structure without fill, step 32 or calls; afterwards it is empty
        lda ZP_PPUCTRL
        and #$FB
        sta ZP_PPUCTRL
        sta PPUCTRL
        ldx PPUSTAT
        ldy #$00
@e:     lda $0302,y
        bmi @d
        sta PPUADDR
        pha                             ; the high byte
        iny
        lda $0302,y
        sta PPUADDR
        iny
        lda $0302,y
        iny
        tax                             ; the count (0 is 256)
@c:     lda $0302,y
        sta PPUDATA
        iny
        dex
        bne @c
        pla
        cmp #$3F                        ; carry: the high byte was $3F or more
        bne @e
        sta PPUADDR                     ; the palette-mirror reset
        lda #$00
        sta PPUADDR
        sta PPUADDR
        sta PPUADDR
        beq @e
@d:     sta $0302
        lda #$00
        sta $0301
        rts

; A = high address, X = low address, Y = length, then the pointer: the string goes to the buffer if it fits ($0300 holds the biggest index). The address is kept
; at $02 (low) and $03 (high), and the text pointer stays at its start.
PrepareStringBody:
        sta $03
        stx $02
        sty $04
        jsr FetchDirectPtr
        ldy #$00
        jmp AddString

; A = high address, X = low address, then the pointer: a width/height byte and height rows of width bytes, put as strings one nametable row apart
PrepareStringsBody:
        sta $03
        stx $02
        jsr FetchDirectPtr
        ldy #$00
        lda ($00),y
        pha
        and #$0F
        sta $04
        pla
        lsr
        lsr
        lsr
        lsr
        pha                             ; the rows left, on the stack
        ldy #$01                        ; the text index (the size byte is the first): it runs on from row to row
@r:     pla
        beq @ok
        sec
        sbc #$01
        pha
        jsr AddString
        bcs @bad
        iny
        jmp @r
@ok:    dey                             ; Y = the index of the last text byte
        lda #$FF
        rts
@bad:   pla                             ; did not fit: A = 1, C = 1, X = $0301, back to the caller at once
        lda #$01
        rts

; $02/$03 address (low, high), $04 length (0 is 256), Y = the index of the first byte of the data at ($00). Every byte put moves the fill index up, and one that reaches the limit in $0300 ends the call:
; $FF goes to the old fill index, which stays in $0301, and A = 1, C = 1, X = $0301. Else $0301 = the new index, A = $FF, Y = the offset of the last byte, the address
; one row on (its high-byte add leaves C and V), $05 = 0 (the count) and $06 = 0.
AddString:
        ldx $0301
        lda $03
        sta $0302,x
        inx
        cpx $0300
        bcs @full
        lda $02
        sta $0302,x
        inx
        cpx $0300
        bcs @full
        lda $04
        sta $0302,x
        inx
        cpx $0300
        bcs @full
        lda $04
        sta $05                         ; the bytes left: 0 is 256
@c:     lda ($00),y
        sta $0302,x
        inx
        cpx $0300
        bcs @full
        iny
        dec $05
        bne @c
        lda #$FF
        sta $0302,x
        stx $0301
        dey                             ; the index of the last byte
        lda $02
        clc
        adc #$20
        sta $02
        lda $03
        adc #$00
        sta $03
        lda #$00
        sta $06
        lda #$FF
        rts
@full:  ldx $0301
        lda #$FF
        sta $0302,x
        lda #$01
        sec
        rts

ReadVRAMBufferBody:                         ; X = start, Y = structures: address (2 bytes, big-endian) then the byte read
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

GetVRAMBufferByteBody:                  ; X = start, Y = structure (from 1), $00/$01 = address wanted: A = the byte, carry clear if it was read
@l:     dey
        beq @g
        inx
        inx
        inx
        jmp @l
@g:     txa
        tay                             ; Y = the entry
        lda $0300,x
        cmp $00
        bne @n1
        lda $0301,x
        cmp $01
        bne @n2
        inx
        inx
        lda $0300,x
        clc
        rts
@n1:    lda $00
        sta $0300,x
        iny
        lda $01                         ; A = the key's second byte, N and Z from it
        sta $0301,x
        sec
        rts
@n2:    inx
        iny
        lda $01
        sta $0300,x
        sec
        rts


ReadKeyboardBody:                       ; the Famicom keyboard peripheral: nine rows from $08 down to $00, two nibbles each; a row with no answer ends the read
        lda ZP_4016
        and #$F8
        sta ZP_4016
        tay                             ; Y = the latch mirror
        ora #$05
        sta JOY1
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
        sty JOY1
        lda #$FF                        ; X = $FF
        rts
@none:  sty JOY1                        ; A = 0, X = the row
        rts

KbWait:                                 ; 50 cycles with the call; A is lost
        lda #$07
        sec
@w:     sbc #$01
        bne @w
        rts

; LoadTileset: A = low address nibble in bits 7-4 and flags in 3-0 (bit 0 fill, bit 1 read, bits 3-2 plane type), Y = high address, X = tiles, the pointer after the JSR
; Page zero: $00/$01 the source pointer, $02 the tile count, $03 the fill byte, $04 the flags; $05 and $06 are not touched. The pointer is fetched inline (the
; FetchDirectPtr sequence, same reads and cycles, without its scratch). Exit: A = the pointer's high byte, $02 = 0, $03 = the fill byte, $04 = the flags,
; X = Y = 0, Z set, N clear, carry = the read flag. The three NOPs and the exit sequence keep the cost of the old code.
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
        PadN 27
        jmp TNext
TWr1:   jsr PlData
        jsr PlFill
        PadN 26
        jmp TNext
TWr2:   jsr PlFill
        jsr PlData
        PadN 25
        jmp TNext
TWr3:   jsr PlXor
        tya
        sec
        sbc #$08
        tay
        jsr PlData
        PadN 3
        jmp TNext
TRd0:   jsr RdData
        jsr RdData
        PadN 91
        jmp TNext
TRd1:   jsr RdData
        jsr RdSkip
        PadN 93
        jmp TNext
TRd2:   jsr RdSkip
        jsr RdData
        PadN 95
        jmp TNext
TRd3:   jsr RdSkip
        jsr RdData
        PadN 126
TNext:  tya
        clc
        adc $00
        sta $00
        bcc @n
        inc $01
@n:     ldy #$00
        dec $02
        beq @done
        jmp TsTile
@done:
        pla
        sta $04                         ; the whole of A as passed
        lsr
        lsr
        lda $01
        ldx #$00
        nop                             ; 2 cycles: the PPUADDR high byte no longer goes through $03 (-6) and the exit restores $04 from the stack (+4)
        rts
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


LoadTilesetBody:
        sta $04
        stx $02
        lda ZP_PPUCTRL
        and #$FB
        sta ZP_PPUCTRL
        sta PPUCTRL
        lda PPUSTAT
        sty PPUADDR                     ; the high address byte goes out first, ahead of the pointer fetch (the same writes in the same order)
        tsx
        lda $0101,x
        sta $00
        clc
        adc #$02
        sta $0101,x
        lda $0102,x
        sta $01
        adc #$00
        sta $0102,x
        ldy #$01
        lda ($00),y
        tax
        iny
        lda ($00),y
        sta $01
        stx $00
        lda $04
        and #$F0
        sta PPUADDR
        lda $04
        lsr
        lda #$00
        bcc @nf
        lda #$FF
@nf:    sta $03                         ; the fill byte
        lda $04
        pha                             ; the whole of A as passed: it goes back to $04 at the exit
        and #$0F
        sta $04                         ; the flags: the table index (bit 1 is the read flag, bits 3-2 the type)
        and #$02
        beq @go
        lda PPUDATA                     ; the first read of a buffered address is stale
@go:    ldy #$00
        jmp TsTile
        .res 10

; UploadObject: $00/$01 = the 12-byte object (render flag, y, y fraction, x, x fraction, frame, tile pointer big-endian, flags, palette, size nibbles, OAM offset)
; Render flag 0 draws, a negative one hides, a positive one returns at once. Page zero: $02-$0C only. Pass 1 writes Y, attribute and X through a 16-bit pointer
; (a long object runs into page 3); pass 2 writes the tile numbers with an 8-bit offset that wraps inside page 2.
UploadObjectBody:
        ldy #$00
        lda ($00),y
        beq @draw
        bmi @draw
        pha                             ; $01-$7F: nothing is drawn, A = the flag, X = byte 1
        iny
        lda ($00),y
        tax
        pla
@none: rts
@draw:  sta $0C                         ; bit 7 set: hide
        ldy #$0A
        lda ($00),y
        and #$0F
        beq @none
        sta $05                         ; columns
        lda ($00),y
        lsr
        lsr
        lsr
        lsr
        beq @none
        sta $04                         ; rows
        ldy #$0B
        lda ($00),y
        sta $02                         ; the OAM pointer, 16-bit
        lda #$02
        sta $03
        ldy #$01
        lda ($00),y
        ldx $0C
        bpl @y0
        lda #$F4                        ; hidden: every Y stays $F4
@y0:    sta $07                         ; the Y of the first row
        ldy #$03
        lda ($00),y
        sta $08                         ; the X of the first column
        ldy #$08
        lda ($00),y
        sta $06                         ; flags: bit 4 mirrors the columns, bit 0 the rows
        ldy #$09
        lda ($00),y
        and #$23
        sta $09                         ; the attribute
        lda $06
        lsr
        bcc @nv
        lda $09
        ora #$80
        sta $09
@nv:    lda $06
        and #$10
        beq @nh
        lda $09
        ora #$40
        sta $09
@nh:    lda $05
        sta $0B                         ; columns left
@col:   lda $07
        sta $0A                         ; this column's Y
        ldx $04                         ; rows left
@row:   ldy #$00
        lda $0A
        sta ($02),y
        ldy #$02
        lda $09
        sta ($02),y
        iny
        lda $08
        sta ($02),y
        lda $0A
        cmp #$F4
        beq @ny                         ; $F4 stays $F4
        clc
        adc #$08
        sta $0A
@ny:    lda $02
        clc
        adc #$04
        sta $02
        bcc @nc
        inc $03
@nc:    dex
        bne @row
        lda $08
        clc
        adc #$08
        sta $08
        dec $0B
        bne @col
        ; pass 2: the tile numbers. Base = bytes 6 and 7 (big-endian) + byte 5 x rows x columns.
        ldy #$07
        lda ($00),y
        sta $02
        ldy #$06
        lda ($00),y
        sta $03
        lda #$00
        ldx $05
@m:     clc
        adc $04
        dex
        bne @m
        sta $0B                         ; tiles per frame
        ldy #$05
        lda ($00),y
        tax
        beq @nf
@f:     lda $02
        clc
        adc $0B
        sta $02
        bcc @fc
        inc $03
@fc:    dex
        bne @f
@nf:    lda #$00
        sta $07                         ; index of the first tile of the column
        lda $06
        and #$10
        beq @c0
        ldx $05
        dex
        beq @c0
@cb:    lda $07
        clc
        adc $04
        sta $07
        dex
        bne @cb
@c0:    lda $05
        sta $09                         ; columns left
        ldy #$0B
        lda ($00),y
        tax                             ; the OAM offset wraps inside page 2
@col2:  lda $06
        and #$01
        beq @r0
        lda $04
        sec
        sbc #$01
        jmp @r1
@r0:    lda #$00
@r1:    sta $08                         ; the row within the column
        lda $04
        sta $0A                         ; rows left
@row2:  lda $08
        clc
        adc $07
        sta $0B                         ; tile index
        lda $03
        bne @mem
        lda $02
        clc
        adc $0B                         ; high byte 0: the tile number is the base plus the index
        jmp @st
@mem:   ldy $0B
        lda ($02),y                     ; else it is read from memory at the base plus the index
@st:    sta $0201,x
        inx
        inx
        inx
        inx
        lda $06
        and #$01
        beq @rinc
        dec $08
        jmp @rn
@rinc:  inc $08
@rn:    dec $0A
        bne @row2
        lda $06
        and #$10
        beq @cinc
        lda $07
        sec
        sbc $04
        sta $07
        jmp @cn
@cinc:  lda $07
        clc
        adc $04
        sta $07
@cn:    dec $09
        bne @col2
        lda #$FF                        ; the exit a game can see: A = $FF, X = 0, Y = $FF
        ldx #$00
        ldy #$FF
        rts
