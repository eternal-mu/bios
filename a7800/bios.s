; SPDX-License-Identifier: MPL-2.0
; Open Atari 7800 BIOS (NMOS 6502, ca65). One source, two images: -D PAL=1 builds the 16 KiB PAL image, the default the NTSC one.
;
; Reset: initialise the chips, copy the few RAM routines the hand-off needs (the cartridge and this ROM share the same addresses, so whatever swaps one for the
; other runs from RAM), read the cartridge footer from RAM code, decide, show the boot screen (NTSC only: the PAL image owns no
; screen, so the PAL image adds no animation and no delay), and start the cart through its own reset vector: in 7800 mode when the footer rules hold, in 2600
; mode when they fail. No signature check (no key).
;
; RAM used: $40 and $41 (page 0, the cart's own work bytes), the stack page's top bytes, $2100-$2115 (the bars' display lists, NTSC),
; $2300 (the footer loader and the 7800 jump) and $0480-$04FF (the 2600 jump, then RIOT RAM zeroed). NTSC zeroes $40-$FF and $140-$1FF on the 7800 path.
        .setcpu "6502"
        .export BIOSBASE, VECTORS
        .import __RAMCODE_LOAD__, __RAMCODE_SIZE__, __RAM2600_LOAD__, __RAM2600_SIZE__

INPTCTRL = $01          ; control register, written through any address in $00-$1F
BACKGRND = $20
P0C3     = $23
P1C1     = $25
P1C2     = $26
P1C3     = $27
MSTAT    = $28
DPPH     = $2C
DPPL     = $30
CTRL     = $3C
FRAME    = $40          ; frames shown (NTSC); also the footer loader's result byte before the picture starts
CARRYBIT = $78          ; PAL: the carry of the footer loader's vector compare, until the hand-off (which leaves $43 there)
STEP     = $41          ; the wordmark's next fade step (NTSC); the range check's scratch before that

CTRL_OFF   = $7F        ; MARIA DMA off
CTRL_PIC   = $40        ; DMA on, 160 pixel mode, background border
CTRL_FIN   = $60        ; the last value left for the cart (the value both regions leave)
CTL_BIOS   = $02        ; MARIA on, BIOS mapped
CTL_CART   = $16        ; MARIA on, cartridge mapped, not locked
CTL_2600   = $00
        .ifndef PAL_PRE
PAL_PRE = 900           ; PAL: passes of a 5-cycle loop before the first vertical-blank poll, which then comes about 4 ms after reset
        .endif
        .ifndef PAL_PAD
PAL_PAD = 3             ; PAL: nops between the last poll and the control write, which falls 23 + 2 * PAL_PAD cycles after the poll (3 gives 29)
        .endif

        .segment "CODE"
BIOSBASE:
reset:  sei
        cld
        ldx #$FF
        txs
        lda #CTL_BIOS           ; the first two writes enable MARIA's HALT; the third restores the mapping the footer read starts from
        sta INPTCTRL
        lda #$00
        sta INPTCTRL
        lda #CTL_BIOS
        sta INPTCTRL
        jsr clear               ; TIA and MARIA registers known: audio silent, palettes and pointers zero
        lda #CTRL_OFF
        sta CTRL
        ldx #<(__RAMCODE_SIZE__ - 1)    ; the footer loader and the 7800 jump to $2300
:       lda __RAMCODE_LOAD__,x
        sta $2300,x
        dex
        bpl :-
        ldx #<(__RAM2600_SIZE__ - 1)    ; the 2600 jump to RIOT RAM
:       lda __RAM2600_LOAD__,x
        sta $0480,x
        dex
        bpl :-
        .ifdef PAL
        lda #$FF                ; the pad fills: 64 bytes of $FF at $2000 and 64 at $2100, nothing at $2040; our pad fill, so the MARIA registers start from a fixed value
        ldx #$3F
:       sta $2000,x
        sta $2100,x
        dex
        bpl :-
        .endif

        jsr footer              ; X = $FFF8, Y = $FFF9, FRAME = the reset vector's high byte; the BIOS is mapped again on return
        txa                     ; A: $FFF8 high nibble set and bit 0 set
        and #$F1
        cmp #$F1
        bne is2600
        tya                     ; B: $FFF9 low nibble 3 or 7 ...
        and #$0B
        cmp #$03
        bne is2600
        tya                     ; ... and the high nibble 4 or more
        and #$F0
        cmp #$40
        bcc is2600
        sta STEP                ; C: the reset vector's high byte at least the range's first page
        lda FRAME
        cmp STEP
        bcc is2600

        .ifndef PAL
        jsr show
        .else
        ldx #>PAL_PRE           ; PAL: the wait is three rising edges of MSTAT bit 7 (vertical-blank start), no delay after the third; first the pad of PAL_PRE passes
        ldy #<PAL_PRE
:       dey
        bne :-
        dex
        bpl :-
        jsr vwait               ; edge 1
        jsr clearnw             ; the picture-less clear, with no WSYNC strobe (TIA $02, MARIA $24); the pointers the cart finds follow
        lda #$27
        sta DPPH
        lda #$07
        sta DPPL
        jsr vwait               ; edge 2
        lda CARRYBIT            ; the carry bit from the footer loader's compare goes into the carry (lsr), then the hand-off cells: $0078 = $43,
        lsr a                   ; and $01F8 = $FF in the stack page. None of the loads or stores changes the carry
        lda #$43
        sta CARRYBIT
        lda #$FF
        sta $01F8
        sed                     ; P at the hand-off: decimal and interrupt disable set (V is cleared after the last wait, the waits' BIT changes it)
        sei
        jsr vwait               ; edge 3
        clv
        .repeat PAL_PAD
        nop
        .endrepeat
        jmp go7800
        .endif
        .ifndef PAL
        jsr clear               ; the picture's colours and pointers go; the last values are the ones a cart finds
        lda #$76                ; NTSC: the usual contents of the palette's last three colours and the display list pointer
        sta P1C1
        lda #$B3
        sta P1C2
        lda #$6E
        sta P1C3
        lda #$19
        sta DPPH
        lda #$00
        sta DPPL
        lda #CTRL_FIN
        sta CTRL
        lda #$00                ; zero the zero-page and stack-page RAM (inline: the stack page is cleared too)
        ldx #$C0
:       sta $3F,x
        sta $13F,x
        dex
        bne :-
        sec                     ; NTSC: carry set at the hand-off (P $2D)
        clv
        sed
        sei
        jmp go7800
        .endif

is2600:
        .ifndef PAL
        jsr show
        .endif
        lda #$00                ; RIOT RAM (the 2600 program's RAM) zero above the jump code, which runs from its first bytes
        ldx #$7F
:       sta $0480,x
        dex
        cpx #<__RAM2600_SIZE__
        bcs :-
        jmp go2600

; zero the TIA and MARIA registers $02-$2B (not the control register at $01): audio silent, every palette black, the display list pointers zero.
; Nothing above $2B is written (OFFSET, CHARBASE and the RIOT ports stay as power-up left them): the cart sets what it uses.
clear:  lda #$00
        ldx #$2B
:       sta $00,x
        dex
        cpx #$01
        bne :-
        rts

        .ifdef PAL
clearnw:lda #$00                ; as clear, without $02 and $24 (both WSYNC strobes)
        ldx #$2B
:       sta $00,x
        dex
        cpx #$24
        bne :-
        dex
:       sta $00,x
        dex
        cpx #$02
        bne :-
        rts
        .endif

        .ifndef PAL
; The boot screen: the brand animation whole, then the hold (boot_data.inc, generated from branding/). One frame a pass, the bars' widths written during the
; vertical blank; the wordmark fades up by writing its colour. Then HANDOFF_SETTLE more frames, DMA off.
show:   ldx #DLRAM_LEN - 1
:       lda DLTMPL,x
        sta DLRAM,x
        dex
        bpl :-
        lda #COL_GROUND
        sta BACKGRND
        sta P1C1
        lda #COL_MARK
        sta P0C3
        lda #>DLL
        sta DPPH
        lda #<DLL
        sta DPPL
        lda #CTRL_PIC
        sta CTRL
        lda #$00
        sta FRAME
        sta STEP
frame:  jsr JingleTick          ; jingle.s: the boot jingle, then the wait (vwait)
        ldx #NBARS - 1
bar:    lda FRAME
        sec
        sbc BSTART,x
        bcc nobar               ; not started yet
        cmp #GROW_ENTRIES
        bcc :+
        lda #GROW_ENTRIES - 1
:       clc
        adc BTBASE,x
        tay
        lda WTAB,y
        ldy BDEST,x
        sta DLRAM,y
nobar:  dex
        bpl bar
        ldx STEP
        cpx #$04
        bcs noword
        lda FRAME
        cmp STEPF,x
        bcc noword
        lda LUM,x
        sta P1C1
        inc STEP
noword: inc FRAME
        lda FRAME
        cmp #BOOT_FRAMES
        bne frame
        ldx #HANDOFF_SETTLE
:       jsr vwait
        dex
        bne :-
        lda #CTRL_OFF
        sta CTRL
        rts

        .endif

; wait for the start of the next vertical blank (MSTAT bit 7)
vwait:  bit MSTAT
        bmi vwait
:       bit MSTAT
        bpl :-
        rts

nmi:    rti
irq:    rti

        .segment "RODATA"
        .include "boot_data.inc"

        .ifndef PAL
        .include "jingle.s"
        .endif

; Runs from RAM at $2300: the cartridge replaces this ROM at the same addresses while the control register says so.
        .segment "RAMCODE"
; The first seven bytes load $13, store it to the control register and jump to $FFC8. The footer loader starts at $2307; its control stores sit at $2309,
; $2359 and $2368.
        lda #$13
        sta INPTCTRL
        jmp $FFC8
footer: lda #CTL_CART
        sta INPTCTRL
        .ifdef PAL
        ldx #$05                ; PAL carry: compare $FFFA-$FFFF with $DFFA-$DFFF, last byte first, to the first pair that differs (all equal: carry set).
:       lda $FFFA,x             ; The carry of that last compare is kept in $78 across the picture-less wait and is the carry at the hand-off.
        cmp $DFFA,x
        bne :+
        dex
        bpl :-
:       lda #$00
        rol a
        sta CARRYBIT
        .endif
        ldx $FFF8
        ldy $FFF9
        lda $FFFD
        sta FRAME
        .ifdef PAL
        and $FFFC               ; the reset vector exactly $FFFF or $0000 is an empty slot (a high byte of $FF or $00 alone is not): nothing sensible to
        cmp #$FF                ; start. Run whatever it points at, with the cartridge still mapped, and never come back (PAL, NTSC takes the 2600 path)
        beq empty
        lda $FFFC
        ora FRAME
        beq empty
        .endif
        lda #CTL_BIOS
        sta INPTCTRL
        rts
        .ifdef PAL
empty:  jmp ($FFFC)
        .endif
; the hand-off: A, X, Y and S as a cart finds them, then the cart in and through its own reset vector (flags were set by the caller)
go7800: .ifndef PAL
        ldy #$C4
        lda #$00
        ldx #$16
        txs
        ldx #CTL_CART
        stx INPTCTRL
        .else
        ldy #$FF                ; PAL: the control write, then S (X, $16, is both S and the cartridge-mapped value) and the vector read within 12 cycles
        ldx #CTL_CART
        lda #CTRL_FIN
        sta CTRL
        txs
        stx INPTCTRL
        .endif
        jmp ($FFFC)

; Runs from RIOT RAM at $0480.
        .segment "RAM2600"
; The control register answers at every address in $00-$1F: the three writes of $04 below, through TIA addresses, turn the BIOS off and the cart on
; (the last write to $01 itself is $00, and the lock is not set).
go2600: lda #CTL_2600           ; clear A, copy it to X, store it to the control register (at $0483), then 42 stores through $03+X
        tax
        sta INPTCTRL
:       sta $03,x               ; the TIA and MARIA registers $03-$2C ascending, then $02 zero, then the last values
        inx
        cpx #$2A
        bne :-
        sta $02
        lda #$04                ; the last values of $11, $1B, $1C, $0F, then $02 (a WSYNC strobe) last
        sta $11
        sta $1B
        sta $1C
        sta $0F
        sta $02
        lda #$02                ; $09 = $02, then $08 = $FD last. On MAME every TIA-range write also reaches the control register, so the $FD sets the lock and hides
        sta $09                 ; the BIOS for good: a cart's own TIA writes cannot un-hide it
        ldy #$7F                ; A, X, Y, S and P as the 2600 cart finds them
        .ifdef PAL
        ldx #$16                ; PAL: S stays $16, not $FF, so the stack page keeps its contents
        txs                     ; (the reboot cause is the lock below, not S)
        .endif
        ldx #$FF
        .ifndef PAL
        txs                     ; NTSC: S $FF at hand-off
        .endif
        nop                     ; the jump comes 32 cycles after the $02 strobe
        nop
        cmp $00
        lda #$FD
        sta $08
        sec
        sei
        jmp ($FFFC)

        .ifdef PAL
; PAL image: a hang loop, a jump to its own address.
        .segment "PALJMP"
palhang: jmp palhang
        .endif

        .segment "VECTORS"
VECTORS:
        .word nmi, reset, irq
