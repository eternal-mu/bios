; SPDX-License-Identifier: MPL-2.0
; read_number, the sound engine and the Executive's own sounds: included by exec.s (the same assembly, kept apart for size).

; ------------------------------------------------------------------ read_number, the sound engine, the Executive's own sounds
        org     $1913
rn_body:                                ; the call's effects (the keypad digit handler it installs is: R4 = the table (kept at $035D), the cells it keeps, R3 written to R0 cells down from R1
        mvo     r4,CTLTAB
        mvo     r2,$0131
        movr    r1,r4
        subi    $200,r4
        mvo     r4,$0132
        mvo     r0,$0133
        pshr    r0                      ; the count and R5 wait: st16 (exec.s) stores a 16-bit value as two decles at R2 and loses R0 and R5
        pshr    r5
        movr    r5,r0
        mvii    $0137,r2
        jsr     r5,st16                 ; $0137 and $0138 = R5, then $0139 and $013A = R3
        movr    r3,r0
        jsr     r5,st16
        pulr    r5
        pulr    r0
        clrr    r2
        mvo     r2,$0134
        mvo     r2,$0135
        mvo     r2,$0136
        tstr    r0
        beq     rn_x
rn_w:   mvo@    r3,r1
        decr    r1
        decr    r0
        bneq    rn_w
rn_x:   pulr    r7                      ; the caller pushed its link first

; The sound tick, once a hook pass ($1ABD) and in the boot's waits: the 8-bit counter $0148 goes down; at 0 it is reloaded from $0147 and, with the run flag $0145 at 0, the state of the sound type $0149
; is stepped: 2, 6, 10 read the next note of a flute, organ or stock stream, 4 and 8 end the silent gap of a flute or organ note, 12 (the noise engine) is not specified. Clobbers R0 and R1.
snd_tick:
        mvi     SNDCNT,r0
        decr    r0
        bneq    sk1
        mvi     SNDRELD,r0
        mvo     r0,SNDCNT
        mvi     SNDRUN,r1
        tstr    r1
        bneq    sk_hop
        mvi     SNDTYPE,r1
        tstr    r1
        beq     sk_x
        pshr    r5
        pshr    r2
        pshr    r3
        pshr    r4
        movr    r1,r0
        andi    3,r0                    ; the types are 2, 4, 6, 8, 10 and 12: 2, 6 and 10 are the ones with 2 in the low two bits (the notes)
        cmpi    2,r0
        beq     sk_n
        cmpi    4,r1
        beq     sk_g
        cmpi    8,r1
        beq     sk_g
        cmpi    12,r1
        bneq    sk_r
        jsr     r5,snd_fx               ; the noise engine: the Executive's own effects (razz, cheer, whistle)
        b       sk_r
sk_g:   jsr     r5,snd_gap
        b       sk_r
sk_n:   jsr     r5,snd_note
sk_r:   pulr    r4
        pulr    r3
        pulr    r2
        pulr    r5
sk_x:   jr      r5
sk1:    mvo     r0,SNDCNT
        j       sk_cd

; The next word of the stream at $035F: 0 ends it (PSG silenced, $0145 = $FF: the main loop continues after the stream); bits 9-4 the note (0 a rest, $3F skip the word), bit 3 the gap flag,
; bits 2-0 the duration code with its bits reversed; the duration is 4 x (code + 1) ticks of $0147 each. A gap note sounds for the duration less 2 ticks, then the PSG is silent for 2 (flute, organ).
snd_note:
        pshr    r5
        mvi     SOUNDP,r4
sn_rd:  mvi@    r4,r1
        mvo     r4,SOUNDP
        tstr    r1
        beq     sn_end
        movr    r1,r2
        slr     r2,2
        slr     r2,2
        andi    $3F,r2                  ; the note
        cmpi    $3F,r2
        beq     sn_rd
        movr    r1,r3
        andi    7,r3
        addi16  dur_tab,r3
        mvi@    r3,r3                   ; the duration code
        incr    r3
        sll     r3,2                    ; the ticks
        movr    r1,r0
        andi    8,r0                    ; the gap flag
        pshr    r3
        pshr    r0
        mvi     SNDTYPE,r4
        jsr     r5,snd_psg              ; R2 = the note, R4 = the type
        pulr    r0
        pulr    r3
        mvi     SNDTYPE,r4
        tstr    r0
        beq     sn_c
        cmpi    10,r4
        beq     sn_c
        subi    2,r3
        incr    r4
        incr    r4                      ; the gap's state
        mvo     r4,SNDTYPE
sn_c:   mvi     SNDRELD,r1
        tstr    r1
        bneq    sn_c2
        incr    r1
sn_c2:  clrr    r0
sn_m:   addr    r3,r0
        decr    r1
        bneq    sn_m
        mvo     r0,SNDCNT
        pulr    r7
sn_end: jsr     r5,psg_silence
        mvii    $FF,r0
        mvo     r0,SNDRUN
        pulr    r7
snd_gap:                                ; the gap's two ticks: silence, then the next note
        pshr    r5
        jsr     r5,psg_silence
        mvi     SNDTYPE,r0
        subi    2,r0
        mvo     r0,SNDTYPE
        mvi     SNDRELD,r0
        sll     r0,1
        mvo     r0,SNDCNT
        pulr    r7

; R2 = the note (0 a rest), R4 = the type (2 flute, 6 organ, 10 stock): the period is ((E[n mod 12] >> (n div 12 + 1)) + 1) >> 1 with E[m] = floor(3421 x 2^(-m/12)); a flute plays it on three channels,
; an organ and the stock sound on the period, half and a quarter of it. Registers 0-2 the low bytes, 4-6 the high bits, 3 zero, 7 zero ($20 for the stock sound), volumes 11-13 15 ($3F stock, 0 a rest).
snd_psg:
        pshr    r5
        tstr    r2
        beq     sp_rest
        clrr    r1
sp_d:   cmpi    12,r2
        blt     sp_m
        subi    12,r2
        incr    r1
        b       sp_d
sp_m:   sll     r2,1
        addi16  e_tab,r2
        sdbd
        mvi@    r2,r0
        incr    r1
sp_s:   slr     r0,1
        decr    r1
        bneq    sp_s
        incr    r0
        slr     r0,1
        movr    r0,r1
        movr    r0,r2
        cmpi    2,r4
        beq     sp_w
        slr     r1,1
        slr     r2,2
sp_w:   pshr    r2                      ; the three periods go out low byte to PSG + k and high byte to PSG + 4 + k (k = 0, 1, 2): the values wait on the stack, R2 is the count, R5 the register pointer
        pshr    r1
        pshr    r0
        mvii    PSG,r5
        mvii    3,r2
sp_wl:  pulr    r0
        movr    r0,r3
        andi    $FF,r3
        mvo@    r3,r5
        swap    r0
        andi    $FF,r0
        addi    3,r5
        mvo@    r0,r5
        subi    4,r5
        decr    r2
        bneq    sp_wl
        clrr    r3
        mvo     r3,PSG+3
        mvii    15,r1
        cmpi    10,r4
        bneq    sp_v
        mvii    $20,r3
        mvii    $3F,r1
sp_v:   mvo     r3,PSG+7
sp_vv:  mvo     r1,PSG+11
        mvo     r1,PSG+12
        mvo     r1,PSG+13
        pulr    r7
sp_rest:
        clrr    r1
        b       sp_vv

; The main loop's sound step ($1AAD): a stream that has ended ($0145 = $FF) is cleared (run flag, priority, type) and the program continues at the word after the stream's 0, with R5 = $108F (the idle loop).
snd_main:
        mvi     SNDRUN,r0
        cmpi    $FF,r0
        bneq    sm_x
        clrr    r0
        mvo     r0,SNDRUN
        mvo     r0,$0146
        mvo     r0,SNDTYPE
        mvi     SOUNDP,r0
        ldi     $108F,r5
        jr      r0
sm_x:   jr      r5

; The priority sound (`sfx_noise`: the first inline word is the priority): lower than $0146 is ignored, higher accepted, equal accepted only when bit 0 of the priority is 0. Either way the caller is returned to.
; The stream format of the noise engine (type 12) is: the start state is kept, the engine does nothing.
sn_noise:
        mvi@    r5,r3                   ; the priority (kept in R3); R5 -> the stream
sn_pr:  cmp     $0146,r3
        blt     sn_no2                  ; lower: rejected
        b       sn_cont                 ; (the rest is past the entry at $1A62, which is an entry of its own)
; ($1A4A-$1A61: the new $1853 fill, below)
        org     $1A62
snd_ptr_entry:                          ; sets the stream pointer cells from R5 and counts entry 0 of the process table as `$1831` does
        j       snd_ptr
sn_cont: bgt    sn_acc                  ; greater: accepted; equal: accepted only with bit 0 of the priority clear (the flags of the compare are still live)
        movr    r3,r4
        andi    1,r4
        bneq    sn_no2
sn_acc: mvo     r3,$0146                ; accepted: the sound is started with R1, R2 and R3 kept (R3 = the priority)
        mvo     r0,$0159
        mvii    1,r4
        mvo     r4,$014A
        mvo     r5,SOUNDP
        mvii    12,r0
        jsr     r5,sn_h                 ; the tune start returns to the next word with R0 = 0, R4 = $01FE and R5 = 0
sn_fin: mvii    $014B,r4                ; then the 10 cells from $014B are cleared: R4 = $0155 afterwards, Z and C set
sn_c1:  mvo@    r0,r4
        cmpi    $0155,r4
        bneq    sn_c1
        pulr    r7
        if      * > $1A83
        fatal   "the sound engine overruns psg_silence at $1A83"
        endif

; ------------------------------------------------------------------ sound (STUBS except the entry contract)
        org     $1A83
psg_silence:                            ; the PSG registers 0-13 cleared, the mixer (register 8) set to $38; R0 to R3 are kept, R4 = $01FE and R5 = 0 afterwards
        pshr    r5
        pad     27                      ; pads the path to 497 cycles: this, the jump (13), the branch round the entry (9) and the body
        j       psg_body
        org     $184F                   ; (free words before print_at)
psg_body:
        pshr    r2
        pshr    r3
        b       psg_b2                  ; the entry $1853 (fill with the colour-stack rule) sits in the next two words
        org     $1853
fill_entry:
        b       fill_cs
        org     $1855
psg_b2: mvii    PSG,r4
        mvii    14,r2
        clrr    r3
ps1:    mvo@    r3,r4
        decr    r2
        bneq    ps1
        mvii    $38,r3
        mvo     r3,PSG+8
        pulr    r3
        pulr    r2
        clrr    r5
        pulr    r7
        org     $1A97
sk_cd:  mvi     SNDTYPE,r0
        cmpi    12,r0
        bneq    sk_x
        mvi     $014A,r0                ; the noise engine's step counter counts down to 1 while a step holds
        cmpi    1,r0
        ble     sk_x
        decr    r0
        mvo     r0,$014A
        jr      r5
        org     $1AAD
        j       snd_main                ; the sound step, called from a main loop
        org     $1ABD
        j       snd_tick                ; the sound tick, called from an interrupt hook
        org     $14F1
        j       ctl_scan                ; the hand-controller scan

; The tune and effect entries are tail calls: R5 points at the data (inline after a `jsr r5`), the routine stores it in $035F, sets the counters, silences the PSG and pops its return
; from the stack into the PC (the caller keeps its continuation there). STUB: the stream is not played.
        org     $1AE0
; The Executive's own sound effects (razz, cheer, whistle): ordinary subroutines that start the noise engine (type 12) on a script of their own in the Executive's ROM instead of a cartridge's stream.
; The priority is $80 for all three and R0 (a count of 6-tick units) is kept in $0159. A script word: 0 ends it (PSG silent, priority and type cleared), $3FF repeats from the start of the script
; plus one count word (script words to go back, $0159 taken down each time, the loop ends at 0), $3F8 to $3FE a sweep segment (cheer), else bits 1-0 the image (0 silence, 1 to 3 a row of fx_img) and bits 9-2 the number of ticks it holds.
fx_razz:
        ldi     fx_s_razz,r3            ; the script travels in R3 and the priority is the constant $80: R1 and R2 are the caller's
        b       fx_start
fx_cheer:
        ldi     fx_s_cheer,r3
        b       fx_start
fx_whistle:
        ldi     fx_s_whistle,r3
        b       fx_start
fx_sil: jsr     r5,psg_silence
        b       fx_t
fx_e3f: clrr    r0                      ; the cheer's end: the volumes 0 and the mixer $3F, the other registers as they were
        mvo     r0,PSG+11
        mvo     r0,PSG+12
        mvii    $3F,r0
        mvo     r0,PSG+8
        b       fx_e2
fx_end: jsr     r5,psg_silence          ; the end of a razz or whistle script: the run flag $FF for one tick (the sound tick clears it, sk_st), the step count 0, the priority kept
        mvii    $FF,r0
        mvo     r0,SNDRUN
        clrr    r0
        mvo     r0,$014A
        pulr    r7
fx_e2:  clrr    r0
        mvo     r0,$0146
        mvo     r0,SNDTYPE
        mvo     r0,$014A
        pulr    r7

        if      * > $1B27
        fatal   "the effect entries overrun tune_flute at $1B27"
        endif

        org     $1B27
tune_flute:
        mvii    2,r0
        j       tune_common
        org     $1B2C
snd_fx:                                 ; one tick of a type-12 effect; the stream pointer must lie in the Executive ($1000-$1FFF), else it is a cartridge's stream (not played)
        pshr    r5
        mvi     SOUNDP,r4
        movr    r4,r0
        swap    r0
        andi    $F0,r0
        cmpi    $10,r0
        bneq    fx_x
fx_rd:  mvi@    r4,r1
        mvo     r4,SOUNDP
        tstr    r1
        beq     fx_end
        cmpi    $3FF,r1
        beq     fx_lp
        cmpi    $3FE,r1
        beq     fx_e3f
        cmpi    $3FD,r1
        beq     fx_lw
        cmpi    $3F8,r1
        bge     fx_sg                   ; $3F8 to $3FE: a sweep segment (cheer)
        b       fx_img1
fx_sg:  j       fx_seg                  ; (a branch reaches only 1023 words)
fx_x:   pulr    r7                      ; (fx_t, the tick wait, sits after the boot data)
        if      * > $1B5D
        fatal   "the effect tick overruns tune_organ at $1B5D"
        endif

        org     $1B5D
tune_organ:
        mvii    6,r0
        j       tune_common
        org     $1B95
sfx_stock:
        mvii    10,r0
        j       tune_common
        org     $1BBE
sfx_noise:
        j       sn_noise

        org     $1B62
fx_start:                               ; R0 = the value for $0159, R3 = the script; the priority is $80 and R1 and R2 are not touched
        pshr    r5
        mvi     $0146,r4
        cmpi    $80,r4
        bgt     fx_no                   ; a priority above $80 is playing: this one is ignored (an equal one is accepted, as $80 has bit 0 clear)
        jsr     r5,psg_silence          ; (before the cells are cleared: it leaves R4 at $01FE, and the count loop below leaves R4 = $0155)
        mvii    $80,r4
        mvo     r4,$0146
        mvo     r0,$0159
        mvo     r3,SOUNDP
        mvii    1,r4
        mvo     r4,$014A
        clrr    r0
        mvii    $014B,r4
        mvii    10,r3
fx_c1:  mvo@    r0,r4
        decr    r3
        bneq    fx_c1
        mvii    12,r3
        mvo     r3,SNDTYPE
        mvii    2,r3
        mvo     r3,SNDCNT
        mvo     r0,SNDRUN
        mvo     r0,PSG+8                ; the mixer is 0 until the first image or sweep step
        mvii    $80,r3
fx_no:  pulr    r7

        if      * > $1B95
        fatal   "the effect start overruns sfx_stock at $1B95"
        endif

        org     $1BC1
fx_img1:
        movr    r1,r2
        slr     r2,2                    ; the ticks
        bneq    fx_n
        mvi     $0159,r2
        movr    r2,r3
        sll     r2,2
        sll     r3,1
        addr    r3,r2                   ; 6 x $0159
fx_n:   mvo     r2,$014A                ; the step's tick count, counted down to 1 by the sound tick
        andi    3,r1                    ; the image
        beq     fx_sil
        cmpi    2,r1
        blt     fx_n1
        mvii    1,r2                    ; the whistle's images: one tick each, $014A shows the number they stand for (2, 1, 1 for a cycle)
fx_n1:
        decr    r1
        movr    r1,r3
        sll     r3,2
        sll     r1,1
        addr    r3,r1
        addi16  fx_img,r1
        movr    r1,r5
        mvii    PSG,r4
        mvi@    r5,r0
        mvo@    r0,r4                   ; registers 0-2: the periods
        mvi@    r5,r0
        mvo@    r0,r4
        mvi@    r5,r0
        mvo@    r0,r4
        mvi@    r5,r0
        mvo     r0,PSG+3
        mvi@    r5,r0
        mvo     r0,PSG+10
        mvi@    r5,r0
        mvo     r0,PSG+11
        mvo     r0,PSG+12
        mvo     r0,PSG+13
        j       fx_mix
        if      * > $1C00
        fatal   "the image writer overruns the boot data at $1C00"
        endif

        org     $18C8
; the effects' images (periods of registers 0-2, register 3, register 10, the volumes) and scripts
fx_img: word    $18,$30,$60,$33,8,$30   ; razz
        word    $28,$29,$2A,0,0,13      ; whistle, first image
        word    $30,$29,$2A,0,0,11      ; whistle, second image
fx_s_razz:
        word    6*4+1,$3FF,1,0,$0AF     ; the razz image for 6 ticks, repeated R0 times ($0159 falls by 1 each unit)
fx_s_whistle:
        word    2*4+2,1*4+2,$3FD,5,1*4+3,0,$0AF ; one cycle for each unit of R0: the first image shown as 2 then 1, the second image as 1 (A, A, B), a tick each; $0159 falls with the B tick
fx_s_cheer:
        word    $3F8,$3F9,$3FA,$3FB,$3FF,2,$3FC,$3FE,0 ; steps 1 and 2 (A), steps 3 and 4 (B, repeated R0 times), step 5 (the tail), the end
fx_len: word    8,20,16,19,40           ; the steps' lengths in ticks (28, 35 and 40 with the pairs together)
; one repeat of a script: the word after $3FF counts the words to go back ($0159 taken down, the loop ends at 0)
fx_lp:  mvi@    r4,r2
        mvi     $0159,r0
        decr    r0
        mvo     r0,$0159
        beq     fx_lp1                  ; the count has run down: on to the next word
        subr    r2,r4
        subi    2,r4
fx_lp1: mvo     r4,SOUNDP
        b       fx_rd
        if      * > $1903
        fatal   "the effect tables overrun hand_tail at $1903"
        endif

        org     $1EC4
razz:   j       fx_razz
        org     $1ED5
cheer:  b       fx_cheer
        org     $1F1D
whistle:
        j       fx_whistle

; ------------------------------------------------------------------ the fill with the colour-stack rule ($1853), in the free words
; $1853: R0 = the count (0 is 65536), R3 = the value, R4 = the destination; the first word is written as it is, each later one with bit 13 cleared when bit 0 of CSMODE is clear.
; R1 to R4 are kept, R0 = 0 on return (R5 is left as scratch: nothing reads it). The cost is 475 + 62 n cycles (49 n with the mode bit set):
; the mode is read once and each mode has its own loop of the per-word cost above. The default mode's pieces sit in free words and every hop between them (`b` = 9 cycles) is counted in
; the budget in place of a pad. The mode bit set: the loop writes R3 through R5 as the pointer (R4 is untouched); the default mode: R4 is saved, the first word is written from R3 and the others
; from a copy with bit 13 cleared.
        org     $1A4A
fill_cs:
        pshr    r5                      ; the link
        mvi     CSMODE,r5
        andi    1,r5                    ; bit 0 set: no masking
        beq     fc_d
        movr    r4,r5                   ; the pointer
fs_l:   mvo@    r3,r5                   ; 49 a word with the count
        pad     18
        decr    r0
        beq     fs_x
        b       fs_l
fs_x:   pad     10                      ; the base (475)
        pulr    r7
        if      * > $1A5E
        fatal   "the fill overruns the bit-helper pad at $1A5E"
        endif
        org     $18A6                   ; the default mode: the first word, then the loop, and the way out
fc_d:   pshr    r4
        mvo@    r3,r4                   ; the first word, as it is
        decr    r0
        bneq    fc_la                   ; more words (taken: 9)
        b       fc_x2                   ; a count of 1: the hops of the way out
        if      * > $18AD
        fatal   "the default fill's first piece overruns the word at $18AD"
        endif
        org     $1B20
fc_la:  movr    r3,r5                   ; each later word: a copy with bit 13 cleared (30 cycles with the hop)
        andi16  $DFFF,r5
        b       fc_lb
        if      * > $1B27
        fatal   "the fill's copy piece overruns the word at $1B27"
        endif
        org     $1A8C
fc_lb:  mvo@    r5,r4                   ; 32 with the pad and the branch: 62 a word in all
        clrc
        clrc
        decr    r0
        bneq    fc_la
        b       fc_x2
        if      * > $1A97
        fatal   "the default fill's loop overruns the sound's own piece at $1A97"
        endif
        org     $1AA7
fc_x2:  b       fc_x3                   ; the way out: three hops of 9 (the first is the caller's own `b` to here) and the restore
fc_x3:  b       fc_x4
fc_x4:  pulr    r4
        pulr    r7
        if      * > $1AAD
        fatal   "the fill's last piece overruns the sound step at $1AAD"
        endif
