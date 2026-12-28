; SPDX-License-Identifier: MPL-2.0
; The startup picture: `play`, entered from the boot, drawn and held for its frames, then on to the title (anh). In two pieces, in two free runs. Included by exec_objects.s.
play:   mvii    BR_BLACK+BR_SHOWN,r2    ; every frame is waited for and counted here: the title comes on the same frame whatever the picture does
pl_f:   cmpi    BR_SHOWN,r2
        bneq    pl_n
        mvii    BR_CELL,r5              ; the picture, drawn right after a frame's interrupt, while the graphics ROM can be read
        ldi     BR_DATA,r4
        mvii    BR_MARK_FG,r1
pl_e:   cmpi    BR_END,r5               ; never past the screen, whatever graphics ROM is there
        bc      pl_n
        mvi@    r4,r0
        cmpi    BR_SKIP,r0
        bnc     pl_s
        sll     r0,2                    ; the card << 3
        sll     r0,1
        addr    r1,r0
        mvo@    r0,r5
        b       pl_e
pl_n:   jsr     r5,wait_frame
        decr    r2
        bneq    pl_f
        b       anh
        if      * > $14F1
        fatal   "the startup picture overruns the scan's entry at $14F1"
        endif

        org     $1107
pl_s:   addr    r0,r5                   ; cells skipped
        tstr    r0
        bneq    pl_e
        incr    r5                      ; a zero: the wordmark's colour, one cell on (so any bytes at all come to BR_END)
        addi    BR_STEP_FG,r1
        bneq    pl_e                    ; (always: a colour is not zero)
        if      * > $1112
        fatal   "the startup picture's skip piece overruns pow_tab"
        endif
