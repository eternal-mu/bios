; SPDX-License-Identifier: MPL-2.0
; The program's card table into graphics RAM: the header's at the boot and at $1F2F, the caller's at $1F35. Included by exec_objects.s.
; A table is the card count, then one entry each: a word W and, when W bit 0 is set, a word F. Written: the picture form with its repeat, its three sources and its four transforms.
; Not written: the path, column and block forms (a blank card each, so the entries after one still load).
; The display is off while it loads: with interrupts off for more than a frame no vertical blank writes the display enable, and graphics RAM is free all the time. The screen's cells are not touched.
;
; Registers inside a card: R2 = the entry's flags (bits 13-15 the repeats still to do, 10-12 the row flip 0 or 7, 9 the quarter turn, 8 the mirror, 0-7 the invert mask), R3 = the row's bit mask,
; R4 = the source picture, R5 = the next byte of graphics RAM. On the stack: the address behind the last card, and above it the table (or the next card's picture).
; The entries are at $1F2F and $1F35, with the start of the load behind them; the rest runs on from the address this file is included at.
; A quarter turn clockwise: a row's bits are gathered from the picture's eight rows, the first row to the lowest bit. That is the turned picture mirrored once more than asked before the turn, so a
; turned entry mirrors when W says flip and flips when W says mirror.

ct_go2: ldi     $3800,r5
        addr    r5,r1
        pshr    r1
ct_entry:
        mvi@    r4,r0                   ; W
        clrr    r2                      ; F
        sarc    r0,1                    ; R0 = W >> 1
        bnc     ct_nf
        mvi@    r4,r2
ct_nf:  pshr    r4                      ; the table, above the end
        movr    r2,r1
        andi    7,r1
        beq     ct_pic
        clrr    r0                      ; a drawn form: graphics ROM card 0, the blank one, once and as it is
        mvii    $10,r2
ct_pic: movr    r0,r3                   ; the picture: W bits 1-6, 64 x F bit 5, 128 x F bit 6
        andi    $3F,r3
        movr    r2,r1
        andi    $60,r1
        addr    r1,r3
        addr    r1,r3
        sll     r3,2
        sll     r3,1
        movr    r2,r1                   ; F bit 4: the graphics ROM; else F bit 6: the graphics RAM ($3800 less 8 x 128); else the program's pictures
        andi    $50,r1
        beq     ct_own
        cmpi    $40,r1
        mvii    $30,r1
        bneq    ct_base
        mvii    $34,r1
ct_base:
        swap    r1
        b       ct_src
ct_own: ldi     HDR+6,r4
        sdbd
        mvi@    r4,r1
ct_src: addr    r1,r3
        andi    $388,r2                 ; the repeats (F bits 7-9) and the turn (bit 3)
        movr    r0,r4                   ; (for the invert bit)
        movr    r0,r1
        andi    $100,r1                 ; R1: mirror (W bit 9)
        andi    $80,r0                  ; R0: flip (W bit 8)
        pshr    r2
        andi    8,r2
        pulr    r2                      ; (the flags stay)
        beq     ct_up
        xorr    r0,r1                   ; turned: the two change places
        xorr    r1,r0
        xorr    r0,r1
ct_up:  tstr    r1
        beq     ct_m0
        addi    4,r2
ct_m0:  tstr    r0
        beq     ct_f0
        addi    $70,r2
ct_f0:  sll     r2,2                    ; to their places: 13-15, 10-12, 9 and 8
        sll     r2,2
        sll     r2,2
        andi    $40,r4                  ; inverted: W bit 7
        beq     ct_card
        addi    $FF,r2
ct_card:
        pulr    r4
        pulr    r1                      ; the end
        pshr    r1
        pshr    r4
        cmpr    r1,r5
        bc      ct_done                 ; the count is reached
        movr    r3,r4
        addi    8,r3
        pshr    r3                      ; the next card's picture
        mvii    $80,r3
ct_row: movr    r2,r1
        andi    $200,r1
        beq     ct_direct
        mvii    $80,r0                  ; turned: eight shifts bring the marker out
ct_col: mvi@    r4,r1
        andr    r3,r1
        negr    r1                      ; (carry = the pixel is clear)
        rrc     r0,1
        bnc     ct_col
        swap    r0
        comr    r0
        subi    8,r4
        b       ct_got
ct_direct:
        mvi@    r4,r0
ct_got: movr    r2,r1
        andi    $100,r1
        beq     ct_asis
        mvii    $100,r1                 ; mirrored: the marker again
ct_ml:  sarc    r0,1
        rlc     r1,1
        bnc     ct_ml
        movr    r1,r0
ct_asis:
        xorr    r2,r0
        movr    r2,r1
        swap    r1
        slr     r1,2
        andi    7,r1
        xorr    r5,r1
        mvo@    r0,r1
        incr    r5
        slr     r3,1
        bneq    ct_row
        pulr    r3
        addi16  $E000,r2                ; one repeat less: carry while there was one
        bc      ct_card
        pulr    r4
        b       ct_entry
ct_done:
        pulr    r1
        pulr    r1
        eis
        pulr    r7
ct_end:
        if      * > $1CC4
        fatal   "the card loader overruns the builtins at $1CC4"
        endif

        org     $1F2F
ct_header:                              ; `jsr r5`
        pshr    r5
        jsr     r5,hf_body              ; header word 8: the table
        word    8
        incr    r7                      ; past $1F35's push
        if      * <> $1F35
        fatal   "the card loader's second entry is not at $1F35"
        endif
ct_table:                               ; `jsr r4`, R5 = the table
        pshr    r4
ct_go:  cmpi    $3FF,r5                 ; (a table below $03FF is in no cartridge)
        bnc     ou_x
        movr    r5,r4
        dis                             ; assumed: the screen is kept as it is while a table loads, its cells are not touched
        mvii    1000,r0                 ; 15000 cycles, more than a frame: the display goes off
ct_wt:  decr    r0
        bneq    ct_wt
        mvi@    r4,r1
        cmpi    65,r1
        bnc     ct_cnt
        mvii    64,r1                   ; assumed: a count above 64 stops at 64
ct_cnt: sll     r1,2
        sll     r1,1
        b       ct_go2
        if      * > $1F4C
        fatal   "the card loader's start overruns ou_h at $1F4C"
        endif
