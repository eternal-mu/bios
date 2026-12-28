; SPDX-License-Identifier: MPL-2.0
; The boot screen: the reliaBIOS mark and name (palette P2) at their full brand length plus a 30-frame hold, then the prompts (CONTRIBUTING.md "Boot length").
; All tables come from branding/ through fds/boot/gen_boot.py (boot_data.inc, built into the temp dir). The animation draws with NMIs off, polling $2002.

        .segment "HIGH"
        .include "boot_data.inc"

; ---- zero page of the animation (page zero is the boot screen's own scratch: the hand-off masks it) ----
A_FRAME  = $10          ; the frame
A_W0     = $12          ; four bar widths of the frame
A_X0     = $16
A_WD     = $17
A_LB     = $18
A_C      = $19
A_LOWM   = $1A
A_MSK    = $1B
A_TMPI   = $1C
A_WN     = $1D          ; the next colour step of the word
A_ROW    = $1E
A_PB     = $1F
A_OB     = $20
A_TMP    = $21
A_AH     = $22
A_AL     = $23
A_PROF   = $24
A_PM     = $25
A_M      = $26
A_MV     = $27
A_RB     = $28
A_LM     = $30          ; 3 lines x 8 columns of masks

MARK_BASE = $2000 + MARK_ROW * 32 + MARK_COL
WORD_BASE = $2000 + WORD_ROW * 32 + WORD_COL
MSG_BASE  = $2000 + MSG_ROW * 32 + MSG_COL
BUFFER    = $0200               ; the 256-byte tile buffer (the OAM buffer: left over, masked)
MARKBUF   = $0340               ; the 64 tile ids of the mark (after the VRAM buffer's header, which the cold start set)

WaitVBlank:                             ; the NMI wait the hold uses: a polled $2002 loop loses vblanks on one core and moves the hand-off frame
        jmp VINTWait

Clamp8:                                 ; A signed to 0..8
        bmi @z
        cmp #$09
        bcc @r
        lda #$08
        rts
@z:     lda #$00
@r:     rts

PalTab:
        .byte PAL_GROUND, PAL_MARK, PAL_ACCENT, PAL_MARK
        .byte PAL_GROUND, PAL_GROUND, PAL_ACCENT, PAL_WORD
        .byte PAL_GROUND, PAL_GROUND, PAL_GROUND, PAL_GROUND
        .byte PAL_GROUND, PAL_GROUND, PAL_GROUND, PAL_GROUND
        .byte PAL_GROUND, PAL_GROUND, PAL_GROUND, PAL_GROUND
        .byte PAL_GROUND, PAL_GROUND, PAL_GROUND, PAL_GROUND
        .byte PAL_GROUND, PAL_GROUND, PAL_GROUND, PAL_GROUND
        .byte PAL_GROUND, PAL_GROUND, PAL_GROUND, PAL_GROUND

BOOT_PAD  = 1090
BOOT_GAP  = 3

; Rendering is off: the palette, the pattern tables, the cleared nametable and the attributes.
InitScreen:
        lda PPUSTAT
        lda #$3F
        sta PPUADDR
        lda #$00
        sta PPUADDR
        ldx #$100 - 32
@p:     lda PalTab - ($100 - 32),x
        sta PPUDATA
        inx
        bne @p
        ; the bar tiles: per profile 16 tiles (one per mask), plane 0 only
        ldx #$00
@prof:  stx A_PROF
        lda ProfMask,x
        sta A_PM
        ldy #$00
        ldx #$00
@m:     stx A_M
        lda #$00
        cpx #NMASKS
        bcs @mv
        lda MaskTab,x
@mv:    sta A_MV
        lda A_PM                        ; eight pixel rows, top bit first: a 1 shifted in behind them ends the loop
        sec
        rol
        sta A_RB
@r:     lda #$00
        bcc @z
        lda A_MV
@z:     sta BUFFER,y
        iny
        asl A_RB
        bne @r
        ldx #$08
        lda #$00
@p1:    sta BUFFER,y
        iny
        dex
        bne @p1
        ldx A_M
        inx
        cpx #16
        bne @m
        lda A_PROF
        clc
        adc #$10
        tay
        lda #$00
        ldx #16
        jsr LoadTileset
        .word BUFFER
        ldx A_PROF
        inx
        cpx #NPROF
        bne @prof
        ; the wordmark (plane 0 only) at tile 80, the prompt glyphs at tile 128
        lda #$04
        ldy #$10 + (TILE_WORD / 16)
        ldx #WORD_NTILES
        jsr LoadTileset
        .word WordTiles
        lda #$04
        ldy #$10 + (TILE_GLYPH / 16)
        ldx #NGLYPHS
        jsr LoadTileset
        .word GlyphTiles
        ; nametable 0 and its attributes cleared, then the attribute bytes of the word, then the word's tiles
        lda #$20
        ldx #$00
        ldy #$00
        jsr VRAMFill
        ldx #$00
@a:     lda #$23
        sta PPUADDR
        lda AttrTab,x
        sta PPUADDR
        inx
        lda AttrTab,x
        sta PPUDATA
        inx
        cpx #NATTR * 2
        bne @a
        lda #>WORD_BASE
        sta PPUADDR
        lda #<WORD_BASE
        sta PPUADDR
        ldx #TILE_WORD
@w:     stx PPUDATA
        inx
        cpx #TILE_WORD + WORD_NTILES
        bne @w
        ; The set-up takes a fixed time: what follows it syncs to NMI, and the hand-off lands on the same cycle.
        ; The loops above are tight to make room for the routines it calls, the pad takes up the rest, and the gap keeps everything below where it was.
        PadN BOOT_PAD
        rts
        .res BOOT_GAP

; The tile ids of the mark for the frame in A_FRAME: per bar and tile column a mask from the bar's width, the masks of a line OR'ed, then each cell's id into BUFFER.
ComputeMarks:
        lda A_FRAME
        cmp #BAR_FRAMES
        bcc @ok
        lda #BAR_FRAMES - 1
@ok:    tax
        lda BarW0,x
        sta A_W0
        lda BarW1,x
        sta A_W0 + 1
        lda BarW2,x
        sta A_W0 + 2
        lda BarW3,x
        sta A_W0 + 3
        lda #$00
        ldx #23
@z:     sta A_LM,x
        dex
        bpl @z
        ldy #$00
@bar:   sty A_TMPI
        lda BarX0,y
        sta A_C
        lda A_W0,y
        sta A_WD
        lda BarLine,y
        asl
        asl
        asl
        sta A_LB
        ldx #$00
@col:   lda A_C
        jsr Clamp8
        tay
        lda Lfill,y
        eor #$FF
        sta A_LOWM
        lda A_C
        clc
        adc A_WD
        jsr Clamp8
        tay
        lda Lfill,y
        and A_LOWM
        sta A_MSK
        txa
        clc
        adc A_LB
        tay
        lda A_LM,y
        ora A_MSK
        sta A_LM,y
        lda A_C
        sec
        sbc #$08
        sta A_C
        inx
        cpx #$08
        bne @col
        ldy A_TMPI
        iny
        cpy #NBARS
        bne @bar
        lda #$00
        sta A_ROW
@row:   ldy A_ROW
        lda RowLine,y
        asl
        asl
        asl
        sta A_LB
        lda RowProf,y
        asl
        asl
        asl
        asl
        sta A_PB
        lda A_ROW
        asl
        asl
        asl
        sta A_OB
        ldx #$00
@k:     txa
        clc
        adc A_LB
        tay
        lda A_LM,y
        ldy #NMASKS - 1
@f:     cmp MaskTab,y
        beq @hit
        dey
        bpl @f
        iny
@hit:   tya
        clc
        adc A_PB
        sta A_TMP
        txa
        clc
        adc A_OB
        tay
        lda A_TMP
        sta MARKBUF,y
        inx
        cpx #$08
        bne @k
        inc A_ROW
        lda A_ROW
        cmp #$08
        bne @row
        rts

DrawMarks:                              ; in vertical blank
        lda #>MARK_BASE
        sta A_AH
        lda #<MARK_BASE
        sta A_AL
        lda #$08
        sta A_ROW
        ldx #$00
@r:     lda A_AH
        sta PPUADDR
        lda A_AL
        sta PPUADDR
        ldy #$08
@c:     lda MARKBUF,x
        sta PPUDATA
        inx
        dey
        bne @c
        lda A_AL
        clc
        adc #$20
        sta A_AL
        bcc @n
        inc A_AH
@n:     dec A_ROW
        bne @r
        rts

SetWordColour:                          ; A = colour of the word, in vertical blank
        pha
        lda PPUSTAT
        lda #$3F
        sta PPUADDR
        lda #$05
        sta PPUADDR
        pla
        sta PPUDATA
        rts

; The title: the whole animation, then the hold, NMIs off. At the end rendering is off again. Carry set: the disk was taken out during it,
; the caller shows the insert prompt and plays it again from the start.
BootTitle:
        jsr InitScreen
        lda #$00
        sta A_FRAME
        sta A_WN
        lda #$0A
        sta PPUMASK                     ; the background on; the mirror at $FE stays $06
@frame: lda FDS_DRIVE
        lsr
        bcs @out
        jsr ComputeMarks
        jsr JingleFrame                 ; WaitVBlank, with the frame's notes of the boot jingle first (jingle.s)
        jsr DrawMarks
        ldx A_WN
        cpx #$04
        bcs @nw
        lda WordFrames,x
        cmp A_FRAME
        bne @nw
        lda WordRamp,x
        jsr SetWordColour
        inc A_WN
@nw:    lda PPUSTAT
        lda #$00
        sta PPUSCROLL
        sta PPUSCROLL
        inc A_FRAME
        lda A_FRAME
        cmp #BOOT_FRAMES
        bne @frame
        clc
@out:   lda #$06
        sta PPUMASK
        rts

; The two prompts. ShowMsg draws a screen: A = the message (0 insert a disk, 1 disk error), X = the error number (hexadecimal, message 1 only).
ShowMsg:
        sta A_TMP
        stx A_TMPI
        lda #$06
        sta PPUMASK
        jsr InitScreen
        lda A_TMP
        asl
        asl
        asl
        asl
        tax
        lda PPUSTAT
        lda #>MSG_BASE
        sta PPUADDR
        lda #<MSG_BASE
        sta PPUADDR
        ldy #MSG_LEN
@m:     lda MsgTab,x
        sta PPUDATA
        inx
        dey
        bne @m
        lda A_TMP
        beq @attr
        lda #>(MSG_BASE + ERR_OFF)
        sta PPUADDR
        lda #<(MSG_BASE + ERR_OFF)
        sta PPUADDR
        lda A_TMPI
        lsr
        lsr
        lsr
        lsr
        clc
        adc #TILE_HEX
        sta PPUDATA
        lda A_TMPI
        and #$0F
        clc
        adc #TILE_HEX
        sta PPUDATA
@attr:  ldx #$00
@a:     lda #$23
        sta PPUADDR
        lda MsgAttrTab,x
        clc
        adc #$C0
        sta PPUADDR
        inx
        lda MsgAttrTab,x
        sta PPUDATA
        inx
        cpx #NMSGATTR * 2
        bne @a
        lda #$3F
        sta PPUADDR
        lda #$05
        sta PPUADDR
        lda #PAL_WORD
        sta PPUDATA
        jsr WaitVBlank
        lda PPUSTAT
        lda #$00
        sta PPUSCROLL
        sta PPUSCROLL
        lda #$0A
        sta PPUMASK
        rts

; No disk: the prompt stays until one is in the drive (no time-out).
ShowInsert:
        jsr JingleQuiet                 ; jingle.s: a disk taken out during the title stops its sound at once; A = 0, message 0
        jsr ShowMsg
@w:     lda FDS_DRIVE
        lsr
        bcs @w
        lda #$06
        sta PPUMASK
        rts

; The boot load failed with the error in A: its number is shown for at least 16 frames, then the screen waits for the disk to be taken out (the caller runs the reset again).
ShowError:
        tax
        lda #$01
        jsr ShowMsg
        ldy #16
@h:     jsr WaitVBlank
        dey
        bne @h
@o:     lda FDS_DRIVE
        lsr
        bcc @o
        lda #$06
        sta PPUMASK
        rts
