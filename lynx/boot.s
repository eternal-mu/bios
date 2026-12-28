; SPDX-License-Identifier: MPL-2.0
; Open Atari Lynx boot ROM (65C02), written from public documentation only.
; Reset: set up the hardware, clear RAM, read one cart frame to $0200, jump there when its last byte is zero, else start again.
; The decrypt (block^3 mod N) is a bit-serial modular multiply in the zero page: no Suzy math, no RAM outside $0200 and up.
; Entry points for cart loaders: $FE00 seek (JSR), $FE4A frame loader (JMP).
.setcpu "65C02"

REJ     = 201           ; pad for a trial subtraction that borrows
DK      = 254           ; inner count of the delay
YP      = 4            ; power-on pad before the hardware set-up
IY      = 1             ; pad after the clear of an IRQ restart: one unit, two when C is set
PIC     = $2B00         ; the failure picture: 3 pages of $77, inside $2920-$36BA
RCART0  = $FCB2
SYSCTL1 = $FD87
IODIR   = $FD8A
IODAT   = $FD8B
MIKEY   = $FD00

; zero page: the ROM's own scratch (the ROM's own, not part of the hand-off)
ptr     = $05           ; destination pointer, 2 bytes
tmp     = $07           ; multiplier byte being shifted out
cnt     = $08           ; bits left in tmp
blk     = $09           ; block counter (count byte, counts up to 0)
prev    = $0A           ; previous output byte (last plaintext byte after the frame)
opA     = $11           ; 51 bytes: addend (the block)
opM     = $50           ; 51 bytes: multiplier, consumed
acc     = $90           ; 51 bytes: accumulator, then the result

.segment "CODE"
start:

; $FE00: seek. In: A = cart page. Out: counter 0 at that page, A=0, X=2, Y kept, N=0 Z=1 C=1, IODAT 0. Uses A, X and one stack byte only.
seek:
    ldx #8
@bit:
    asl a               ; C = next address bit, MSB first
    pha
    lda #0
    rol a
    asl a               ; bit 1 = the bit
    sta IODAT
    lda #3
    sta SYSCTL1         ; strobe high: shifts the bit in and holds the counter at 0
    dec a
    sta SYSCTL1         ; strobe low
    pla
    dex
    bne @bit
    stz IODAT
    ldx #2
    lda #0
    sec
    rts

; acc = acc * 2
dbl:
    ldx #<-51
    clc
@l: rol acc+51,x
    inx
    bne @l
nopad:
    rts

; acc = acc + opA
adda:
    ldx #<-51
    clc
@l: lda acc+51,x
    adc opA+51,x
    sta acc+51,x
    inx
    bne @l
    rts

; the cart address 0, then fall into the frame loader. A power-on and an IRQ restart wait first (the power-on init), a failed frame does not.
restart:
    ldy #IY             ; C clear (power-on) waits IY units, C set (IRQ restart) one more
    bcc @a
    iny
@a: jsr delay
restart2:
    stz ptr
    lda #2
    sta ptr+1
    tya                 ; Y is 0 after the delay and after the picture
    jsr seek

.res $4A - (* - start), $EA      ; restart2 runs through this gap: a documented NOP, never $FF filler (cores disagree on its length)

; $FE4A: read one frame to (ptr), run $0200 when its last byte is zero, else restart from cart address 0. Never returns.
frame:
.assert frame - start = $4A, error, "frame loader must sit at image offset $4A"
    lda RCART0
    cmp #$FB            ; count byte: 1 to 5 blocks
    bcc pic             ; a bad count byte (C clear) idles before the retry
    sta blk
    stz prev
@b: jsr block
    bcs fail
    inc blk
    bne @b
    lda prev
    bne fail
    ldy #0              ; the last block's first 26 cart bytes stay at $DC downwards (cart byte i at $DC-i)
    ldx #25
@k: lda opA,y
    sta $C3,x
    iny
    dex
    bpl @k
    lda ptr+1           ; a frame a loader read (its pointer ends outside page 2) is handed off with 45 lines of a video frame
    cmp #2              ; left, so its first job is done by the frame end; the boot's own frame (page 2) hands off at once.
    beq @go             ; Timer 2 counts the lines left; a loader that has stopped it leaves the wait after about a frame.
@v: lda MIKEY+$0A
    cmp #45
    beq @go
    dex
    bne @v
    dey
    bne @v
@go:ldy #2
    sty IODAT
    ldx #0
    txa
    sec
    clv
    jmp $0200

; a boot that never hands off: draw the open ROM's own plain picture inside the footprint, then start again. S is not touched.
; A bad count byte (C clear) first idles: the cart port stays quiet for about 7,900 frames.
fail:
    sec
pic:
    lda #$77
    ldy #0
@p: sta PIC,y
    sta PIC+256,y
    sta PIC+512,y
    iny
    bne @p
    bcs @r
    lda #52
@o: ldx #39
    stx cnt
@m: ldy #0
    jsr delay
    dec cnt
    bne @m
    dec a
    bne @o
@r: bra restart2

; read a block into acc and opA, cube it modulo N, store its 50 plaintext bytes at (ptr). Out: C = 1 when the block is >= N.
block:
    ldx #<-51
@rd:lda RCART0
    sta acc+51,x
    sta opA+51,x
    inx
    bne @rd
    jsr reduce
    bcs @x
    jsr modmul
    jsr modmul
    ldx #<-50
@o: lda acc+50,x
    clc
    adc prev
    sta prev
    sta (ptr)
    inc ptr
    bne @n
    inc ptr+1
@n: inx
    bne @o
    clc
@x: rts

; opM = acc, then acc = opM * opA mod N, opM consumed: left to right, double and add, reduce after each step
modmul:
    jsr mv
    ldy #51
@by:lda a:opM-1,y
    sta tmp
    lda #8
    sta cnt
@bt:jsr dbl
    asl tmp
    bcc @o
    jsr adda
    jsr reduce
    bcc @z
@o: jsr nopad
    jsr reduce
@z: dec cnt
    bne @bt
    dey
    bne @by
    rts

; acc = acc - N when acc >= N. Out: C = 1 when it subtracted. A top byte at or above N's costs a trial subtraction either way.
reduce:
    lda acc+50
    cmp modn+50
    bcc @r              ; top byte below: nothing (the common case), C = 0
    bne @s
    ldx #49
@c: lda acc,x           ; top bytes equal: compare the rest from the top down
    cmp modn,x
    bcc @j
    bne @s
    dex
    bpl @c
@s: ldx #<-51
    sec
@t: lda acc+51,x
    sbc modn-205,x
    sta acc+51,x
    inx
    bne @t
    jsr @r
@r: rts
@j: ldx #REJ            ; a trial subtraction that borrows costs the same time as one that does not
@p: dex
    bne @p
    rts

; opM = acc, acc = 0
mv:
    ldx #<-51
@l: lda acc+51,x
    sta opM+51,x
    stz acc+51,x
    inx
    bne @l
    rts

; Y * 1290 cycles (C kept)
delay:
    ldx #DK
delayx:
@v: dex
    bne @v
    dey
    bne delay
    rts

reset:
    sei
    lda #3
    sta IODIR           ; EXTPW and the cart address data line are outputs
    ldx #31
@t: stz MIKEY,x         ; timers off: the power-on clear runs first
    dex
    bpl @t
    ldx #3
    txs                 ; the power-on clear runs with S 3, X 0, C clear
    ldx #0
    clc
    bra clear

hwset:
    ldx #<-14
@h: ldy hw-242,x        ; Mikey register offset
    lda hw-241,x        ; value
    sta MIKEY,y
    inx
    inx
    bne @h
    ldx #14
@p: txa
    sta $FDA0,x         ; palette green 0..14
    dex
    bpl @p
    stz $FDAF           ; ... and 0 at 15
    jmp restart

; IRQ, BRK and NMI: the boot starts again, hardware as the cart left it. The 3-byte return frame is dropped
; and S ends one above its value before the interrupt (it is never reset); X is kept, A is 0, I and C set, D and V clear (the 65C02 clears D on an interrupt itself).
irq:
    clv
    sec
    pla
    pla
    pla
    pla
clear:
    stz ptr
    lda #2
    sta ptr+1
    ldy #0
    lda #3
    sta $FFF9           ; MAPCTL: Mikey and Suzy off, so the RAM under them clears too; the last write, to $FFF9, maps them back
    tya
@c: sta (ptr),y         ; clear RAM $0200-$FFFF
    iny
    bne @c
    inc ptr+1
    bne @c
    ldx #0              ; then the stack page and the zero page (the pointer is set again below)
@z: sta $0100,x
    sta $00,x
    inx
    bne @z
    ldy #YP             ; pacing: fixed clear length
    jsr delay
    bcc hwset           ; power-on (C clear): set the hardware up now
    jmp restart

hw:                     ; Mikey register offset, value
    .byte $00, $9E, $01, $18, $08, $68, $09, $1F, $92, $0D, $94, $00, $95, $20

.segment "RODATA"
; the public Lynx modulus N, 51 bytes, least significant first
modn:
    .byte $79, $7E, $AC, $FD, $E1, $FE, $F4, $58
    .byte $2A, $BA, $F2, $4C, $36, $89, $64, $13
    .byte $1C, $D4, $1B, $38, $63, $4D, $3C, $6E
    .byte $30, $5A, $36, $00, $26, $B0, $A3, $B6
    .byte $19, $4A, $1C, $56, $FD, $3C, $B2, $71
    .byte $D7, $95, $26, $A2, $D8, $06, $28, $94
    .byte $A3, $B5, $35

.segment "VECTORS"
    .word irq           ; NMI
    .word reset         ; RESET
    .word irq           ; IRQ
