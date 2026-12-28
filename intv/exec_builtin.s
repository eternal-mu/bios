; SPDX-License-Identifier: MPL-2.0
; The Executive's own sounds: included by exec_sound.s (the same assembly, kept apart for size).
; ------------------------------------------------------------------ razz, cheer, whistle
; Each starts the noise engine's type (12) on a script of its own, at priority $80, with R0 (a count) kept in $0159. A script word under $200 is (length << 3 | segment). Segments 0 to 2
; are one step each (razz, the whistle's two images; $0159 falls with the second): the image goes out, $014A takes the length and the next tick wait is the length (razz) or 1 (whistle)
; reloads. Segments 3 to 7 (the cheer's opening, its sweep with noise on the tones and then volume A off, its tail) run a frame each sound tick, read again until $014B (frames done)
; reaches the length; $014A shows the frames left. A word from $200 up is $200 + (words to go back << 2) + (1 to take $0159 down first): go back while $0159 is not 0. With 0 words
; to go back it ends the sound ($200: PSG silent, the run flag $FF for one tick; $201, the cheer's end: volumes 0 and mixer $3F, the other registers left, the cells cleared).
SEG     function i,n,(n)*8+(i)
END     equ     $200
BACK    function n,dec,$200+(n)*4+(dec)

; ---- the start. `jsr r4,fx_start` with the script after it: R0 = the value for $0159; R1 and R2 kept; R3 = $80, R4 = $0155 and R5 = 0 afterwards. A priority above $80 playing: nothing happens.
        org     $1B62
fx_razz:
        jsr     r4,fx_start
        word    SEG(0,6),BACK(2,1),END
fx_whistle:
        jsr     r4,fx_start
        word    SEG(1,2),SEG(1,1),SEG(2,1),BACK(4,0),END
fx_cheer:
        jsr     r4,fx_start_pushed
        word    SEG(3,8),SEG(4,20),SEG(5,16),SEG(6,19),BACK(3,1),SEG(7,40),END+1
fx_start:
        pshr    r5
fx_start_pushed:
        mvii    $80,r3
        cmp     $0146,r3
        blt     fx_no                   ; (an equal priority is accepted, as $80 has bit 0 clear)
        movr    r4,r5                   ; the script is the stream
        jsr     r4,fx_go                ; the noise start's common part, which returns here
        mvo     r0,PSG+8                ; (R0 = 0) the mixer is 0 until the first tick
fx_no:  pulr    r7
fx_go:  pshr    r4
        b       sn_acc
        if      * > $1B95
        fatal   "the built-in starts overrun sfx_stock at $1B95"
        endif

; ---- one tick: called by the sound tick, which keeps R2 to R5. A stream at $2000 or above is a cartridge's noise stream (not played).
        org     $1BC2
snd_fx:
        pshr    r5
        mvi     SOUNDP,r4
        sdbd
        cmpi    $2000,r4
        bc      fx_no
        mvi     $014B,r2                ; frames done in the current segment
fx_rd:  mvi@    r4,r1
        cmpi    $200,r1
        bge     fx_mk
        movr    r1,r3
        slr     r3,2
        slr     r3,1                    ; the length
        andi    7,r1                    ; the segment
        cmpi    2,r1
        ble     fx_img_run              ; (the flags go with it)
        cmpr    r2,r3
        bneq    fx_run
        clrr    r2                      ; over: the next word, within this tick
        mvo     r2,$014B
        b       fx_rd
fx_run: decr    r4                      ; read this word again next tick
        mvo     r4,SOUNDP
        subr    r2,r3
        mvo     r3,$014A
        movr    r2,r0
        incr    r0
        mvo     r0,$014B
        b       fxc
        if      * > $1C00
        fatal   "the built-in tick overruns the player at $1C00"
        endif

; ---- the step counter, which programs call at $1A97 as well as the sound tick's counting pass: a noise step's $014A goes down to 1. Clobbers R0; R5 = the link.
        org     $1A97
snd_step_counter:                       ; $1A97
sk_cd:  mvi     SNDTYPE,r0
        cmpi    12,r0
        bneq    sk_x
        mvi     $014A,r0
        decr    r0
        ble     sk_x                    ; 0 and 1 hold
        mvo     r0,$014A
        jr      r5
fx_go_back:                             ; the marker's end: R0 = $0159: go back R1 words while it is not 0
        tstr    r0
        beq     fx_rd
        subr    r1,r4
        b       fx_rd
        if      * > $1AAB
        fatal   "the step counter overruns the controller decode's piece"
        endif

        org     $187E                   ; R1 = segment 0 to 2, R3 = its length, R4 = the script after it, the flags of R1 - 2
fx_img_run:
        mvo     r4,SOUNDP
        mvo     r3,$014A
        bneq    fx_im
        mvi     $0159,r0
        decr    r0
        mvo     r0,$0159
fx_im:  movr    r1,r2                   ; (R2 = 0 for razz)
        sll     r1,2
        sll     r2,1
        addr    r2,r1                   ; 6 words an image
        addi16  fx_img,r1
        movr    r1,r5
        j       fx_put
        if      * > $189E
        fatal   "the built-in image lookup overruns the entry at $189E"
        endif

        org     $1CC4
fx_put: mvii    PSG,r4
        mvi@    r5,r0
        mvo@    r0,r4                   ; registers 0-2: the periods, then register 3
        mvi@    r5,r0
        mvo@    r0,r4
        mvi@    r5,r0
        mvo@    r0,r4
        mvi@    r5,r0
        mvo@    r0,r4
        addi    4,r4                    ; on to register 8
        mvii    $38,r0
        mvo@    r0,r4
        mvii    1,r0
        mvo@    r0,r4
        mvi@    r5,r0
        mvo@    r0,r4                   ; register 10
        mvi@    r5,r0
        mvo@    r0,r4                   ; the volumes
        mvo@    r0,r4
        mvo@    r0,r4
        tstr    r2
        beq     sn_c                    ; razz: the wait is R3 = the length, in reloads, as a note's
        pulr    r7                      ; the whistle: one reload, as the sound tick has set it
razz5_idle:                             ; razz five times if no sound is playing: falls into razz_idle
        mvii    5,r0
        if      * > $1CE2
        fatal   "the built-in image writer overruns its run"
        endif

        org     $1B2C                   ; (images: registers 0-2, 3 and 10, the three volumes)
fx_img: word    $18,$30,$60,$33,8,$30   ; razz
        word    $28,$29,$2A,0,0,13      ; whistle, first
        word    $30,$29,$2A,0,0,11      ; whistle, second
fx_end: bc      fx_ce
        clrr    r0
        mvo     r0,SOUNDP               ; nothing to go on with (snd_main)
        mvo     r0,$014A
        b       sn_end                  ; the PSG silent, the run flag $FF: as a stream's end
        if      * > $1B47
        fatal   "the built-in end overruns the priority test"
        endif

        org     $1E70
fx_ce:  clrr    r0
        mvo     r0,PSG+11
        mvo     r0,PSG+12
        mvii    $3F,r1
        mvo     r1,PSG+8
        mvo     r0,$0146
        mvo     r0,SNDTYPE
        mvo     r0,$014A
        pulr    r7
        if      * > $1E83
        fatal   "the cheer's end overruns divide"
        endif

; ---- the cheer's segments (R1 = 3 to 7, R2 = frames done)
        org     $1AC0
fxc:    cmpi    5,r1
        bge     fxc_b
        cmpi    4,r1
        bneq    fxc_a
        addi    8,r2                    ; the second part goes on from frame 8
fxc_a:  mvii    $27,r0
        mvo     r0,PSG+8
        movr    r2,r3
        addi    3,r3
        slr     r3,2                    ; x = (k + 3) div 4
        subr    r3,r2
        addi    4,r2                    ; volume A = 4 + k - x, at most $0A; volume B is 2 more
        cmpi    $0A,r2
        ble     fxc_a2
        mvii    $0A,r2
fxc_a2: subi    2,r3
        bpl     fxc_a3
        clrr    r3
fxc_a3: negr    r3
        addi    $1F,r3                  ; noise period $1F less (x - 2), at least 0 less
        mvo     r3,PSG+9
fxc_v:  mvo     r2,PSG+11               ; volume A = R2, volume B two more
        addi    2,r2
        mvo     r2,PSG+12
        pulr    r7
        if      * > $1B17
        fatal   "the cheer's segments overrun the noise start's rejection"
        endif

        org     $18C9
fxc_b:  mvii    $2F,r0
        cmpi    6,r1
        beq     fxc_b2
        bgt     fxc_t
        mvii    $2C,r0
        mvo     r0,PSG+8
        mvii    $40,r0
        mvo     r0,PSG+1
        mvii    2,r0
        mvo     r0,PSG+4
        mvo     r0,PSG+5
        mvii    $0A,r2
        b       fxc_v
fxc_b2: mvo     r0,PSG+8
        clrr    r0
        mvo     r0,PSG+11
        pulr    r7
fxc_t:  mvo     r0,PSG+8                ; the tail: noise $1A rising by 1 every 2 frames to $1F
        movr    r2,r3
        slr     r3,1
        addi    $1A,r3
        cmpi    $1F,r3
        ble     fxc_t1
        mvii    $1F,r3
fxc_t1: mvo     r3,PSG+9
        decr    r2
        bmi     fxc_x                   ; its first frame still holds the volumes before it
        slr     r2,2
        slr     r2,1
        negr    r2
        addi    9,r2                    ; volume A = 9 less (frame - 1) div 8
        b       fxc_v
fxc_x:  pulr    r7
        if      * > $1902
        fatal   "the cheer's tail overruns the table head"
        endif

; ---- the sound step ($1AAD): a stream that has ended ($0145 = $FF) is cleared (run flag, priority, type) and the code after the stream's end is entered as if this call's caller had called it: the
; return in R5 and also pushed, R0 = 0, so that the code may leave by `jr r5` or by popping. A built-in's end leaves no stream ($035F = 0): the step returns.
        org     $1561
snd_main:
        mvi     SNDRUN,r0
        cmpi    $FF,r0
        bneq    sm_x
        clrr    r0
        mvo     r0,SNDRUN
        mvo     r0,$0146
        mvo     r0,SNDTYPE
        mvi     SOUNDP,r1
        tstr    r1
        beq     sm_x
        pshr    r5
        jr      r1
sm_x:   jr      r5
        if      * > $1579
        fatal   "the sound step overruns its gap"
        endif
