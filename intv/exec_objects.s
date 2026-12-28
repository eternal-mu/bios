; SPDX-License-Identifier: MPL-2.0
; The object update and the graphics-RAM upload and animation pass: included by exec.s at the end of the image's source (the same assembly, kept apart for size).
; $1871, the rest (the entry is at $1871). Its own copy of the print loop: the return must set the flags and give R3 back. On return: C = the mode bit, S Z O clear.
fi_body:
        movr    r5,r2                   ; the string's address, held over the fill (which keeps R1 to R4)
        jsr     r5,fill_entry
        movr    r2,r5
        mvi     CSMODE,r2
        andi    1,r2
fi_lp:  mvi@    r5,r0
        andi    $7F,r0
        beq     fi_end
        subi    32,r0
        sll     r0,2
        sll     r0,1
        xorr    r3,r0
        mvo@    r0,r4
        tstr    r2
        bneq    fi_lp
        andi16  $DFFF,r3                ; the mode bit clear: only the first cell keeps bit 13
        b       fi_lp
fi_end: sarc    r2,2                    ; C = the mode bit, O = 0
        pulr    r2
        pulr    r3
        jr      r5                      ; R5 is past the terminator, a ROM address: S and Z end clear
num_left:
        pshr    r3
        pshr    r0
        movr    r1,r0
        jsr     r5,fill_entry           ; R1 cells from R4 get R3
        pulr    r0
        sll     r3,1
        setc
        rrc     r3,1                    ; bit 15 set: the digit cells show it
        jsr     r5,pns_body             ; blank leading zeros, which bit 15 drops
        pulr    r3
        sdbd                            ; the leftover in R5, by the mode bit (C from the print)
        mvii    $DFFF,r5
        bnc     nl_x
        sdbd
        mvii    $18F9,r5
nl_x:   pulr    r7
; ------------------------------------------------------------------ the pieces after the effects' extra pieces (they continue at the first free word before dur_tab): `$1E23`, the idle scan's delay, `pack`'s first half
; `$1E23`: R2 = the integer square root of R1 by the division-based iteration, on 16-bit words: x = n shifted right once; q = divide(n, x), whose sum n + x/2 wraps as a signed word and whose quotient takes the sum's sign;
; y = (x + q) shifted right once; R0 = |q - y|; the loop ends when R0 is below 2 (signed), else x = y and again. R2 = y, R0 as left. R1, R3 and R4 kept; R5 = $1E2B; S set, Z, O, C clear.
; (For n of 65533 to 65535 the wrapped sum is below x, so q = 0 and x halves each pass down to y = 1, R0 = 1; most other n from 32678 up never end.)
isq:    pshr    r5
        pshr    r4
        movr    r1,r4                   ; n
        movr    r1,r2
        slr     r2,1                    ; x
isq1:   movr    r4,r1
        jsr     r5,divide               ; R0 = q (R2 = x is positive, so it comes back as it was; R3, R4 kept)
        movr    r2,r1
        addr    r0,r1
        slr     r1,1                    ; y
        subr    r1,r0                   ; q - y
        bpl     isq2
        negr    r0
isq2:   cmpi    2,r0
        blt     isq3
        movr    r1,r2
        b       isq1
isq3:   movr    r1,r2
        movr    r4,r1
        pulr    r4
        clrr    r5
        decr    r5                      ; S set, Z clear
        clrc
        ldi     $1E2B,r5
        pulr    r7
pack_body:                              ; (moved here from $1121 so that the main loop's random stage has the words)
        andi    $FF,r0                  ; R0 = (R0 low byte << 8) or (R1 low byte); R1 = its low byte
        swap    r0
        j       pack_2
oh_sub: pshr    r5                      ; (the first handler's call: ou_x comes back to ou_h)
        b       oc
; R0 = a coordinate, R1 = the mode, R3 = the axis: C clear and R2 = the edge code, or C set for no hit (a return through R5 loses S). R1 and R3 kept, R0 and R4 lost.
ed_test:
        cmpi    $200,r1
        blt     et_m1
        bneq    et_m3
        j       et_m2
et_m3:  swap    r0
        andi    $FF,r0                  ; the pixel
        movr    r3,r4                   ; the bounds $0116-$0119, maximum first
        addr    r4,r4
        addi    $0116,r4
        cmp@    r4,r0
        bgt     et_0
        cmp@    r4,r0
        blt     et_1
        setc                            ; (no hit)
        jr      r5
        if      * > $1D76
        fatal   "the extra pieces overrun fxs_v2 at $1D76"
        endif

; ------------------------------------------------------------------ the object update
; Once a main-loop pass: for each record 0 to $0104-1 (the object count): $011B = its index, $011C = its mask (1 << index), $031B = the record's address; an inactive record (word 1, the pointer P, is 0)
; stops there. Else three phases: 1 the handlers, each with R0 = the index (the one at P when the edge mode, bits 8-9 of the decle at P, is 0 and the object's mask is in $0110; then the one at P+7
; when bit 0 of the flag word at P+6 is set and the mask is in $010F; then the collision entries, col_h);
; 2 the movement (relative to the previous record when the mask is in $011A, else the velocity, scaled by 5 places, unless word 0 bit 15; an edge mode 1 to 3 then puts a coordinate that hit back and calls the handler at P, ed_axis);
; 3 the timer (word 6 counts down; at 0 the flag cell $013B + index is cleared and the handler at P+2 is called with R0 = the index). Not built: the stock responses,
; the selector table of $0115 beyond its default, the polar motion.
        org     $1F20
obj_update:
        pshr    r5
        clrr    r3
        mvii    1,r1                    ; the running mask (1 << index), kept across the inactive records
ou_lp:  mvi     $0104,r0
        cmpr    r0,r3
        bc      ou_x                    ; the index is at or above the count
        mvo     r3,$011B
        mvo     r1,$011C
        b       ou_b                    ; the rest of the pass is below: $1F2F and $1F35 are the card loader's entries (exec_cards.s)
        if      * > $1F2F
        fatal   "the object update's head overruns the card loader's entry"
        endif
        org     $1F4C
ou_h:   pshr    r5                      ; R0 = P. First the handler at P, when the edge mode (bits 8-9 of the decle at P) is 0 and the object's mask is in $0110
        movr    r0,r1
        mvi@    r1,r2
        andi    $300,r2
        bneq    oh_b
        mvi     $011C,r0
        and     $0110,r0
        beq     oh_b
        movr    r0,r3                   ; R3 = the mask, the first handler's R2
        jsr     r5,oh_sub
        jsr     r5,ou_p                 ; the handler may have changed everything
        tstr    r1
        beq     ou_x                    ; the object is gone: no second handler
oh_b:   addi    6,r1                    ; then the handler at P+7, when bit 0 of the flag word at P+6 is set and the mask is in $010F
        mvi@    r1,r0
        sarc    r0,1
        bnc     ou_x
        mvi     $011C,r0
        and     $010F,r0
        beq     ou_x
        incr    r1
        clrr    r3
        b       oc
ou_move:
        pshr    r5
        mvi     $031B,r3
        movr    r3,r4
        mvi@    r4,r0                   ; word 0
        mvi     $011A,r1
        and     $011C,r1
        bneq    om_rel
        tstr    r0
        bmi     ou_x                    ; bit 15: the velocity is not integrated (ou_x: the phase ends)
        addi    3,r4                    ; word 4
        mvi@    r4,r0                   ; word 4: dx in the high byte, dy in the low
        jsr     r5,split_core           ; R0 = dx, R1 = dy, sign-extended
        jsr     r5,ou_sel               ; both scaled by the selector $0115: R3 is lost
        mvi     $031B,r3
        movr    r3,r4
        addi    2,r4
        add@    r4,r0                   ; the new X
        add@    r4,r1                   ; the new Y
om_set:                                 ; R0 = the new X, R1 = the new Y, R3 = the record: the old ones go to $0319 / $031A, then the new ones are stored; the edge test only when either changed
        movr    r3,r4
        addi    2,r4
        mvi@    r4,r2
        mvo     r2,$0319
        mvi@    r4,r2
        mvo     r2,$031A
        subi    2,r4
        mvo@    r0,r4
        mvo@    r1,r4
        cmp     $0319,r0
        bneq    om_edge
        cmp     $031A,r1
        beq     ou_x
om_edge:
        jsr     r5,ou_p
        mvi@    r1,r1
        andi    $300,r1                 ; the mode
        beq     ou_x
        cmpi    $300,r1
        bneq    om_go
        clrr    r3                      ; mode 3 tests nothing at all when the old position is outside any bound
        mvi     $0319,r0
        jsr     r5,ed_test
        bnc     ou_x
        incr    r3
        mvi     $031A,r0
        jsr     r5,ed_test
        bnc     ou_x
om_go:  j       ed_go
om_rel:                                 ; relative to the previous record (R4 = this record + 1)
        subi    7,r4
        mvi@    r4,r0                   ; its X
        mvi@    r4,r1                   ; its Y
        addi    8,r4
        mvi@    r4,r2                   ; word 4: the offset
        movr    r2,r5
        andi    $FF,r2
        subr    r2,r5                   ; the high byte in place
        addr    r5,r0
        swap    r2
        addr    r2,r1
        b       om_set
        if      * > $1FD9
        fatal   "the object update overruns $1FD9"
        endif
        if      * > $2000
        fatal   "the object update overruns the image"
        endif
        org     $1ED8
; The edge test, in pieces that fill the free words: om_edge (after the object update), ed_go, then ed_test by mode. R1 = the mode (bits 8-9 of the decle at P), R3 = the axis (0 X, 1 Y).
; One coordinate of the current record: a hit puts it back to its old value ($0319 / $031A) and calls the handler at P with R0 = the index, R1 = the record, R2 = the code (0 right, 1 left,
; 2 bottom, 3 top), R3 = the new coordinate, R4 = the handler; $031C holds the handler's address.
ed_axis:
        pshr    r5
        mvi     $031B,r5
        addr    r3,r5
        addi    2,r5                    ; R5 = the coordinate's cell
        movr    r5,r4
        mvi@    r4,r0                   ; the new coordinate
        pshr    r0
        pshr    r5
        jsr     r5,ed_test
        pulr    r5
        pulr    r0
        bc      ed_x                    ; no hit (the pulls and the return keep C)
        pshr    r1
        movr    r3,r4
        addi    $0319,r4
        mvi@    r4,r1
        mvo@    r1,r5                   ; put back
        pshr    r3
        movr    r0,r3                   ; the new coordinate
        jsr     r5,ou_p
        movr    r1,r5
        beq     ed_z                    ; the object is gone (the X handler cleared word 1): nothing to call
        sdbd
        mvi@    r5,r4                   ; the handler at P, low byte first
        tstr    r4
        beq     ed_z
        mvo     r4,$031C
        mvi     $031B,r1
        jsr     r5,ed_call
ed_z:   pulr    r3
        pulr    r1
ed_x:   pulr    r7
et_m1:  tstr    r3
        bneq    et_m1y
        cmp     $0319,r0                ; mode 1, X: only a step past zero. C = the new one is not below the old, S = the sign of the step
        bc      et_up
        bpl     et_0                    ; upward through zero
        setc                            ; (C set: no hit)
        jr      r5
et_up:  bmi     et_1                    ; downward through zero
        jr      r5                      ; (C is set)
et_m1y: swap    r0
        andi    $FF,r0
        b       et_far
        if      * > $1F1B
        fatal   "the edge axis overruns whistle at $1F1B"
        endif
        org     $1B4D
et_far: mvii    127,r4                  ; mode 1, Y: free to 127, the second code from 192
        mvii    65,r2
        b       et_cmp
        if      * > $1B53
        fatal   "the edge piece overruns the scheduler's return piece"
        endif
        org     $1D7C
e_tab:                                  ; (E[m] >> 1) - 900, E[m] = floor(3421 x 2^(-m/12)): the note player shifts once less for it
        word    810,714,623,538,457,381,309,241,177,117,59,6
ou_timer:
        pshr    r5
        mvi     $031B,r3
        movr    r3,r4
        addi    6,r4
        mvi@    r4,r0                   ; word 6
        tstr    r0
        beq     ot_x
        decr    r4
        decr    r0                      ; (the flags of this decrement are the test: the store changes none)
        mvo@    r0,r4
        bneq    ot_x                    ; (the polar motion step is not built)
        mvi     $011B,r2
        addi    $013B,r2
        movr    r2,r4
        clrr    r0
        mvo@    r0,r4                   ; the object's flag cell
        jsr     r5,ou_p
        movr    r1,r4
        addi    2,r4
        sdbd
        mvi@    r4,r2                   ; the timer's handler at P+2
        tstr    r2
        beq     ot_x
        j       hcall
ot_x:   pulr    r7
        if      * > $1DDB
        fatal   "the sound tables and the timer overrun square at $1DDB"
        endif

hand_t2:                                ; the hand-off's end: the teardown runs on with interrupts off for about HAND_SPIN x 21 cycles more, so the frame's vertical-blank interrupt is never taken and the program starts
        mvi     PERIOD,r3               ; in a later display-off frame. The press route (the key wait set $0103) spins at once; the title route ($0103 still 0) 19 counts more. R3 ends 0.
        tstr    r3
        mvii    HAND_SPIN,r3
        bneq    hs1
        addi    19,r3
hs1:    decr    r3
        nop
        bneq    hs1
        ldi     $108B,r5
        addi    4,r5                    ; the last flag-setting instruction: R5 = $108F, positive, non-zero, no carry, so S Z O C all clear
        dis                             ; interrupts off: the program's own `eis` turns them on once its hook is in place
        pulr    r7
; ------------------------------------------------------------------ the graphics-RAM upload and the animation pass, from the hook
; $0111 = e x 4 + 2 x (the second card's double flag) + the first's, e the first object of a pair (0, 2, 4, 6); $0112/$0113 = the card number + 1 of the objects e and e+1 to upload (0 = none).
; One pass: upload those cards (8 words from the MOB picture base + 8 x card to $3800 + the object's slot, 16 words for a double card), then step e on by 2 and run the animation of its two objects.
        org     $1E25
gfx_pass:
        pshr    r5
        mvi     $0111,r3
        movr    r3,r2
        andi    1,r2
        slr     r3,2
        andi    6,r3                    ; e (gfx_up keeps R3)
        mvi     $0112,r1
        tstr    r1
        beq     gp1
        jsr     r5,gfx_up
gp1:    incr    r3                      ; e + 1
        mvi     $0111,r2
        slr     r2,1
        andi    1,r2
        mvi     $0113,r1
        tstr    r1
        beq     gp2
        jsr     r5,gfx_up
gp2:    incr    r3
        andi    6,r3                    ; the next pair
        pshr    r3
        jsr     r5,anim_obj
        mvo     r0,$0112
        pulr    r3
        pshr    r3
        pshr    r2                      ; the first object's double flag
        incr    r3
        jsr     r5,anim_obj
        mvo     r0,$0113
        sll     r2,1
        pulr    r1
        addr    r1,r2                   ; (the two flags' bits are apart)
        pulr    r3
        sll     r3,2
        addr    r3,r2
        mvo     r2,$0111
        pulr    r7
        if      * > $1E87
        fatal   "the graphics-RAM pass overruns its slot"
        endif
et_no:  setc                            ; (no hit)
        jr      r5
et_cmp: cmpr    r4,r0                   ; R4 = the last free pixel, R2 = how far past it the second code starts
        ble     et_no
        addr    r2,r4
        cmpr    r4,r0
        blt     et_0
et_1:   mvii    1,r2
        b       et_n
et_0:   clrr    r2
et_n:   addr    r3,r2
        addr    r3,r2                   ; (C clear: a hit)
        jr      r5
        if      * > $1E70
        fatal   "the edge codes overrun the cheer tail"
        endif
        org     $1E8D
; R1 = the card number + 1, R2 = 1 for a double card, R3 = the object: copy the card's rows into graphics RAM. R3 is kept.
gfx_up: pshr    r5
        pshr    r3
        decr    r1
        sll     r1,2
        sll     r1,1                    ; 8 x the card
        ldi     HDR,r4
        sdbd
        mvi@    r4,r0                   ; the MOB picture base
        addr    r0,r1
        movr    r1,r4
        mvi     CARTHDR,r1
        addr    r3,r1
        mvi@    r1,r5                   ; the object's slot
        addi16  $3800,r5
        movr    r2,r3
        incr    r3
        sll     r3,2
        sll     r3,1                    ; 8 words, 16 for a double card
gu1:    mvi@    r4,r0
        mvo@    r0,r5
        decr    r3
        bneq    gu1
        pulr    r3
        pulr    r7
        if      * > $1EC4
        fatal   "gfx_up overruns razz at $1EC4"
        endif

; The animation of one object (R3 = its index): R0 = the card number + 1 to upload, 0 if the index is at or above the count or its P is 0; R2 = the object's double flag (word 0 bit 6).
; The rate R = (word 5 >> 4) and $3F: $3F advances every call, else R << 10 is added to word 5 and the carry out advances. An advance adds 1 and clears the low nibble when it equals the frame count at P+4.
; The card is the byte at P+5 + frame x (1 + double) + 1.
        org     $17FE
load_counters:                          ; $17FE: every process counter again from the program's table
        movr    r5,r4
        j       cp_tab
        org     $1802
anim_obj:
        pshr    r5
        clrr    r2
        mvi     $0104,r0
        cmpr    r0,r3
        bc      ao_no
        movr    r3,r1
        sll     r1,2
        sll     r1,1
        addi    $031D,r1
        movr    r1,r3                   ; the record
        movr    r1,r4
        mvi@    r4,r0                   ; word 0
        mvi@    r4,r1                   ; P
        tstr    r1
        beq     ao_no
        movr    r0,r2
        andi    $40,r2
        slr     r2,2
        slr     r2,2
        slr     r2,2                    ; the double flag
        pshr    r2
        b       ao_w5
        org     $181E
        b       pc_restart              ; the process counter's restart
        org     $1821
ao_c:   cmpi    $3F,r2
        beq     ao_adv
        swap    r2
        sll     r2,2                    ; R << 10
        addr    r2,r0
        mvo@    r0,r3
        bnc     ao_cd
ao_adv: movr    r1,r4
        addi    4,r4
        mvi@    r4,r5                   ; the frame count
        b       ao_adv2                 ; (the rest sits in two free pieces: $1831 is an entry of its own)
pc_set: pshr    r5                      ; the counter of the entry at R1 becomes R0 (16 bits, bit 15 kept); R1 kept, R5 = the cell address, R0 comes back byte-swapped
        pshr    r0
        jsr     r5,pc_cell              ; R2 = the counter's high decle address
        b       pc_set2
        if      * > $1838
        fatal   "the counter set overruns the suspend slot at $1838"
        endif
        org     $1838                   ; the process-counter family's slot: the animation's code goes around it
        j       pc_suspend
        org     $183B
ao_s2:
        andi16  $FFF0,r0
ao_st:  mvo@    r0,r3
ao_cd:  mvi@    r3,r0
        b       ao_s3
        org     $1844
        j       pc_resume
        org     $1847
ao_s3:
        andi    15,r0                   ; the frame
        pulr    r2
        tstr    r2
        beq     ao_f
        b       ao_s4
        org     $17ED
ao_s4:
        sll     r0,1
ao_f:   movr    r1,r4
        addi    5,r4
        mvi@    r4,r1
        andi    $FF,r1
        addr    r1,r0
        incr    r0
        pulr    r7
ao_no:  clrr    r0
        clrr    r2
        pulr    r7
        if      * > $17FA
        fatal   "the animation's last piece overruns the return point at $17FA"
        endif

        org     $1B03
ao_w5:  addi    5,r3                    ; word 5
        mvi@    r3,r0
        b       ao_r                    ; (the rate)
hf_body:                                ; $10AB's work
        mvi@    r5,r4                   ; the field's number: below 12 an address in two decles, else one word
        pshr    r5
        movr    r4,r5
        addi16  HDR,r4
        cmpi    12,r5
        bge     hf_one
        sdbd
hf_one: mvi@    r4,r5
        pulr    r7
        if      * > $1B17
        fatal   "the header field routine overruns the sound's rejected start"
        endif

        org     $1896
pack_2: andi    $FF,r1
        xorr    r1,r0
        jr      r5

; ------------------------------------------------------------------ the default-priority entry of the noise engine
        org     $1BBB
        j       sn_def
        org     $1069
ed_call:mvi     $011B,r0                ; (moved so that the free words around obj_clear join)
        movr    r4,r7
        org     $1798
sn_def: mvii    $80,r3                  ; the common start with the default priority $80; R5 -> the stream
        b       sn_pr

; ------------------------------------------------------------------ the collision entries and the first and second handlers' call, chained over the free runs
        org     $107E
col_h:  mvo     r0,$0319                        ; R0 = P at the start of the pass, for the entries after the handlers
        pshr    r5
        jsr     r5,ou_h                         ; the first and second handlers
        mvi     $011B,r4                        ; then the entries: the low 8 bits of the object's collision cell, bit 0 first
        addi    $0107,r4
        mvi@    r4,r2
        clrr    r3                              ; R3 = the bit's number k, the target object
        tstr    r2
        beq     sch_x                           ; (a `pulr r7` within reach)
        b       col_bit
        if      * > $108F
        fatal   "a collision piece overruns its run"
        endif
        org     pn_end                  ; the collision search's pieces
cn_1:   jsr     r5,col_entry
        pulr    r3
        pulr    r2
col_nx: incr    r3                              ; the scan ends after bit k once k + 1 reaches the object count
        cmp     $0104,r3
        blt     col_bit
col_x:  pulr    r7
col_entry:pshr    r5                            ; one bit's search: the first entry whose target is k
        jsr     r5,ou_p                         ; nothing fires once the object's own block is not the one it had
        cmp     $0319,r1
        bneq    col_x                           ; (col_x, ce_x: a `pulr r7` within reach)
        movr    r1,r4
        addi    6,r4
        mvi@    r4,r0                           ; the flag word: bit 0 a second handler, bits 1 up the number of entries
        sarc    r0,1
        clrr    r2                              ; two decles further when the second handler's address stands first
        rlc     r2,1
        addr    r2,r4
        addr    r2,r4
ce_l:   decr    r0                              ; the next entry, while the count lasts
        bmi     col_x
        mvi@    r4,r5                           ; an entry: e0, e1; the target is bit 8 of e1 + 2 x bit 9 of e0 + 4 x bit 8 of e0
        mvi@    r4,r1
        b       cn_2
col_end:
pr_done:                                ; the print loop's end, out of $1523's way and within its branch's reach
        pulr    r2
        tstr    r3                      ; bit 15 set: the print_at entry, which pops its caller's link into the PC
        bmi     pr_at
        jr      r5
pr_at:  pulr    r7
        if      * > $14F1
        fatal   "the collision pieces overrun the scan's entry at $14F1"
        endif
        include "exec_title.s"          ; (the free words behind the collision pieces)
        org     $184F
cn_3:   clrr    r2
        rlc     r2,2
        b       cn_4
        if      * > $1853
        fatal   "a collision piece overruns its run"
        endif
        org     $186A
cn_4:   swap    r1                              ; bit 8 of e1 to bit 0, its low byte to the high byte
        sarc    r1,1
        rlc     r2,1
        cmpr    r3,r2
        b       cn_5
        if      * > $1871
        fatal   "a collision piece overruns its run"
        endif
        org     $18A6
cn_5:   bneq    ce_l
        sll     r1,1                            ; R1 = (e1 low byte) x 256 + 2 x bit 9 of e1
        andi    $FF,r5
        b       cn_6
        if      * > $18AD
        fatal   "a collision piece overruns its run"
        endif
        org     $1639
cn_6:   xorr    r5,r1                           ; the handler's address, bit 1 flipped by bit 9 of e1
        j       cn_6b
        if      * > $163D
        fatal   "a collision piece overruns its run"
        endif
        org     $1FD5
cn_6b:  sdbd
        cmpi    $1300,r1           ; none (0), or a stock response at $12xx, which is not built: skipped
        bc      cn_6c
        pulr    r7
        if      * > $1FDC
        fatal   "a collision piece overruns hdr_colours"
        endif
        org     $1EB2
cn_6c:  b       cn_7
        if      * > $1EB4
        fatal   "a collision piece overruns the silence entry"
        endif
        org     $1AB9
cn_7:   sll     r2,2                            ; the target must be active (word 1 of its record; R2 = k here)
        sll     r2,1
        b       cn_8
        if      * > $1ABD
        fatal   "a collision piece overruns its run"
        endif
        org     $1B1C
cn_8:   addi    $31E,r2
        mvi@    r2,r2
        tstr    r2
        beq     ce_x
        movr    r1,r4
        mvi     $031B,r1                        ; R0 = the index, R1 = the record, R2 = P, R3 = the target, R4 = the address
        b       cn_9
        if      * > $1B27
        fatal   "a collision piece overruns its run"
        endif
        org     $1B58
cn_9:   mvi     $0319,r2
        b       cn_10
        if      * > $1B5D
        fatal   "a collision piece overruns its run"
        endif
        org     $1B90
cn_10:  jsr     r5,ed_call
ce_x:   pulr    r7
        if      * > $1B95
        fatal   "a collision piece overruns its run"
        endif
        org     $1D70
oc:     movr    r1,r4                           ; a first or second handler: R1 = P or P+7 (two decles, low first), R3 = the first one's mask or 0
        sdbd
        mvi@    r4,r2
        tstr    r2
        beq     ou_x
        movr    r2,r4
        tstr    r3
        beq     oc_go
        b       cn_11
        if      * > $1D7C
        fatal   "a collision piece overruns its run"
        endif
        org     $1EAD
cn_11:  movr    r3,r2                           ; the first handler gets its mask in R2, the second its own address
oc_go:  mvi     $031B,r1                        ; R1 = the record
        b       cn_12
        if      * > $1EB2
        fatal   "a collision piece overruns its run"
        endif
        org     $1DC2
cn_12:  mvi     $011B,r0
        b       cn_13
        if      * > $1DC6
        fatal   "a collision piece overruns its run"
        endif

; ------------------------------------------------------------------ unpinned entries programs call by address
        org     $1670
clamp:                                  ; signed clamp of R0 between two inline words (low, high): R5 -> the word after them, no other register used (52 cycles)
        cmp@    r5,r0
        bge     cl1
        decr    r5
        mvi@    r5,r0
cl1:    cmp@    r5,r0
        ble     cl2
        decr    r5
        mvi@    r5,r0
cl2:    jr      r5
        org     $1745
        j       pow2_body               ; R0 = 1 << R0, R5 = $FFFF
        org     $174F
        j       pack_body               ; (the jump is the 13 cycles spent more)
        org     $1757
        j       split_body              ; R1 = the sign-extended low byte of R0, R0 = its sign-extended high byte
        org     $1760
        j       next_body               ; (the jump is the 13 cycles spent more)
        org     $1766
        movr    r1,r0                   ; R0 = (R1 - $031D) / 8, inline: 49 cycles with the call
        subi    $031D,r0
        slr     r0,2
        slr     r0,1
        jr      r5
        org     $176C
rec_addr_body:
        movr    r0,r1                   ; R1 = $031D + 8 x R0, inline: 49 cycles
        sll     r1,2
        sll     r1,1
        addi    $031D,r1
        jr      r5
        org     $1772
        movr    r0,r1                   ; record R0: R1 its address ($031D + 8 x R0), R2 and R3 the high bytes of its words 2 and 3: falls into addr_to_xy with R5 still the caller's link
        sll     r1,2
        sll     r1,1
        addi    $031D,r1
        org     $1784
        mvi@    r4,r0                   ; two words at [R4] into R0 and R1 as high bytes, then the distance below
        swap    r0
        andi    $FF,r0
        mvi@    r4,r1
        swap    r1
        andi    $FF,r1
        org     $178C
        j       dist_body               ; points A = (R0, R1), B = (R2, R3)

        org     $1680
split_body:
split_core:                             ; (the pad's words went to the edge test)
        pshr    r5
        movr    r0,r1
        andi    $FF,r1
        xori    $80,r1
        subi    $80,r1
        swap    r0
        andi    $FF,r0
        xori    $80,r0
        subi    $80,r0
        ldi     $175C,r5                ; R5 = $175C afterwards
        pulr    r7
;  The end of a handler call (the two handlers' and the timer's): R2 = the handler's address; it is entered with R0 = the object index and returns to ou_x (which pops the routine's saved return).
hcall:  mvi     $011B,r0
        ldi     ou_x,r5
        jr      r2
        if      * > $169E
        fatal   "the sign split overruns random at $169E"
        endif
        org     $16A1
pow2_body:                              ; R0 = 1 << R0 (a count of 16 or more gives 0): 21 cycles a place; R5 is the count and ends below zero
        pshr    r5
        movr    r0,r5
        mvii    1,r0
pw1:    sllc    r0,1                    ; one place too many, undone by the rotate (the bit that left sits in the carry)
        decr    r5
        bpl     pw1
        rrc     r0,1
        pulr    r7
rb_zero:jr      r5                      ; (the generator's early return)
        if      * > $16B2
        fatal   "the small entries overrun the record loader's entry at $16B2"
        endif

        org     $1BEF                   ; pieces that stood in the way of entries programs call
rn_fin: tstr    r0                      ; read_number's last step: R3 to R0 cells down from R1
        beq     rn_x
rn_w:   mvo@    r3,r1
        decr    r1
        decr    r0
        bneq    rn_w
rn_x:   pulr    r7                      ; the caller pushed its link first
dvC:    pulr    r2                      ; divide's tail (the branch on is part of divide's cycle count)
        b       dvB
sfr_body:
        pshr    r5
        movr    r1,r5
        b       snd_ptr_entry
        if      * > $1C00
        fatal   "the pieces overrun the player at $1C00"
        endif

        org     $1AB0
ou_p:   mvi     $031B,r4                ; R1 = the current record's P
        incr    r4
        mvi@    r4,r1
        jr      r5
cn_13:  pulr    r5
        jr      r4
        if      * > $1AB9
        fatal   "ou_p overruns its run"
        endif

        org     $15E1
; The generator: R0 = n bits (0 returns at once, with R0 = 0): n steps of the 16-bit generator at $035E, the new bit the xor of bits 15, 11, 2 and 0, shifted in at the bottom; R0 collects the new bits, R1 holds the state.
rand_body:
        tstr    r0
        beq     rb_zero
rb0:    pshr    r1
        pshr    r2
        pshr    r3
        pshr    r4
        movr    r0,r4
        clrr    r0
        mvi     SEED,r1
rb1:    movr    r1,r2
        slr     r2,2
        xorr    r1,r2                   ; bit 0 = bit 0 xor bit 2
        movr    r1,r3
        swap    r3                      ; the old bits 8-15 come down to bits 0-7
        slr     r3,2
        slr     r3,1                    ; bit 0 = the old bit 11, bit 4 = the old bit 15
        xorr    r3,r2
        slr     r3,2
        slr     r3,2                    ; bit 0 = the old bit 15
        xorr    r3,r2
        andi    1,r2                    ; the new bit
        sll     r1,1
        xorr    r2,r1
        sll     r0,1
        xorr    r2,r0
        decr    r4
        bneq    rb1
        mvo     r1,SEED
        pulr    r4
        pulr    r3
        pulr    r2
        pulr    r1
        jr      r5
        if      * <> $1607
        fatal   "the generator must end at $1606: the key click entries follow"
        endif
; The key click programs call, $1607 (only when nothing plays) and $160A: not played, the call returns. Behind them the print loop's tail and one collision piece.
        org     $1607
click_if_idle:
        jr      r5
        org     $160A
key_click:
        jr      r5
pn_ad:  decr    r1
        movr    r1,r2
        andi    $FF,r2
        bneq    pn_lp
pn_fin: pulr    r4
        pulr    r3
        pulr    r1
        pulr    r2
        mvi     CSMODE,r0
        andi    1,r0
        sarc    r0,2                    ; R0 = 0, Z set, O clear, C = the mode bit
        pulr    r7
cn_2:   movr    r5,r2
        swap    r2
        sarc    r2,2                            ; C = bit 8 of e0, O = bit 9
        b       cn_3
        if      * > $1621
        fatal   "the pieces behind the key click overrun the cosine table"
        endif
        org     $16C0
dist_body:                              ; points A = (R0, R1), B = (R2, R3): R0 = B.x - A.x and R1 = B.y - A.y (signed), R2 = their squares' sum, R3 = A.x, R4 = A.y (the multiply is right for a negative factor too: the low 16 bits)
        pshr    r5
        movr    r1,r4                   ; A.y waits in R4 (the multiply keeps R3 and R4)
        pshr    r0                      ; A.x on the stack, then dx and dy
        subr    r0,r2                   ; dx and dy
        subr    r1,r3
        pshr    r2
        pshr    r3
        movr    r2,r0
        jsr     r5,square               ; R2 = dx squared (R3 = dy is kept)
        movr    r3,r0
        movr    r2,r3                   ; dx squared waits in R3
        b       dist2
        if      * > $16CF
        fatal   "the distance's first piece overruns the bit helpers at $16CF"
        endif
; ------------------------------------------------------------------ the bit helpers $16CF to $16E6 and the pieces around them
; $16CF sets and $16D5 clears bit R0 of the cell $011A; $16E6 sets and $16DB clears bit R0 of the cell named by the inline word after the call (R5 returns past it). Each saves R0 and then R1 on the stack; the core (bh_core, $16E9)
; takes R0 = the bit, R1 = the cell and R5 = the return address, sets the bit with a 10-bit store (old or mask = (not old and mask) xor old) and pops R5, R1 and R0 (the entry's two saves). The clear entries enter at
; bh_clr, the same steps without the complement (old and not mask = (old and mask) xor old). R2 to R4 are kept.
        org     $16CF
        pshr    r0
        pshr    r1
        mvii    $011A,r1
        b       bh_core
        org     $16D5
        pshr    r0
        pshr    r1
        mvii    $011A,r1
        b       bh_clr
        org     $16DB
        pshr    r0
        pshr    r1
        mvi@    r5,r1
        b       bh_clr
        org     $16E0
next_body:
        incr    r1                      ; R0 = the word at [R1 + 1], flags set, R1 kept
        mvi@    r1,r0
        decr    r1
        tstr    r0
        jr      r5
        org     $16E6
        pshr    r0
        pshr    r1
        mvi@    r5,r1
bh_core:
        pshr    r5                      ; the return address (past the inline word for the inline entries)
        jsr     r5,pow2_body            ; R0 = 1 << R0
        mvi@    r1,r5                   ; the old cell
        comr    r5                      ; set: (not old and the mask) xor old = old or the mask
bh_c:   andr    r0,r5                   ; clear: (old and the mask) xor old = old and not the mask
        mvi@    r1,r0
        xorr    r0,r5
        mvo@    r5,r1
        pulr    r5
        pulr    r1
        pulr    r0
        jr      r5
        if      * <> $16F7
        fatal   "the bit helpers' core must end at $16F6: the box test follows"
        endif
; ------------------------------------------------------------------ the box test $16F7
; R1 = a record, R2 = the point (high byte a, low byte b), R4 = the sizes (high byte c, low byte d). X and Y are the high bytes of the record's third and fourth words. R5 = c - |X - a| (16 bits: a negative result is $FFxx);
; R4 = d if that borrowed, else d - |Y - b|; R0, R2 and R3 come back as the point (so S and Z are the point's), R1 is kept, C = no borrow of the last subtraction run, O = 0. 319 cycles with both differences
; non-negative, 4 more for each one negated, 315 when the horizontal test borrows: the two differences are always made and only the vertical subtraction is skipped. The path is padded to a fixed cost by box_pad.
box_test:
        pshr    r5                      ; the return address
        movr    r2,r0                   ; the point waits in R0 (the address helper keeps it)
        jsr     r5,addr_to_xy           ; R2 = X, R3 = Y
        movr    r0,r5
        andi    $FF,r5                  ; b
        subr    r5,r3
        bpl     bx_y
        negr    r3                      ; |Y - b|
bx_y:   pshr    r1                      ; R1 takes the high bytes (only R0 to R3 can swap)
        movr    r0,r1
        swap    r1
        andi    $FF,r1                  ; a
        subr    r1,r2
        bpl     bx_x
        negr    r2                      ; |X - a|
bx_x:   movr    r4,r1
        swap    r1
        andi    $FF,r1                  ; c
        andi    $FF,r4                  ; d, before the subtraction so that C survives
        subr    r2,r1                   ; c - |X - a|
        movr    r1,r5                   ; (C is kept)
        pulr    r1
        bnc     bx_out                  ; a borrow keeps R4 = d
        subr    r3,r4                   ; R4 = d - |Y - b|
bx_out: movr    r0,r3
        movr    r0,r2
        pulr    r7
dist2:  jsr     r5,square               ; R2 = dy squared
        addr    r3,r2                   ; R2 = the sum of squares
        pulr    r1                      ; dy, dx and A.x back
        pulr    r0
        pulr    r3
        ldi     $179E,r5                ; R5 = $179E afterwards
        pulr    r7
bh_clr: pshr    r5                      ; the clear entries: the core's first steps, then the tail without the complement
        jsr     r5,pow2_body
        mvi@    r1,r5
        b       bh_c
        if      * > $1730
        fatal   "the distance and the clear entry overrun copy at $1730"
        endif

; The velocity scale: R0 = dx and R1 = dy (signed) shifted left by the places the selector $0115 gives (default $0C: 3 and 3); 8 and 20 and over do not move the object,
; 18 and 19 move Y only. The table holds (X places << 5) or Y places; a place count of 16 clears the axis. Clobbers R2 and R3.
        org     $1544
ou_sel: mvi     $0115,r2
        cmpi    20,r2
        blt     os1
        mvii    20,r2
os1:    movr    r2,r3
        ldi     sel_tab,r2
        addr    r3,r2
        mvi@    r2,r2
        movr    r2,r3
        slr     r3,2
        slr     r3,2
        slr     r3,1                    ; the X places
        andi    $1F,r2                  ; the Y places
        j       os2
        if      * > $155E
        fatal   "the velocity scale overruns the scan's stub"
        endif
        org     $1EC7
os2:    decr    r3
        bmi     os3
        sll     r0,1
        b       os2
os3:    decr    r2
        bmi     os4
        sll     r1,1
        b       os3
os4:    jr      r5
        if      * > $1ED5
        fatal   "the velocity scale overruns cheer"
        endif
        org     $1DC6
sel_tab:
        word    2*32+2,4*32+2,4*32+4,6*32+4,6*32+6,8*32+6,16*32+6,16*32+8,16*32+16,1*32+1
        word    3*32+1,3*32+3,3*32+3,5*32+3,5*32+5,7*32+5,7*32+7,8*32+7
        word    16*32+7,16*32+8,16*32+16 ; 18: Y by $800, 19: Y by $1000, 20 and up: no motion
        if      * > $1DDB
        fatal   "the selector table overruns square"
        endif

; ------------------------------------------------------------------ the object records' entries
; $17B3: word 1 (the process pointer) of all eight records is cleared. Afterwards R0 = 0, R1 = $031D, R2 = $FFFF, R3 and R4 kept; the return is through the stack.
        org     $17B3
obj_clear:
        j       obj_clear_body
        org     $106F
obj_clear_body:
        pshr    r5
        mvii    $031E,r5
        clrr    r0
        mvii    7,r2
oc1:    mvo@    r0,r5
        addi    7,r5
        decr    r2
        bpl     oc1
        mvii    $031D,r1
        pulr    r7
        if      * > $108F
        fatal   "obj_clear overruns the idle loop"
        endif
        if      * > $108A
        fatal   "the idle delay overruns the cheer cap's rare half"
        endif
; $16B2 (R0 = 1) and $16B4: load object records. R0 = the count, R1 = the source (each record 8 words, each word two decles, low first), R2 = the first record's address ($031D + 8 x n). Per record:
; bit n of $011A (the relative-motion mask) is cleared, the cell $013B + n is set to 0 and the 8 words are copied. R0 to R4 are kept, R5 is clobbered, the return is through the stack.
        org     $16B2
        mvii    1,r0
load_recs:
        j       load_body
        org     $101E
load_body:
        pshr    r5
        pshr    r0
        pshr    r1
        pshr    r2
        pshr    r3
        pshr    r4
        movr    r1,r4                   ; the source
        movr    r2,r5                   ; the destination
        movr    r2,r3
        subi    $031D,r3
        slr     r3,2
        slr     r3,1                    ; R3 = n, the first record's index
lr_rec: tstr    r0
        beq     lr_done
        pshr    r0                      ; the count
        mvii    1,r1
        movr    r3,r2
lr_m:   tstr    r2
        beq     lr_m2
        sll     r1,1
        decr    r2
        b       lr_m
lr_m2:  comr    r1
        mvi     $011A,r2
        andr    r1,r2
        mvo     r2,$011A                ; bit n cleared
        mvii    $013B,r1
        addr    r3,r1
        clrr    r0
        mvo@    r0,r1                   ; the cell $013B + n
        mvii    8,r2
lr_w:   sdbd
        mvi@    r4,r1
        mvo@    r1,r5
        decr    r2
        bneq    lr_w
        incr    r3
        pulr    r0
        decr    r0
        b       lr_rec
lr_done:
        pulr    r4
        pulr    r3
        pulr    r2
        pulr    r1
        pulr    r0
        pulr    r7
        if      * > $106C
        fatal   "the record loader overruns the continue point at $106C"
        endif
et_m2:  swap    r0
        andi    $FF,r0                  ; the pixel
        movr    r3,r2
        swap    r2
        slr     r2,2                    ; 64 x the axis
        mvii    167,r4                  ; mode 2: free to X 167, Y 103; the second code from 12 past it
        subr    r2,r4
        mvii    12,r2
        j       et_cmp
        if      * > $1066
        fatal   "mode 2 overruns $1066"
        endif

        org     $1748
ao_r:   movr    r0,r2                   ; the rate = (word 5 >> 4) and $3F
        slr     r2,2
        slr     r2,2
        andi    $3F,r2
        b       ao_c
        if      * > $174F
        fatal   "the rate piece overruns the next one at $174F"
        endif
        org     $16B7
ed_go:  clrr    r3                      ; X first, then Y (R3 kept by ed_axis)
        jsr     r5,ed_axis
        incr    r3
        jsr     r5,ed_axis
        pulr    r7
        if      * > $16C0
        fatal   "ed_go overruns its gap"
        endif

        org     $1790
cd_tab: word    0,$12,$11,2,$10,1,3,$FF ; by the three upper bits: 0 disc, 1 key column 2, 2 column 1, 3 button 2, 4 column 0, 5 button 1, 6 button 3, 7 nothing
        if      * > $179C
        fatal   "the decode table overruns the counter's cell routine"
        endif

; ------------------------------------------------------------------ the rest of the object update's pass, and behind it the card loader (the words the startup animation left)
        org     $1C00
ou_b:   movr    r3,r2
        sll     r2,2
        sll     r2,1
        addi    $031D,r2
        mvo     r2,$031B
        movr    r2,r4
        incr    r4
        mvi@    r4,r0                   ; P
        tstr    r0
        beq     ou_in
        jsr     r5,col_h
        jsr     r5,ou_move
        jsr     r5,ou_timer
        mvi     $011B,r3
        mvi     $011C,r1
ou_in:  incr    r3
        sll     r1,1
        b       ou_lp
ou_x:   pulr    r7
        include "exec_cards.s"
