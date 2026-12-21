; SPDX-License-Identifier: MPL-2.0
; The object update and the graphics-RAM upload and animation pass: included by exec.s at the end of the image's source (the same assembly, kept apart for size).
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
        jsr     r5,divide               ; R0 = q (R2, R3, R4 kept)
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
dvC:    pulr    r4                      ; divide's tail
        b       dvB
sc_idle:mvii    41,r1                   ; an idle controller: 645 cycles more in all (this, the jump in and the jump back); r1 is read again at sc_nxt
sc_il:  decr    r1
        bneq    sc_il
        j       sc_nxt
pack_body:                              ; (moved here from $1121 so that the main loop's random stage has the words)
        andi    $FF,r0                  ; R0 = (R0 low byte << 8) or (R1 low byte); R1 = its low byte
        swap    r0
        j       pack_2
; The object stage's cycle pads, `jsr r5` with R3 the count: pd_h spends 25 + 15 x 4 = 85 cycles, pd_t 34 + 15 x 8 = 154. hcall is the shared end of a handler call (the first handler's and the timer's):
; R2 = the handler's address; it is entered with R0 = the object index and returns to ou_x (which returns from the stage that jumped here).
hcall:  mvi     $011B,r0
        ldi     ou_x,r5
        jr      r2
pd_h:   mvii    4,r3
pd_l:   decr    r3
        bneq    pd_l
        jr      r5
pd_t:   mvii    8,r3
        b       pd_l
hand_t2:                                ; the hand-off's end: the press route (the key wait set $0103) goes on to the spin at once, the title route ($0103 is still 0) waits 19 counts more first
        mvi     PERIOD,r3               ; (the title route lands 401 cycles after the press route's; the press route is 35 cycles later because of the test, so 723 counts)
        tstr    r3
        beq     hs_t
        j       hand_tail
hs_t:   mvii    HAND_SPIN+19,r3
        j       hs1
        if      * > $1D77
        fatal   "the extra pieces overrun fxs_v2 at $1D77"
        endif

; ------------------------------------------------------------------ the object update
; Once a main-loop pass: for each record 0 to $0104-1 (the object count): $011B = its index, $011C = its mask (1 << index), $031B = the record's address; an inactive record (word 1, the pointer P, is 0)
; stops there. Else three phases: 1 the handler (when the edge mode, bits 8-9 of the decle at P, is 0 and the object's mask is in $0110; the address is the 16-bit value at P) with R0 = the index;
; 2 the movement (relative to the previous record when the mask is in $011A, else the velocity, scaled by 5 places, unless word 0 bit 15; edge mode 3 clamps to the bounds $0116-$0119 and calls the handler);
; 3 the timer (word 6 counts down; at 0 the flag cell $013B + index is cleared and the handler at P+2 is called with R0 = the index). Open: the second handler, the collision entries, edge modes 1 and 2,
; the selector table of $0115 beyond its default, the polar motion.
        org     $1F20
obj_update:
        pshr    r5
        clrr    r3
        mvii    1,r1                    ; the running mask (1 << index), kept across the inactive records
        pad     9                       ; pads the path to 82 cycles with no record
ou_lp:  mvi     $0104,r0
        cmpr    r0,r3
        bc      ou_done                 ; the index is at or above the count
        mvo     r3,$011B
        mvo     r1,$011C
        movr    r3,r2
        sll     r2,2
        sll     r2,1
        addi16  $031D,r2
        mvo     r2,$031B
        movr    r2,r4
        incr    r4
        mvi@    r4,r0                   ; P
        tstr    r0
        beq     ou_in
        jsr     r5,ou_h
        jsr     r5,ou_move
        jsr     r5,ou_timer
        mvi     $011B,r3
        mvi     $011C,r1
ou_in:  incr    r3
        sll     r1,1
        pad     8                       ; an inactive record costs a flat 155 cycles, not 180 + 34 a record index
        b       ou_lp
ou_done:
        pulr    r7
ou_edge:                                ; R1 = P: R2 = the edge mode (bits 8-9 of the decle at P)
        movr    r1,r4
        mvi@    r4,r2
        swap    r2
        andi    3,r2
        jr      r5
ou_p:   mvi     $031B,r4                ; R1 = the current record's P
        incr    r4
        mvi@    r4,r1
        jr      r5
ou_h:   pshr    r5
        jsr     r5,ou_p
        jsr     r5,ou_edge
        tstr    r2
        bneq    ou_x
        mvi     $0110,r0
        mvi     $011C,r3
        andr    r3,r0
        beq     ou_x
        jsr     r5,pd_h                 ; the first-handler dispatch costs 62 cycles over a record's own; the pad adds the rest (97 with the jump to hcall)
ou_call:                                ; R1 = P: the handler at P (two decles, low first) is called with R0 = the index and returns to ou_x, which returns from the routine that jumped here
        movr    r1,r4
        sdbd
        mvi@    r4,r2
        tstr    r2
        beq     ou_x
        j       hcall
ou_x:   pulr    r7
ou_move:
        pshr    r5
        mvi     $031B,r3
        movr    r3,r4
        mvi@    r4,r0                   ; word 0
        mvi     $011A,r1
        mvi     $011C,r2
        andr    r2,r1
        bneq    om_rel
        tstr    r0
        bmi     om_x                    ; bit 15: the velocity is not integrated
        movr    r3,r4
        addi    4,r4
        mvi@    r4,r0                   ; word 4: dx in the high byte, dy in the low
        movr    r0,r1
        swap    r1
        andi    $FF,r1
        xori    $80,r1
        subi    $80,r1
        andi    $FF,r0
        xori    $80,r0
        subi    $80,r0                  ; dy
        jsr     r5,ou_sel               ; both scaled by the selector $0115: R3 is lost
        mvi     $031B,r3
        tstr    r1
        bneq    om_ch
        tstr    r0
        beq     om_x                    ; unchanged: the phase ends
om_ch:  movr    r3,r4
        addi    2,r4
        mvi@    r4,r2
        addr    r1,r2
        decr    r4
        mvo@    r2,r4                   ; X
        mvi@    r4,r2
        addr    r0,r2
        decr    r4
        mvo@    r2,r4                   ; Y
        jsr     r5,ou_p
        jsr     r5,ou_edge
        cmpi    3,r2
        bneq    om_x
        jsr     r5,om_edge
om_x:   pulr    r7
om_rel: movr    r3,r4                   ; relative to the previous record
        subi    6,r4
        mvi@    r4,r1                   ; its X
        mvi@    r4,r2                   ; its Y
        movr    r3,r4
        addi    4,r4
        mvi@    r4,r0                   ; word 4: the offset
        movr    r0,r5
        andi16  $FF00,r5
        addr    r5,r1
        andi    $FF,r0
        swap    r0
        addr    r0,r2
        movr    r3,r4
        addi    2,r4
        mvo@    r1,r4
        mvo@    r2,r4
        pulr    r7
        if      * > $2000
        fatal   "the object update overruns the image"
        endif
        org     $1ED7
om_edge:                                ; edge mode 3: X to $0116-$0117 (max, min), Y to $0118-$0119; the handler is called when either was clamped
        pshr    r5
        mvi     $031B,r4
        addi    2,r4
        mvi@    r4,r0
        mvi     $0117,r1
        mvi     $0116,r2
        jsr     r5,cl_axis
        pshr    r1
        mvi     $031B,r4
        addi    2,r4
        mvo@    r0,r4                   ; X
        mvi@    r4,r0
        mvi     $0119,r1
        mvi     $0118,r2
        jsr     r5,cl_axis
        decr    r4
        mvo@    r0,r4                   ; Y
        pulr    r2
        addr    r2,r1
        tstr    r1
        beq     ou_x
        jsr     r5,ou_p
        b       ou_call
cl_axis:                                ; R0 = a coordinate, R1 = the minimum pixel, R2 = the maximum: R0 clamped, R1 = 1 if it was
        pshr    r3
        movr    r0,r3
        swap    r3
        andi    $FF,r3                  ; the pixel (a wrap below 0 reads as $C0 and above)
        cmpi    $C0,r3
        bc      cx_lo
        cmpr    r2,r3
        beq     cx_ok
        bc      cx_hi
        cmpr    r1,r3
        bc      cx_ok
cx_lo:  movr    r1,r0
        swap    r0
        b       cx_hit
cx_hi:  movr    r2,r0
        swap    r0
cx_hit: mvii    1,r1
        pulr    r3
        jr      r5
cx_ok:  clrr    r1
        pulr    r3
        jr      r5
        if      * > $1F1D
        fatal   "the edge clamp overruns whistle at $1F1D"
        endif
        org     $1D7C
dur_tab:
        word    0,4,2,6,1,5,3,7
e_tab:
        word    93,13
        word    156,12
        word    231,11
        word    60,11
        word    155,10
        word    2,10
        word    115,9
        word    235,8
        word    107,8
        word    242,7
        word    127,7
        word    20,7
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
        nop                             ; a running timer costs 34 cycles more: the pad
        bneq    ot_x                    ; (the polar motion step is open)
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
        jsr     r5,pd_t                 ; the expiry call costs 194 cycles over a static record with the running pad; this pad adds the rest (166 with the jump to hcall)
        j       hcall
ot_x:   pulr    r7
        if      * > $1DDB
        fatal   "the sound tables and the timer overrun square at $1DDB"
        endif

; ------------------------------------------------------------------ the graphics-RAM upload and the animation pass, from the hook
; $0111 = e x 4 + 2 x (the second card's double flag) + the first's, e the first object of a pair (0, 2, 4, 6); $0112/$0113 = the card number + 1 of the objects e and e+1 to upload (0 = none).
; One pass: upload those cards (8 words from the MOB picture base + 8 x card to $3800 + the object's slot, 16 words for a double card), then step e on by 2 and run the animation of its two objects.
        org     $1E25
gfx_pass:
        pshr    r5
        mvi     $0111,r0
        movr    r0,r3
        slr     r3,2
        andi    6,r3                    ; e
        movr    r0,r2
        andi    1,r2
        mvi     $0112,r1
        tstr    r1
        beq     gp1
        jsr     r5,gfx_up
gp1:    mvi     $0111,r0
        movr    r0,r3
        slr     r3,2
        andi    6,r3
        incr    r3
        movr    r0,r2
        slr     r2,1
        andi    1,r2
        mvi     $0113,r1
        tstr    r1
        beq     gp2
        jsr     r5,gfx_up
gp2:    mvi     $0111,r3
        slr     r3,2
        addi    2,r3
        andi    6,r3                    ; the next pair
        pshr    r3
        jsr     r5,anim_obj
        mvo     r0,$0112
        pshr    r2                      ; the first object's double flag
        mvi     $0111,r3
        pulr    r1
        pulr    r3
        incr    r3
        pshr    r3
        pshr    r1
        jsr     r5,anim_obj
        mvo     r0,$0113
        sll     r2,1
        pulr    r1
        xorr    r1,r2
        pulr    r3
        decr    r3
        sll     r3,2
        xorr    r3,r2
        mvo     r2,$0111
        pulr    r7
        if      * > $1E87
        fatal   "the graphics-RAM pass overruns its slot"
        endif
        org     $1E8D
; R1 = the card number + 1, R2 = 1 for a double card, R3 = the object: copy the card's rows into graphics RAM. R3 is kept.
gfx_up: pshr    r5
        pshr    r3
        decr    r1
        movr    r1,r0
        sll     r0,2
        sll     r0,1                    ; 8 x the card
        ldi     HDR,r4
        sdbd
        mvi@    r4,r1                   ; the MOB picture base
        addr    r1,r0
        movr    r0,r4
        mvi     CARTHDR,r1
        addr    r3,r1
        mvi@    r1,r0                   ; the object's slot
        addi16  $3800,r0
        movr    r0,r5
        mvii    8,r3
        tstr    r2
        beq     gu1
        mvii    16,r3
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
        org     $17FD
anim_obj:
        pshr    r5
        clrr    r2
        mvi     $0104,r0
        cmpr    r0,r3
        bc      ao_no
        movr    r3,r1
        sll     r1,2
        sll     r1,1
        addi16  $031D,r1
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
        addi    5,r3                    ; word 5
        mvi@    r3,r0
        b       ao_r                    ; (the rate: moved out of the way of the restart entry at $181E)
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

; ------------------------------------------------------------------ the cheer sweeps
; One frame of a sweep segment per tick: $014B counts the frames of the segment in progress (the effect start clears it); the segment word is read again next tick until the segment's length is reached.
; A (28 ticks): mixer $27, noise period $1F falling by 1 every 4 frames, volumes rising from 4 and 6 over 6 frames; B (36): mixer $2C, channel 1 low $40, high bytes 2, volumes $0A and $0C;
; tail (39): mixer $2F, noise period $1A rising by 1 every 8 frames, volumes falling from 9 and $0B by 1 every 8 frames.
        org     $1561
fx_seg:                                 ; R1 = the segment word, R4 = the script after it
        subi    $3F8,r1
        movr    r1,r5
        mvi     $014B,r3
        movr    r5,r2
        addi16  fx_len,r2
        mvi@    r2,r2                   ; the segment's length
        cmpr    r2,r3
        bneq    fxs_f
        clrr    r0                      ; the segment is over: the next word, within this tick
        mvo     r0,$014B
        j       fx_rd
fxs_f:  movr    r3,r0
        incr    r0
        mvo     r0,$014B
        decr    r4                      ; read this word again next tick
        mvo     r4,SOUNDP
        movr    r2,r0
        subr    r3,r0
        mvo     r0,$014A                ; the step's ticks left, N down to 1
        j       fxs_disp
        if      * > $158E
        fatal   "the cheer sweeps overrun their gap"
        endif
        org     $186A
fxs_disp:                               ; R5 = the step 0 to 4: steps 1 and 2 are A, 3 and 4 B, 5 the tail
        cmpi    2,r5
        blt     fxs_a
        j       fxs_d2                  ; the rest of the dispatch sits in the words the hook's rule freed (the entries $1871 and $189E need the words here)
        if      * > $1871
        fatal   "the cheer dispatch overruns the entry at $1871"
        endif
        org     $1878
fxs_bj: j       fxs_b
        if      * > $187B
        fatal   "the cheer dispatch's jump overruns print_inline"
        endif
        org     $187E
fxs_a:  movr    r5,r2
        sll     r2,2
        sll     r2,1
        addr    r2,r3                   ; step 2 (R5 = 1) goes on from the frame step 1 ended on: k = R3 + 8 R5, the frame of the sweep, 0 to 27
        mvii    $27,r0
        mvo     r0,PSG+8
        movr    r3,r2
        addi    3,r2
        slr     r2,2                    ; x = (k + 3) div 4
        movr    r2,r0
        subi    2,r0
        bpl     fxs_n
        clrr    r0
fxs_n:  negr    r0
        addi    $1F,r0                  ; the noise period: $1F less (x - 2), at least $1F: 1 less every 4 frames from k = 9
        mvo     r0,PSG+9
        movr    r3,r0
        addi    4,r0
        subr    r2,r0                   ; volume 11: 4 + k - x (4, 4, 5, 6, 7, 7, 8, 9, 10), at most $0A; volume 12 is 2 more
        j       fxs_cap                 ; the volume's cap and the write, in a gap (the entry $189E needs the words here)
        if      * > $189E
        fatal   "the cheer segment A overruns the entry at $189E"
        endif
        org     $1E6E
fxs_t:
        mvii    $2F,r0                  ; the tail: the noise period starts at $1A and rises by 1 every 2 frames to $1F
        mvo     r0,PSG+8
        movr    r3,r2
        slr     r2,1
        addi    $1A,r2
        cmpi    $1F,r2
        ble     fxs_t1
        mvii    $1F,r2
fxs_t1: mvo     r2,PSG+9
        j       fxs_v
        if      * > $1E87
        fatal   "the cheer tail overruns the post-title stub"
        endif
; The tail's volumes: $09 and $0B from the second frame of the step (the first still holds step 4's), both falling by 1 every 8 frames.
; fxs_v and pack_body sit in single free pieces (chained by branches): the words around the bit helpers are full.
        org     $1B58
fxs_v:  decr    r3
        bmi     fxs_e
        b       fxs_v2
        org     $1D77
fxs_v2: slr     r3,2
        mvii    9,r0
        b       fxs_v3
        org     $1DF2
fxs_v3: slr     r3,1
        subr    r3,r0
        j       fxs_av                  ; volume 11 = 9 less (R3 div 8), volume 12 two more
        org     $113C
pack_2: andi    $FF,r1
        xorr    r1,r0
        jr      r5
        org     $1AB0
fxs_b2: mvii    $2F,r0                  ; step 4: mixer $2F, volume 11 off
        mvo     r0,PSG+8
        clrr    r0
        mvo     r0,PSG+11
        mvii    1,r2
        j       fx_t
        if      * > $1ABD
        fatal   "step 4 overruns the sound tick's slot"
        endif
        org     $1AC0
fxs_b:  cmpi    3,r5
        beq     fxs_b2
        mvii    $2C,r0
        mvo     r0,PSG+8
        mvii    $40,r0
        mvo     r0,PSG+1
        mvii    2,r0
        mvo     r0,PSG+4
        mvo     r0,PSG+5
        mvii    $0A,r0
        mvo     r0,PSG+11
        mvii    $0C,r0
        mvo     r0,PSG+12
fxs_e:  mvii    1,r2                    ; one tick
        j       fx_t
        if      * > $1AE0
        fatal   "the cheer sweeps overrun fx_razz"
        endif

; ------------------------------------------------------------------ the default-priority entry of the noise engine
        org     $1BBB
        j       sn_def
        org     $1B1C
sn_def: mvii    $80,r3                  ; the common start with the default priority $80; R5 -> the stream
        b       sn_pr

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
        pad     58                      ; pads the path to 185 cycles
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

        org     $15FB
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
        if      * <> $1621
        fatal   "the generator must end at $1620: ctl_decode follows"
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
        b       bh_pad                  ; the plain entry's own `b`, here to the pad: 26 more cycles in all (8 + two hops of 9)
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
        b       box_pad                 ; 9 here, 13 there and 9 back: 31 cycles plus the pad
bx_back:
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

; The velocity scale: R1 = dx and R0 = dy (signed) shifted left by the places the selector $0115 gives (default $0C: 3 and 3); 8 and 20 and over do not move the object,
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
        sll     r1,1
        b       os2
os3:    decr    r2
        bmi     os4
        sll     r0,1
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
        ldi     $031E,r5
        clrr    r0
        mvii    7,r2
oc1:    mvo@    r0,r5
        addi    7,r5
        decr    r2
        bpl     oc1
        mvii    40,r1                   ; this loop pads the path to 970 cycles
oc2:    decr    r1
        bneq    oc2
        pad     18
        ldi     $031D,r1
        pulr    r7
        if      * > $108F
        fatal   "obj_clear overruns the idle loop"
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
        sdbd
        subi    $031D,r3
        slr     r3,2
        slr     r3,1                    ; R3 = n, the first record's index
        mvii    3,r2                    ; 65 cycles once and 217 a record: 946 cycles for one record and 6602 for eight
ld0:    decr    r2
        bneq    ld0
        pad     13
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
        mvii    14,r2
lr_p:   decr    r2
        bneq    lr_p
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

        org     $1748
ao_r:   movr    r0,r2                   ; the rate = (word 5 >> 4) and $3F
        slr     r2,2
        slr     r2,2
        andi    $3F,r2
        b       ao_c
        if      * > $174F
        fatal   "the rate piece overruns the next one at $174F"
        endif
        org     $1A5E                   ; (the free words after the fill)
bh_pad: clrc                            ; 8 cycles, then two hops of 9 (the second goes to the core)
        clrc
        b       bh_hop
        if      * > $1A62
        fatal   "bh_pad overruns the stream-pointer entry at $1A62"
        endif
        org     $17B6
bh_hop: b       bh_core
        org     $14E5                   ; (the words the hook's rule freed)
box_pad:
        pad     13                      ; (nopp and a nop)
        b       bx_back

        org     $14EA                   ; (the words the hook's rule freed)
fxs_d2: cmpi    4,r5
        bneq    fxs_bj
        j       fxs_t
        if      * > $14F1
        fatal   "the cheer dispatch overruns the scan entry at $14F1"
        endif
        org     $11D4                   ; (the words after the boot's `j play`)
fxs_cap:
        cmpi    $0A,r0
        bgt     fxs_cx
        j       fxs_av                  ; the volumes are written from the gap after the player
        if      * > $11F3
        fatal   "the cheer cap overruns the animation's hand-over"
        endif
        org     $108A
fxs_cx: mvii    $0A,r0
        j       fxs_av
        if      * > $108F
        fatal   "the cheer cap's rare half overruns the next piece"
        endif

; ------------------------------------------------------------------ the controller decode (moved here from exec.s for the source size limit)
        org     $1621                   ; print_num ends at $15FA: the generator (rand_body, exec_objects.s) fills $15FB to $1620, the decoder follows
; R0 = a complemented pad byte: R2 = the side button entry (2 to 4), R3 = the disc direction (0 to 15, counter-clockwise from east, 16 in all), R4 = the keypad key (0 to 11),
; each $FF when the byte has none (an unlisted pattern is none). Clobbers R0 and R1. The byte's three upper bits index cd_tab: 0 the disc alone, 2 to 4 a side button (the entry),
; $10 + the key column, $FF nothing; the key's row is the one of the four low bits that is set (a loop up the four, 3 keys a row).
ctl_decode:
        movr    r0,r4
        andi    $1F,r4                  ; the low five bits: the disc direction's index, the key's row bit
        movr    r0,r1
        andi    $E0,r1
        slr     r1,2
        slr     r1,2
        slr     r1,1                    ; the three upper bits, 0 to 7
        addi16  cd_tab,r1
        mvi@    r1,r2
        cmpi    $10,r2
        bge     cd_key
        movr    r4,r1                   ; the disc alone (0) or a side button (2 to 4): the disc direction too
        addi16  disc_tab,r1
        mvi@    r1,r3
        mvii    $FF,r4
        tstr    r2
        bneq    cd_ret
        movr    r4,r2                   ; the disc alone: no side button
cd_ret: jr      r5
cd_key: mvii    $FF,r3
        cmpi    $FF,r2
        beq     cd_none
        movr    r2,r1
        subi    $10,r1                  ; the key's column
        mvii    $FF,r2
        mvii    1,r0                    ; the row bit: 1, 2, 4, 8 (3 keys further each)
cd_kl:  cmpr    r0,r4
        beq     cd_kh
        addi    3,r1
        sll     r0,1
        cmpi    16,r0
        bneq    cd_kl
cd_none:mvii    $FF,r4                  ; no row bit, or two bits: not a key
        jr      r5
cd_kh:  addi16  key_tab,r1
        mvi@    r1,r4
        jr      r5
cd_tab: word    0,$12,$11,3,$10,2,4,$FF ; by the three upper bits: 0 disc, 1 key column 2, 2 column 1, 3 side 3, 4 column 0, 5 side 2, 6 side 4, 7 nothing

        if      * > $1668
        fatal   "ctl_decode overruns sign_extend at $1668"
        endif

