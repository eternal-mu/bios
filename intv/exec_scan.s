; SPDX-License-Identifier: MPL-2.0
; The hand-controller scan and decode: included by exec.s in its place (the same assembly, kept apart for size).
; ------------------------------------------------------------------ the hand-controller scan
; Entry $14F1 (the main loop calls it; some programs call it from their own hook): the left pad ($01FF, index 0), then the right pad ($01FE, index 1). The cells are all it keeps about a pad:
; $011F/$0120 the last disc direction (0 to 15) or key ($80 + 0 to 11), bit 6 set once released; $0121/$0122 the held side button (1 top, 2 left, 3 right, 0 none); $0123/$0124 the previous pass's sample
; (the complemented byte). A sample that differs from the previous one holds nothing; an equal one is decoded and compared with the cells, and each difference calls a handler of the table at $035D
; (16-bit addresses as two decles, low first; entry 0 disc, 1 keypad, 2 to 4 the buttons; a zero address is no handler): the button first (release, then press or repeat), then the disc or the key.
; A handler is entered by `jr` with R0 = the argument (the direction or key; 1 on a button press, 0 on its repeat, $FFFF on a release), R1 = the controller index, R2 = its own address, R4 = $0019
; (also stored in $011E). What it finds on the stack is part of the contract, and programs count words:
;   disc and keypad, left pad:  R5 = $152A (the right pad is next), and above the scan's caller one word, its return address
;   disc and keypad, right pad: R5 = the scan's return address, nothing on the stack
;   side button: R5 = $158E on a press or repeat, $155E on a release; the caller's return, then (left pad) $152A, then X (the decoded sample) on a release once more, and the address of the pad's cell
; The scan keeps R0 to R4 of nobody. With nothing called, it returns with R1 = $0120 and R4 = 0.
ctl_scan:
        pshr    r5
        ; the attract countdown: $011D (low) and $011E (high), once a pass while neither raw pad byte is $5A; when it reaches 0 the hook countdown cell becomes $80
        ; (the hook makes it $81 and the main loop's wait never ends). (What a $5A pad byte should do is not known.)
        mvi     $01FF,r0
        cmpi    $5A,r0
        beq     at_x
        mvi     $01FE,r0
        cmpi    $5A,r0
        beq     at_x
        mvi     $011D,r0
        tstr    r0
        bneq    at_l
        mvi     $011E,r1
        tstr    r1
        beq     at_x
        decr    r1
        mvo     r1,$011E
at_l:   decr    r0
        mvo     r0,$011D
        bneq    at_x
        mvi     $011E,r1
        tstr    r1
        bneq    at_x
        mvii    $80,r0
        mvo     r0,FRAMECT
at_x:   clrr    r1
        ldi     $152A,r5                ; the left pad returns to the right one
; one pad: R1 = the index, R5 = where to go afterwards
sc_pad: pshr    r5
        mvii    $01FF,r4
        subr    r1,r4
        mvi@    r4,r0
        comr    r0
        andi    $FF,r0                  ; the sample
        mvii    PADOLD,r4
        addr    r1,r4
        mvi@    r4,r2                   ; the previous one
        decr    r4
        mvo@    r0,r4
        cmpr    r0,r2
        beq     sc_dec
        clrr    r0                      ; a changed sample holds nothing
sc_dec: pshr    r1
        jsr     r5,ctl_decode           ; R2 = the button, R3 = the disc direction or key
        pulr    r1
        swap    r3
        xorr    r2,r3
        pshr    r3                      ; X: the disc or key in the high byte, the button in the low
        addi    $011F,r1                ; R1 = the pad's cell from here on
sc_side:                                ; R2 = the button; the stack: the return, X
        movr    r1,r4
        addi    2,r4
        mvi@    r4,r0                   ; the held button
        decr    r4
        cmpr    r2,r0
        beq     sd_same
        tstr    r0
        beq     sd_press
        movr    r0,r3                   ; release the held one first
        clrr    r0
        mvo@    r0,r4
        pshr    r3                      ; (a release frame is one word deeper)
        pshr    r1
        decr    r0                      ; $FFFF
        ldi     $155E,r5
        b       sd_go
sd_same:
        tstr    r2
        beq     sc_disc
        clrr    r0                      ; a repeat
        b       sd_hold
sd_press:
        mvii    1,r0
sd_hold:
        mvo@    r2,r4
        movr    r2,r3
        pshr    r1
        ldi     $158E,r5
sd_go:  incr    r3                      ; the button's entry
        b       sc_call
sc_rret:                                ; back from a release: the cell and the extra word go, X stays; the new button may be down
        pulr    r1
        pulr    r2
        pulr    r2
        pshr    r2
        andi    $FF,r2
        b       sc_side
sc_pret:                                ; back from a press or a repeat
        pulr    r1
sc_disc:                                ; R1 = the cell; the stack: the return, X
        pulr    r3
        pulr    r5                      ; nothing of ours stays under a disc or keypad handler
        swap    r3
        andi    $FF,r3
        movr    r1,r4
        mvi@    r4,r0                   ; what was dispatched last
        decr    r4
        cmpi    $FF,r3
        bneq    dk_held
        movr    r0,r2
        andi    $40,r2
        bneq    dk_x                    ; released already
        addi    $40,r0
        mvo@    r0,r4
        cmpi    $80,r0
        bge     dk_x                    ; a key's release calls nothing
        clrr    r3
        clrr    r0
        decr    r0
        b       sc_call
dk_held:
        cmpr    r3,r0
        beq     dk_x
        mvo@    r3,r4
        movr    r3,r0
        clrr    r3                      ; entry 0, the disc
        cmpi    $80,r0
        blt     sc_call
        andi    $7F,r0
        incr    r3                      ; entry 1, the keypad
sc_call:                                ; R3 = the entry, R0 = the argument, R1 = the cell, R5 = where to go afterwards
        mvi     CTLTAB,r4
        addr    r3,r4
        addr    r3,r4
        sdbd
        mvi@    r4,r2
        tstr    r2
        beq     dk_x
        mvii    $19,r4
        mvo     r4,$011E
        subi    $011F,r1
        jr      r2
dk_x:   clrr    r4
        jr      r5

; R0 = a complemented pad byte: R2 = the side button (1 top, 2 left, 3 right, 0 none), R3 = the disc direction (0 to 15, counter-clockwise from east) or $80 + the key (0 to 9, 10 CLEAR, 11 ENTER),
; $FF for neither (an unlisted pattern is none). Clobbers R0, R1 and R4. The byte's three upper bits index cd_tab: 0 the disc alone, 1 to 3 a side button, $10 + the key column, $FF nothing; the key's
; row is the one of the four low bits that is set.
ctl_decode:
        movr    r0,r1
        andi    $E0,r1
        slr     r1,2
        slr     r1,2
        slr     r1,1
        addi16  cd_tab,r1
        mvi@    r1,r2
        andi    $1F,r0
        cmpi    $10,r2
        bge     cd_key
        movr    r0,r1
        addi16  disc_tab,r1
        mvi@    r1,r3
        jr      r5
cd_key: cmpi    $FF,r2
        beq     cd_none
        movr    r2,r3
        subi    $0F,r3                  ; the column, plus 1
        clrr    r2
        mvii    1,r1                    ; the row bit: 1, 2, 4, 8 (3 keys further each)
cd_kl:  cmpr    r1,r0
        beq     cd_kh
        addi    3,r3
        sll     r1,1
        cmpi    16,r1
        bneq    cd_kl
cd_none:
        clrr    r2
        mvii    $FF,r3
        jr      r5
cd_kh:  cmpi    11,r3                   ; 3 x row + column: the keys 1 to 9, then CLEAR (10), 0, ENTER (11)
        blt     cd_k1
        bneq    cd_k12
        clrr    r3
        b       cd_k1
cd_k12: decr    r3
cd_k1:  addi    $80,r3
        jr      r5

scan_end:

        org     $1AEC
; (moved here from $152B: the left pad's return address is $152A)
snd_ptr:                                ; R5 = the stream (the call's link): its low byte at $0143, its high byte at $0144; R1 = entry 0 of the process table, on to the counter set with R0
        mvo     r5,$0143
        movr    r5,r2
        swap    r2
        mvo     r2,$0144
        ldi     HDR+2,r4
        sdbd
        mvi@    r4,r1
        j       snd_link
pc_set2:                                ; (the counter set's second half: R2 = the high decle address, the stack holds R0 and the link)
        pulr    r0
        decr    r2
        movr    r2,r5                   ; R5 = the cell address
        mvo@    r0,r2                   ; the low byte
        incr    r2
        swap    r0
        mvo@    r0,r2                   ; the high byte; R0 stays swapped
        pulr    r7
        if      * > $1B17
        fatal   "the stream start overruns the noise start's rejection"
        endif

        org     $152A
sc_right:                               ; the left pad is done
        pulr    r5
        mvii    1,r1
        j       sc_pad
        org     $1530
st16:                                   ; R0 stored as two decles (low, high) at R2, which moves on by 2; R0 is lost
        pshr    r5
        pshr    r0
        andi    $FF,r0
        mvo@    r0,r2
        incr    r2
        pulr    r0
        swap    r0
        andi    $FF,r0
        mvo@    r0,r2
        incr    r2
        pulr    r7
        if      * > $1541
        fatal   "st16 overruns pc_hi3 at $1541"
        endif
