; SPDX-License-Identifier: MPL-2.0
; FDS test disk "helpers": seeded fuzz of the non-disk routines of the BIOS. HELPERS (cases.py) is a boot file at DATA: per routine its address,
; whether an inline pointer follows the JSR, and a recipe of 5-byte ops (random registers, random bytes in RAM or VRAM, fixed bytes, the inline pointer, the
; regions to digest). PARAMS (boot file at PARAMS_AT) carries the seed, the number of cases and the mask of routines to run; it is patched per run.
; Per routine one record (records.py kind "fuzz"): Fletcher digests, over all cases, of the registers and flags after the call, $00-$0F, $F1-$FF, RAM
; $0200-$03FF (plus the recipe's regions) and the recipe's VRAM regions. The same seed gives the same bytes on every run, so every build of the BIOS gets the same inputs.
        .include "common.inc"

PARAMS_AT = $7800
dig     = $40           ; 10: five digests, 2 bytes each: regs 0, zp 2, ram 4, vram 6, fx 8
hp      = $4A           ; 2: current entry of HELPERS
op      = $4C           ; 2
lfsr    = $4E           ; 2
ncase   = $50
done    = $51
inl     = $52
ip      = $53           ; 2: the inline pointer of this case
kmask   = $55
fo      = $56
fm      = $57
pages   = $58
tvec    = $59           ; 2

        .segment "CODE"

reset:  sei
        cld
        ldx #$FF
        txs
        jsr begin
        lda #$80
        sta $0100               ; selector 80, not 00: a stray NMI must not reach the BIOS's VINTWait handler (see calls.s)
        lda #$00
        sta PPUMASK
        lda #<DATA
        sta hp
        lda #>DATA
        sta hp+1
entry:  ldy #0
        lda (hp),y
        beq all_done
        sta tag
        sta RES+4
        jsr selected
        bcs @run
        jsr skip_entry
        jmp entry
@run:   jsr reseed
        ldx #9
        lda #0
@z:     sta dig,x
        dex
        bpl @z
        sta done
        lda PARAMS_AT+2
        sta ncase
@case:  jsr one_case
        inc done
        dec ncase
        bne @case
        lda done
        sta pl+0
        ldx #0
@cp:    lda dig,x
        sta pl+1,x
        inx
        cpx #10
        bne @cp
        lda $0101
        sta pl+11
        lda tag
        jsr put_record
        jsr skip_entry
        jmp entry
all_done:
        cli
        jmp finish

; ---- the table ---------------------------------------------------------------------------------------------------------------------------
selected:                       ; carry set when bit (tag-1) of the mask in PARAMS is set
        lda tag
        sec
        sbc #1
        pha
        lsr a
        lsr a
        lsr a
        tax
        lda PARAMS_AT+4,x
        sta kmask
        pla
        and #7
        tax
        lda kmask
@s:     cpx #0
        beq @t
        lsr a
        dex
        jmp @s
@t:     lsr a                   ; the bit into carry
        rts

skip_entry:                     ; hp -> the byte after this entry's END op
        clc
        lda hp
        adc #4
        sta hp
        bcc @a
        inc hp+1
@a:     ldy #0
@l:     lda (hp),y
        pha
        clc
        lda hp
        adc #5
        sta hp
        bcc @b
        inc hp+1
@b:     pla
        cmp #$FF
        bne @l
        rts

reseed:                         ; seed xor tag * $0101; never zero
        lda PARAMS_AT
        eor tag
        sta lfsr
        lda PARAMS_AT+1
        eor tag
        sta lfsr+1
        ora lfsr
        bne @ok
        lda #$E1
        sta lfsr
        lda #$AC
        sta lfsr+1
@ok:    rts

rnd8:                           ; A = next random byte (a 16-bit Galois shift register); clobbers Y
        ldy #8
@l:     lsr lfsr+1
        ror lfsr
        bcc @s
        lda lfsr+1
        eor #$B4
        sta lfsr+1
@s:     dey
        bne @l
        lda lfsr
        rts

dadd:                           ; A into the Fletcher digest in slot X (0, 2, 4, 6, 8)
        clc
        adc dig,x
        sta dig,x
        clc
        adc dig+1,x
        sta dig+1,x
        rts

; ---- one case ----------------------------------------------------------------------------------------------------------------------------
one_case:
        lda #0
        sta PPUCTRL
        sta ip
        sta ip+1
        sta a_in
        sta x_in
        sta y_in
        ldx #15                 ; $00-$0F zero
@zp:    sta $00,x
        dex
        bpl @zp
        ldx #$F1                ; $F1-$FF zero, then the mirrors a game starts with
@fx:    sta $00,x
        inx
        bne @fx
        lda #$10
        sta $FF
        lda #$06
        sta $FE
        ldy #0                  ; $0200-$03FF
@pg:    lda #0
        sta $0200,y
        sta $0300,y
        iny
        bne @pg
        lda #$7D
        sta $0300
        ldy #3                  ; the recipe starts after the 4 header bytes
        lda (hp),y
        sta inl
        clc
        lda hp
        adc #4
        sta op
        lda hp+1
        adc #0
        sta op+1
        jsr interp              ; the ops before CALL
        lda ip
        sta tramp1_p
        lda ip+1
        sta tramp1_p+1
        lda ip
        sta tramp2_p
        lda ip+1
        sta tramp2_p+1
        ldy #1
        lda (hp),y
        sta tramp0+1
        sta tramp1+1
        sta tramp2_w+1
        iny
        lda (hp),y
        sta tramp0+2
        sta tramp1+2
        sta tramp2_w+2
        lda #<tramp0
        ldx #>tramp0
        ldy inl
        beq @go
        lda #<tramp1
        ldx #>tramp1
        cpy #2
        bne @go
        lda #<tramp2            ; FetchDirectPtr fixes up its caller's caller: the pointer follows a wrapper's JSR
        ldx #>tramp2
@go:    sta tvec
        stx tvec+1
        lda a_in
        ldx x_in
        ldy y_in
        jsr dispatch
        php
        sta r_a
        stx r_x
        sty r_y
        pla
        sta r_p
        tsx
        stx r_s
        lda #0
        sta PPUCTRL
        jsr interp              ; the ops after CALL: regions to digest, and the registers and zero page a routine only scratches (REGMASK, ZPCLEAR)
        lda r_a                 ; digest 0: the registers and flags
        ldx #0
        jsr dadd
        lda r_x
        jsr dadd
        lda r_y
        jsr dadd
        lda r_p
        and #$CF                ; the pushed break and unused bits are not state
        jsr dadd
        lda r_s
        jsr dadd
        ldy #0                  ; digest 1: $00-$0F
@d1:    lda $00,y
        ldx #2
        jsr dadd
        iny
        cpy #16
        bne @d1
        ldy #$F1                ; digest 4: $F1-$FF
@d4:    lda $00,y
        ldx #8
        jsr dadd
        iny
        bne @d4
        ldy #0                  ; digest 2: $0200-$03FF
@d2:    lda $0200,y
        ldx #4
        jsr dadd
        lda $0300,y
        jsr dadd
        iny
        bne @d2
        rts

dispatch:
        jmp (tvec)

.macro jeq target               ; beq with a long reach
        bne :+
        jmp target
:
.endmacro

clr8:   ldy #8                  ; zero page byte X, X+1, ... for each set bit of fm (low bit first); X ends 8 on
@c:     lsr fm
        bcc @s
        lda #0
        sta $00,x
@s:     inx
        dey
        bne @c
        rts

; ---- the recipe interpreter: runs ops until CALL (consumes it) or the end of the entry (does not) ----------------------------------------
interp: ldy #0
        lda (op),y
        cmp #$80
        jeq @call
        cmp #$FF
        jeq @end
        cmp #1
        jeq @a
        cmp #2
        jeq @x
        cmp #3
        jeq @y
        cmp #4
        jeq @rnd
        cmp #5
        jeq @store
        cmp #6
        jeq @fill
        cmp #7
        jeq @ptr
        cmp #8
        jeq @vfill
        cmp #9
        jeq @sumram
        cmp #10
        jeq @sumvram
        cmp #11
        jeq @vsync
        cmp #12
        jeq @sumbytes
        cmp #13
        jeq @regmask
        cmp #14
        jeq @zpclear
        jmp @next               ; an unknown op is skipped
@a:     jsr rnd8
        ldy #1
        and (op),y
        iny
        ora (op),y
        sta a_in
        jmp @next
@x:     jsr rnd8
        ldy #1
        and (op),y
        iny
        ora (op),y
        sta x_in
        jmp @next
@y:     jsr rnd8
        ldy #1
        and (op),y
        iny
        ora (op),y
        sta y_in
        jmp @next
@rnd:   jsr op_addr
        jsr rnd8
        ldy #3
        and (op),y
        iny
        ora (op),y
        ldy #0
        sta (ptr),y
        jmp @next
@store: jsr op_addr
        ldy #3
        lda (op),y
        ldy #0
        sta (ptr),y
        jmp @next
@fill:  ldy #1                  ; pages of random bytes at page p1, p2 of them
        lda (op),y
        sta ptr+1
        iny
        lda (op),y
        sta pages
        iny
        lda (op),y
        sta fm
        iny
        lda (op),y
        sta fo
        lda #0
        sta ptr
@fp:    ldy #0
@fb:    sty tmp
        jsr rnd8
        and fm
        ora fo
        ldy tmp
        sta (ptr),y
        iny
        bne @fb
        inc ptr+1
        dec pages
        bne @fp
        jmp @next
@ptr:   ldy #1
        lda (op),y
        sta ip
        iny
        lda (op),y
        sta ip+1
        jmp @next
@vfill: ldy #1
        lda (op),y
        sta ptr+1
        iny
        lda (op),y
        sta pages
        iny
        lda (op),y
        sta fm
        iny
        lda (op),y
        sta fo
        lda #0
        sta PPUCTRL
        lda ptr+1
        ldy #0
        jsr vram_addr
@vp:    ldy #0
@vb:    sty tmp
        jsr rnd8
        and fm
        ora fo
        sta PPUDATA
        ldy tmp
        iny
        bne @vb
        dec pages
        bne @vp
        lda ptr+1               ; prime the PPU's read buffer with the first byte filled: a read helper's stale first read must not depend on the BIOS's own screens
        ldy #0
        jsr vram_addr
        lda PPUDATA
        jmp @next
@vsync: lda #0                  ; rendering off, then two vertical blanks: the sprite-zero and overflow flags a frame of the BIOS's own picture set are cleared by the
        sta PPUMASK             ; pre-render line between them, and the flag of the wait itself by the read that saw it, so the status a helper reads next is the same
        ldx #2                  ; whatever the BIOS drew before
@vw:    bit PPUSTAT
        bpl @vw
        dex
        bne @vw
        jmp @next
@regmask:                       ; r_a, r_x, r_y, r_p AND the op's four bytes: a register the routine only scratches is not compared
        ldy #1
        lda r_a
        and (op),y
        sta r_a
        iny
        lda r_x
        and (op),y
        sta r_x
        iny
        lda r_y
        and (op),y
        sta r_y
        iny
        lda r_p
        and (op),y
        sta r_p
        jmp @next
@zpclear:                       ; zero the bytes of $00-$0F the op's two mask bytes select: scratch the routine documents is not compared
        ldy #1
        lda (op),y
        sta fm
        ldx #0
        jsr clr8
        ldy #2
        lda (op),y
        sta fm
        jsr clr8
        jmp @next
@sumbytes:                      ; the first len bytes at the address: the BIOS's own leftovers in the rest of the page are not state
        jsr op_addr
        ldy #3
        lda (op),y
        sta len
        ldy #0
@sbb:   lda (ptr),y
        ldx #4
        jsr dadd
        iny
        cpy len
        bne @sbb
        jmp @next
@sumram:
        jsr op_addr
        ldy #3
        lda (op),y
        sta pages
@sr:    ldy #0
@sb:    lda (ptr),y
        ldx #4
        jsr dadd
        iny
        bne @sb
        inc ptr+1
        dec pages
        bne @sr
        jmp @next
@sumvram:
        ldy #1
        lda (op),y
        sta ptr+1
        iny
        lda (op),y
        sta pages
        lda #0
        sta PPUCTRL
        lda ptr+1
        ldy #0
        jsr vram_addr
        lda PPUDATA
@vr:    ldy #0
@vs:    lda PPUDATA
        ldx #6
        jsr dadd
        iny
        bne @vs
        dec pages
        bne @vr
@next:  clc
        lda op
        adc #5
        sta op
        bcc @n
        inc op+1
@n:     jmp interp
@call:  clc
        lda op
        adc #5
        sta op
        bcc @e
        inc op+1
@e:     rts
@end:   rts

op_addr:                        ; ptr = the address in the op's bytes 1-2
        ldy #1
        lda (op),y
        sta ptr
        iny
        lda (op),y
        sta ptr+1
        rts

tramp0: jsr $0000
        rts
tramp1: jsr $0000
tramp1_p:
        .word 0
        rts
tramp2: jsr tramp2_w
tramp2_p:
        .word 0
        rts
tramp2_w:
        jsr $0000
        rts

nmi:    inc RES+1
        bne @r
        inc RES+2
@r:     rti
nmi_other:
        rti
irq:    rti

        .include "boot.inc"
