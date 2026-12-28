; SPDX-License-Identifier: MPL-2.0
; The small calls programs make at fixed addresses (vector, divide without rounding, razz forms): included by exec.s (the same assembly, kept apart for size).

; ------------------------------------------------------------------ speed and direction to a vector
; $1629: R0 = a speed, R1 = a direction (0 to 15, mod 16; 0 east, 4 north, counter-clockwise): each component is floor((speed x s + 32) / 64), s = the cosine x 128 with its magnitude cut to a whole
; number; x = the cosine, y = minus the sine. R0 = x's low byte x 256 + y's low byte, R1 = y's low byte; R2 to R4 kept. $1628: the speed is the word after the call.
; $1637: R2 = x's low byte sign-extended; $163D: the same for y. Both keep R0, R1, R3, R4.
        org     $1621
co_tab: word    0,48,90,118,128
        if      * > $1628
        fatal   "the cosine table overruns the vector entries"
        endif

        org     $1628
vector_inline:
        mvi@    r5,r0
vector: pshr    r5                      ; $1629
        pshr    r2
        jsr     r5,x_part
        pshr    r2
        jsr     r5,y_part
        andi    $FF,r2
        pulr    r0
        b       vec_2
        org     $1637
x_part: b       comp
        org     $163D
y_part: pshr    r5
        addi    4,r1                    ; y is x a quarter turn on
        jsr     r5,comp
        subi    4,r1
        pulr    r7
vec_2:  andi    $FF,r0
        swap    r0
        xorr    r2,r0
        movr    r2,r1
        pulr    r2
        pulr    r7
; R2 = x's component (see above); R0, R1, R3 and R4 kept.
comp:   pshr    r5
        pshr    r0
        pshr    r1
        andi    15,r1
        subi    8,r1
        bpl     co1
        negr    r1                      ; R1 = the steps away from west, 0 to 8
co1:    subi    4,r1
        bpl     co2
        negr    r1                      ; R1 = the table's index
        negr    r0                      ; less than a quarter turn from west: the cosine is negative
co2:    addi16  co_tab,r1
        mvi@    r1,r1
        jsr     r5,multiply
        j       co3
        if      * > $1668
        fatal   "the vector overruns sign_extend at $1668"
        endif
        org     $1D65
co3:    addi    32,r2
        sll     r2,2                    ; bits 6 to 13 to the top, then down with the sign
        sar     r2,2
        sar     r2,2
        sar     r2,2
        sar     r2,2
        pulr    r1
        pulr    r0
        pulr    r7
        if      * > $1D70
        fatal   "the vector's tail overruns its run"
        endif

; ------------------------------------------------------------------ divide without rounding ($1DFB)
; As divide, but nothing is added to the dividend: the quotient is cut toward zero. A divisor of 0 gives R0 = 0, R1 kept.
        org     $1E80
dv_trunc:
        movr    r2,r0
        beq     dv_z                    ; (dv_z: a return in the razz test below)
        org     $1E83                   ; (dvA stood here)
        pshr    r3
        pshr    r4
        b       dv_sum
        if      * > $1E87
        fatal   "divide without rounding overruns the key wait's return"
        endif

; ------------------------------------------------------------------ the razz forms and the silence ($1EB4 to $1EC3)
; $1EB4: stops whatever plays (priority $FF, a stream that only ends). $1EBA: razz of 5 ticks, only when no sound plays; $1EBD: razz of 5; $1EC1: razz of R0 ticks, only when no sound plays.
        org     $1EB4
silence:
        pshr    r5
        mvii    $FF,r3
        j       si_2
        org     $1EBA
razz5_if_idle:
        j       razz5_idle
        org     $1EBD
razz5:  mvii    5,r0
        b       razz
        org     $1EC1
razz_if_idle:
        b       razz_idle
        if      * > $1EC4
        fatal   "the razz forms overrun razz at $1EC4"
        endif
        org     $189A
si_2:   jsr     r5,sn_pr
        word    $200                    ; the stream: its end only
        if      * > $189E
        fatal   "the silence overruns the entry at $189E"
        endif
        org     $1CE2
razz_idle:                              ; razz of R0 ticks when the priority cell is 0
        mvi     $0149,r3
        tstr    r3
        beq     razz
dv_z:   jr      r5
        if      * > $1CE8
        fatal   "the razz test overruns its run"
        endif
