; SPDX-License-Identifier: MPL-2.0
; FDS test disk "handoff": records the machine state at the game's reset vector, then runs NMIs and timer IRQs through the BIOS's vector selectors.
; No BIOS bytes are read. It uses the documented licence-screen bypass: a boot file loaded to $2000 writes
; PPUCTRL = $80 mid-load, the NMI goes through selector $C0 to `bypass`, which puts the cart's NMI handler in the vector, sets the reset flag and type
; and re-enters the BIOS reset, which then jumps through $DFFC. So the disk carries no licence message and boots through the bypass.
;
; Result block, system RAM $0400 (testcarts/fds/README.md has the table). Everything the probe reads is state a program can read.
        .setcpu "6502"

RES     = $0400
R_STAGE = 0             ; 1 hand-off recorded, 2 five NMIs counted, 3 three timer IRQs counted as well
R_TICK  = 1             ; 2 bytes, NMI count (wraps)
R_A     = 4
R_X     = 5
R_Y     = 6
R_P     = 7
R_S     = 8             ; S at the first instruction
R_NMI   = 9             ; saturating
R_IRQ   = 10            ; saturating
R_BAD   = 11            ; NMI 1 or NMI 2 vector taken
R_PASS  = 12            ; reset disks: 2 once the soft-reset pass has recorded its state
R_SOFT  = $25C          ; reset disks: A X Y P S, $0100-$0103, a copy of $00-$FF, then sums of the stack above S, $0200-$02FF and $0300-$03FF
MARK    = $7FF0         ; PRG-RAM: survives the BIOS reset; MAGIC says this is the second pass
MAGIC   = $C3
R_ZP    = $10           ; copy of $00-$FF (256)
R_STK   = $110          ; copy of $0100-$01FF (256)
R_HASH  = $210          ; Fletcher-16 sums, 2 bytes each: OAM, CHR 8 x 1 KiB, nametables 4 x 1 KiB, $0200-$02FF, $0300-$03FF, PRG-RAM $6400-$DFFF
R_PAL   = $23A          ; 32 palette bytes ($3F00-$3F1F)

PPUCTRL = $2000
PPUMASK = $2001
PPUSTAT = $2002
OAMADDR = $2003
OAMDATA = $2004
PPUADDR = $2006
PPUDATA = $2007
DELAY131 = $E149        ; the BIOS's DRAM-refresh delay

; zero-page scratch (free once the zero page has been copied)
s1      = $02
s2      = $03
ptr     = $00
vhi     = $04
outp    = $05           ; 2 bytes: where the sum goes

        .segment "CODE"

reset:  sta RES+R_A
        stx RES+R_X
        sty RES+R_Y
        php
        pla
        sta RES+R_P
        tsx
        stx RES+R_S
        cld
        .ifdef SOFT
        lda MARK
        cmp #MAGIC
        bne @first
        jmp soft_pass2
@first:
        .endif
        .ifdef FILL
        lda MARK
        cmp #MAGIC
        beq @second
        jmp fill_pass1
@second:
        .endif
        ldx #0
@zp:    lda $00,x
        sta RES+R_ZP,x
        inx
        bne @zp
@stk:   lda $0100,x
        sta RES+R_STK,x
        inx
        bne @stk
        lda #$00                ; the PPU can be read only with rendering off
        sta PPUMASK
        sta PPUCTRL
        ; OAM: 256 bytes through $2004
        sta OAMADDR
        jsr clear_sum
        ldx #0
@oam:   lda OAMDATA
        jsr add
        inx
        bne @oam
        lda #<(RES+R_HASH)
        ldy #>(RES+R_HASH)
        jsr store_sum
        ; pattern tables, 8 KiB: eight 1 KiB sums
        lda #0
        sta vhi
@chr:   jsr clear_sum
        jsr vram_sum
        lda vhi
        lsr a
        lsr a
        asl a                   ; index * 2
        clc
        adc #<(RES+R_HASH+2)
        tay                     ; low byte of the destination (no page crossing: the hash table is inside one page)
        lda #>(RES+R_HASH)
        jsr store_sum_y
        lda vhi
        clc
        adc #4
        sta vhi
        cmp #$20
        bne @chr
        ; nametables, 4 KiB: $2000-$2FFF
@nam:   jsr clear_sum
        jsr vram_sum
        lda vhi
        sec
        sbc #$20
        lsr a
        lsr a
        asl a
        clc
        adc #<(RES+R_HASH+18)
        tay
        lda #>(RES+R_HASH)
        jsr store_sum_y
        lda vhi
        clc
        adc #4
        sta vhi
        cmp #$30
        bne @nam
        ; palette, raw
        lda PPUSTAT
        lda #$3F
        sta PPUADDR
        lda #$00
        sta PPUADDR
        ldx #0
@pal:   lda PPUDATA
        sta RES+R_PAL,x
        inx
        cpx #32
        bne @pal
        ; RAM pages $0200-$02FF, $0300-$03FF, and PRG-RAM $6400-$DFFF
        lda #<(RES+R_HASH+26)
        sta outp
        lda #>(RES+R_HASH+26)
        sta outp+1
        lda #$02
        ldx #1
        jsr ram_sum
        lda #$03
        ldx #1
        jsr ram_sum
        lda #$64
        ldx #$7C
        jsr ram_sum
        lda #1
        sta RES+R_STAGE
        .ifdef SOFT
        sei                     ; a game-requested soft reset: set the flag and type the test names, then reset through the BIOS
        lda #MAGIC
        sta MARK
        lda #SOFT_FLAG
        sta $0102
        lda #SOFT_TYPE
        sta $0103
        jmp ($FFFC)
        .endif
        ; NMIs: the cart's handler is in NMI 3's vector (bypass put it there); IRQs: selector $C0, timer 4000 cycles, repeat
        lda #$C0
        sta $0101
        lda #<4000
        sta $4020
        lda #>4000
        sta $4021
        lda #$03
        sta $4022
        lda #$80
        sta PPUCTRL
        cli
@idle:  lda $00                 ; a read outside PRG-RAM keeps the DRAM refresh watchdog quiet
        jmp @idle

; ---- sums ------------------------------------------------------------------------------------------------------------------------------
clear_sum:
        lda #0
        sta s1
        sta s2
        rts
add:    clc                     ; Fletcher-16 step: s1 += A, s2 += s1 (mod 256 each)
        adc s1
        sta s1
        clc
        adc s2
        sta s2
        rts
store_sum:                      ; A = low, Y = high byte of the destination
        sta outp
        sty outp+1
        ldy #0
        lda s1
        sta (outp),y
        iny
        lda s2
        sta (outp),y
        rts
store_sum_y:                    ; Y = low, A = high byte
        sty outp
        sta outp+1
        ldy #0
        lda s1
        sta (outp),y
        iny
        lda s2
        sta (outp),y
        rts
vram_sum:                       ; sum of 1 KiB of VRAM from vhi:$00
        lda PPUSTAT
        lda vhi
        sta PPUADDR
        lda #0
        sta PPUADDR
        lda PPUDATA             ; the first read returns the stale buffer
        ldx #4
@pg:    ldy #0
@by:    lda PPUDATA
        jsr add
        iny
        bne @by
        dex
        bne @pg
        rts
ram_sum:                        ; A = first page, X = pages; the sum goes to (outp), then outp += 2
        sta ptr+1
        lda #0
        sta ptr
        jsr clear_sum
@pg:    ldy #0
@by:    lda (ptr),y
        jsr add
        iny
        bne @by
        inc ptr+1
        dex
        bne @pg
        ldy #0
        lda s1
        sta (outp),y
        iny
        lda s2
        sta (outp),y
        lda outp
        clc
        adc #2
        sta outp
        rts

        .ifdef SOFT
soft_pass2:                     ; the game's reset vector entered again: what the BIOS left on this path (A X Y P S were stored at `reset`)
        ldx #4
@r:     lda RES+R_A,x
        sta RES+R_SOFT,x
        dex
        bpl @r
        lda $0100
        sta RES+R_SOFT+5
        lda $0101
        sta RES+R_SOFT+6
        lda $0102
        sta RES+R_SOFT+7
        lda $0103
        sta RES+R_SOFT+8
        ldx #0
@z:     lda $00,x
        sta RES+R_SOFT+9,x
        inx
        bne @z
        lda #<(RES+R_SOFT+9+256)
        sta outp
        lda #>(RES+R_SOFT+9+256)
        sta outp+1
        jsr clear_sum           ; the stack above S (S as stored at entry)
        ldx RES+R_SOFT+4
        inx
        beq @nostk
@sl:    lda $0100,x
        jsr add
        inx
        bne @sl
@nostk: ldy #0
        lda s1
        sta (outp),y
        iny
        lda s2
        sta (outp),y
        lda #<(RES+R_SOFT+9+256+2)
        sta outp
        lda #>(RES+R_SOFT+9+256+2)
        sta outp+1
        lda #$02
        ldx #1
        jsr ram_sum
        lda #$03
        ldx #1
        jsr ram_sum
        lda #2
        sta RES+R_PASS
        lda #3
        sta RES+R_STAGE
        cli
@idle:  lda $00
        jmp @idle
        .endif

        .ifdef FILL
fill_pass1:                     ; the dirty-state run: fill RAM, PRG-RAM and VRAM with FILL, then reset through the BIOS (the second pass records the state)
        sei
        lda #0
        sta PPUCTRL
        sta PPUMASK
        sta $00
        lda #$64
        sta $01
@p:     lda #FILL
        ldy #0
@q:     sta ($00),y
        iny
        bne @q
        inc $01
        lda $01
        cmp #$DF
        bne @p
        ldy #0
        lda #FILL
@r:     sta $DF00,y
        iny
        cpy #$F0
        bne @r
        lda PPUSTAT
        lda #0
        sta PPUADDR
        sta PPUADDR
        ldx #$30                ; pattern tables and nametables: $0000-$2FFF
@v:     ldy #0
@w:     lda #FILL
        sta PPUDATA
        iny
        bne @w
        dex
        bne @v
        lda PPUSTAT
        lda #$3F
        sta PPUADDR
        lda #0
        sta PPUADDR
        ldx #32
@pl:    lda #FILL
        sta PPUDATA
        dex
        bne @pl
        lda #0
        sta OAMADDR
        ldy #0
@o:     lda #FILL
        sta OAMDATA
        iny
        bne @o
        lda #FILL               ; RAM except the stack page
        ldx #0
@m:     sta $0000,x
        sta $0200,x
        sta $0300,x
        sta $0400,x
        sta $0500,x
        sta $0600,x
        sta $0700,x
        inx
        bne @m
        lda #MAGIC
        sta MARK
        jmp ($FFFC)
        .endif

; ---- interrupt handlers -------------------------------------------------------------------------------------------------------------------
bypass: lda #$00                ; NMI 3 on the first NMI
        sta PPUCTRL
        lda #<nmi
        sta $DFFA
        lda #>nmi
        sta $DFFB
        lda #$35
        sta $0102
        lda #$AC
        sta $0103
        jmp ($FFFC)

nmi:    pha
        lda RES+R_NMI
        cmp #$FF
        beq @tick
        inc RES+R_NMI
@tick:  inc RES+R_TICK
        bne @stage
        inc RES+R_TICK+1
@stage: lda RES+R_NMI
        cmp #5
        bcc @out
        lda RES+R_STAGE
        cmp #1
        bcc @out                ; the hand-off record is not finished
        lda RES+R_IRQ
        cmp #3
        lda #2
        bcc @set
        lda #3
@set:   sta RES+R_STAGE
@out:   pla
        rti

nmi_other:                      ; NMI 1 or NMI 2 selected: not expected
        inc RES+R_BAD
        rti

irq:    pha
        txa
        pha
        tya
        pha
        lda $4030               ; acknowledges the timer and the watchdog
        and #$03
        lsr a                   ; carry = timer, A = watchdog
        bne @wd
        bcc @out
        lda RES+R_IRQ
        cmp #$FF
        beq @out
        inc RES+R_IRQ
        jmp @out
@wd:    jsr DELAY131
@out:   pla
        tay
        pla
        tax
        pla
        rti

        .segment "VECTORS"
        .addr nmi_other, nmi_other, bypass, reset, irq

        .segment "NMIEN"
        .byte $80
