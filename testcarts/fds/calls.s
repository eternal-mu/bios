; SPDX-License-Identifier: MPL-2.0
; FDS test disks "calls-load", "calls-info", "calls-write", "errors-*": a table-driven interpreter of the disk calls. The case table (CASES, built by
; cases.py) is a boot file at DATA; each 16-byte case names a call, its register inputs, two pointers, a prefill and a region to sum afterwards.
; Per case it writes one result record (records.py kind "calls"): A, X, Y, P, S after the call, the region's sum and first two bytes, $06 $09 $0E $0101 $00 $01.
; It never reads $E000-$FFFF. A call that hangs leaves the case's tag in RES+4.
;
; case: 0 tag, 1 call, 2 A, 3 X, 4 Y, 5-6 pointer 1, 7-8 pointer 2, 9 prefill, 10 probe kind (0 none, 1 RAM, 2 VRAM), 11-12 probe address, 13 length, 14 set $06, 15 its value
        .include "common.inc"

cp      = $22           ; 2: current case
ncase   = $24
tvec    = $25           ; 2
b0      = $27
b1      = $28
inl     = $29

        .segment "CODE"

reset:  sei
        cld
        ldx #$FF
        txs
        jsr begin
        lda #$80
        sta $0100               ; NMI selector 80: a stray NMI (a reloaded boot file writes PPUCTRL) goes to NMI 2 (an RTI; NMI 3 is the bypass a reloaded vectors file brings back). Selector 00 is the BIOS's VINTWait
                                ; handler, which unwinds a stack frame only VINTWait builds: outside VINTWait it corrupts the stack (found on a first run)
        lda #$00
        sta PPUMASK
        lda DATA
        sta ncase
        lda #<(DATA+2)
        sta cp
        lda #>(DATA+2)
        sta cp+1
next:   lda #0
        sta PPUCTRL             ; the disk routines leave PPUCTRL to the caller
        ldy #0
        lda (cp),y
        sta tag
        sta RES+4
        ldy #2
        lda (cp),y
        sta a_in
        iny
        lda (cp),y
        sta x_in
        iny
        lda (cp),y
        sta y_in
        jsr prefill
        jsr setup_call
        lda #$FB
        sta $04                 ; the low-level routines (CheckDiskHeader ...) unwind a failure to the stack pointer in $04: S as it is inside the trampoline's JSR,
                                ; so the RTS lands in the trampoline (a call left to a stale $04 returns into the BIOS's own frames and hangs: found on a first run)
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
        lda r_a
        sta pl+0
        lda r_x
        sta pl+1
        lda r_y
        sta pl+2
        lda r_p
        sta pl+3
        lda r_s
        sta pl+4
        jsr probe
        lda $06
        sta pl+9
        lda $09
        sta pl+10
        lda $0E
        sta pl+11
        lda $0101
        sta pl+12
        lda $00
        sta pl+13
        lda $01
        sta pl+14
        lda tag
        jsr put_record
        clc
        lda cp
        adc #CASE_LEN
        sta cp
        bcc @c
        inc cp+1
@c:     dec ncase
        beq @end
        jmp next
@end:   cli
        jmp finish

dispatch:
        jmp (tvec)

; ---- before the call --------------------------------------------------------------------------------------------------------------------
load_probe:                     ; ptr = probe address, len = probe length, tmp = kind
        ldy #10
        lda (cp),y
        sta tmp
        iny
        lda (cp),y
        sta ptr
        iny
        lda (cp),y
        sta ptr+1
        iny
        lda (cp),y
        sta len
        rts

prefill:
        jsr load_probe
        ldy #9
        lda (cp),y
        sta tmp2
        lda tmp
        beq @out
        cmp #2
        beq @vram
        ldy #0
        lda tmp2
@r:     sta (ptr),y
        iny
        cpy len
        bne @r
@out:   rts
@vram:  lda ptr+1
        ldy ptr
        jsr vram_addr
        ldx len
        lda tmp2
@v:     sta PPUDATA
        dex
        bne @v
        rts

setup_call:                     ; pointers, $06, the trampoline for this call's inline-pointer count
        ldy #7
        lda (cp),y
        sta tramp2_p2
        iny
        lda (cp),y
        sta tramp2_p2+1
        ldy #5
        lda (cp),y
        sta tramp1_p1
        sta tramp2_p1
        iny
        lda (cp),y
        sta tramp1_p1+1
        sta tramp2_p1+1
        ldy #1
        lda (cp),y
        asl a
        tax
        lda call_addr,x         ; the target address goes into whichever trampoline runs
        sta tramp0+1
        sta tramp1+1
        sta tramp2+1
        lda call_addr+1,x
        sta tramp0+2
        sta tramp1+2
        sta tramp2+2
        lda #<tramp0
        sta tvec
        lda #>tramp0
        sta tvec+1
        txa
        lsr a
        tax
        lda call_inl,x
        sta inl
        beq @zp
        cmp #1
        beq @one
        lda #<tramp2
        sta tvec
        lda #>tramp2
        sta tvec+1
        rts
@one:   lda #<tramp1
        sta tvec
        lda #>tramp1
        sta tvec+1
        rts
@zp:    ldy #5                  ; no inline pointers: pointer 1 at $00, pointer 2 at $02
        lda (cp),y
        sta $00
        iny
        lda (cp),y
        sta $01
        iny
        lda (cp),y
        sta $02
        iny
        lda (cp),y
        sta $03
        ldy #14
        lda (cp),y
        beq @out
        iny
        lda (cp),y
        sta $06
@out:   rts

; ---- after the call ---------------------------------------------------------------------------------------------------------------------
probe:                          ; sum of the probe region into pl+5, pl+6; its first two bytes into pl+7, pl+8
        jsr load_probe
        lda tmp
        beq @none
        cmp #2
        beq @vram
        jsr sum_ram
        ldy #0
        lda (ptr),y
        sta pl+7
        iny
        lda (ptr),y
        sta pl+8
        jmp @store
@vram:  lda #0
        sta PPUCTRL
        jsr sum_vram
@store: lda s1
        sta pl+5
        lda s2
        sta pl+6
@none:  rts

; ---- the trampolines live in PRG-RAM: the call target and the inline pointers are patched in before each call --------------------------------
tramp0: jsr $0000
        rts
tramp1: jsr $0000
tramp1_p1:
        .word 0
        rts
tramp2: jsr $0000
tramp2_p1:
        .word 0
tramp2_p2:
        .word 0
        rts

call_addr:
        CALL_TABLE
call_inl:
        CALL_INLINE

; ---- interrupts: none expected (NMI selector 00, I flag set); the NMI handler is only the bypass's target ------------------------------------
nmi:    inc RES+1
        bne @r
        inc RES+2
@r:     rti
nmi_other:
        rti
irq:    rti

        .include "boot.inc"
