; SPDX-License-Identifier: MPL-2.0
; Shared by the data-driven FDS test disks (calls.s, helpers.s, pads.s, vectors.s). No BIOS byte is read.
; Result block, zero page and records: records.py. The constants of tags.inc are generated from cases.py and records.py by mkdisks.py.
        .setcpu "6502"
        .include "tags.inc"

PPUCTRL = $2000
PPUMASK = $2001
PPUSTAT = $2002
PPUADDR = $2006
PPUDATA = $2007
DELAY131 = $E149

; zero page: $00-$0F and $F1-$FF belong to the BIOS (clobbered by its routines); the programs use $10-$4F
rp      = $2E           ; 2: next record address (not $10-$13: Random and CounterLogic fuzz those, and a clobbered rp sent every later record to a random address)
r_a     = $12
r_x     = $13
r_y     = $14
r_p     = $15
r_s     = $16
s1      = $17           ; Fletcher-16 of the sum routines
s2      = $18
tag     = $19
ptr     = $1A           ; 2
len     = $1C
tmp     = $1D
tmp2    = $1E
a_in    = $1F
x_in    = $20
y_in    = $21
pl      = $30           ; 15 payload bytes of the record being built ($30-$3E)

; ---- block header and records -------------------------------------------------------------------------------------------------------------
begin:  ldx #15                 ; zero the header, point at the first record, stage 1
        lda #0
@z:     sta RES,x
        dex
        bpl @z
        ldx #14
@p:     sta pl,x
        dex
        bpl @p
        lda #<REC0
        sta rp
        lda #>REC0
        sta rp+1
        lda #1
        sta RES
        rts

put_record:                     ; A = tag; pl[0..14] are the 15 bytes after it; clears pl, counts the record
        ldy #0
        sta (rp),y
@c:     iny
        lda pl-1,y
        sta (rp),y
        cpy #15
        bne @c
        clc
        lda rp
        adc #16
        sta rp
        bcc @n
        inc rp+1
@n:     inc RES+3
        lda #0
        ldx #14
@z:     sta pl,x
        dex
        bpl @z
        rts

finish: lda #3                  ; stage 3: the program ran to its end
        sta RES
        lda #0
        sta RES+4
@idle:  lda $00                 ; a read outside PRG-RAM keeps the DRAM refresh watchdog quiet
        jmp @idle

; ---- sums -------------------------------------------------------------------------------------------------------------------------------
clear_sum:
        lda #0
        sta s1
        sta s2
        rts
add:    clc                     ; Fletcher-16 step: s1 += A, s2 += s1
        adc s1
        sta s1
        clc
        adc s2
        sta s2
        rts
sum_ram:                        ; (ptr), len bytes (0 = 256): s1, s2
        jsr clear_sum
        ldy #0
@l:     lda (ptr),y
        jsr add
        iny
        cpy len
        bne @l
        rts
vram_addr:                      ; A = high, Y = low byte of the PPU address; rendering and NMI off
        ldx PPUSTAT
        sta PPUADDR
        sty PPUADDR
        rts
sum_vram:                       ; PPU address ptr+1:ptr, len bytes (0 = 256): s1, s2
        jsr clear_sum
        lda ptr+1
        ldy ptr
        jsr vram_addr
        lda PPUDATA             ; the first read returns the stale buffer
        ldx len
@l:     lda PPUDATA
        jsr add
        dex
        bne @l
        rts
