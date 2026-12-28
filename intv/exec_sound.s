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
        b       rn_fin                  ; (the rest stands further on: $1936 and $1937 are entries)
        org     $1936                   ; razz in place of the key click, which is never played: nothing to do
razz_over_click:
        jr      r5
        pulr    r7                      ; $1937: the return pushed already
        org     $193C

; The sound tick, once a hook pass ($1ABD) and in the boot's waits: the 8-bit counter $0148 goes down; at 0 it is reloaded from $0147 and, with the run flag $0145 at 0, the state of the sound type $0149
; is stepped: 2, 6, 10 read the next note of a flute, organ or stock stream, 4 and 8 end the silent gap of a flute or organ note, 12 (the noise engine) is not specified. Clobbers R0 and R1.
snd_tick:
        mvi     SNDCNT,r0
        decr    r0
        mvo     r0,SNDCNT
        bneq    sk_cd                   ; a pass that only counts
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
        jsr     r5,sk_d                 ; the type's step pushes this link and returns here
        pulr    r4
        pulr    r3
        pulr    r2
        pulr    r5
sk_x:   jr      r5
sk_hop: j       sk_st                   ; (a branch reaches only 1023 words)
; A marker in a built-in's script (exec_builtin.s): R1 = its word, R4 = the script after it. C of the shift = take $0159 down first; 0 words to go back ends the sound.
fx_mk:  subi    $200,r1
        sarc    r1,2                    ; R1 = the words to go back
        beq     fx_end
        mvi     $0159,r0                ; (a load keeps the flags)
        bnc     fx_go_back
        decr    r0
        mvo     r0,$0159
        b       fx_go_back
; The next word of the stream at $035F: 0 ends it (PSG silenced, $0145 = $FF: the main loop continues after the stream); bits 9-4 the note (0 a rest, $3F skip the word), bit 3 the gap flag,
; bits 2-0 the duration code with its bits reversed; the duration is 4 x (code + 1) ticks of $0147 each. A gap note sounds for the duration less 2 ticks, then the PSG is silent for 2 (flute, organ).
sk_d:   cmpi    12,r1                   ; the types are 2, 4, 6, 8, 10 and 12 (the noise engine: razz, cheer, whistle)
        beq     snd_fx
        andi    2,r1                    ; 2, 6 and 10 play notes; 4 and 8 end a note's gap: on into snd_note or away to snd_gap
        beq     snd_gap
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
        b       sn_n2
        org     $198D
stop_move_index:                        ; $198D: R0 = the object's number: R1 = its record, then as $1992
        movr    r0,r1
        sll     r1,2
        sll     r1,1
        addi    $031D,r1
stop_move_record:                       ; $1992: R1 = the record: its motion count (word 6) and its timer cell are cleared
        pshr    r5
        pshr    r2
        jsr     r5,$1766                ; R0 = the object's number, R1 = the record
        movr    r0,r2
        addi    $013B,r2
        clrr    r5
        mvo@    r5,r2
        movr    r1,r2
        addi    6,r2
        mvo@    r5,r2
        pulr    r2
        pulr    r7
        if      * > $19A2
        fatal   "the stop call overruns the title piece at $19A2"
        endif
        org     $19A8
move_to_point:                          ; $19A8: the motion is not built: the call returns (the stack and the registers as they were)
        pshr    r5
move_to_point_pushed:                   ; $19A9
        pulr    r7
sn_n2:  addi16  dur_tab,r3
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
sn_c:   mvi     SNDRELD,r1              ; ticks x the reload (a reload of 0 counts once)
        clrr    r0
sn_m:   addr    r3,r0
        decr    r1
        bgt     sn_m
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
        decr    r1
sp_d:   incr    r1                      ; R1 = n div 12; R2 ends at (n mod 12) - 12
        subi    12,r2
        bge     sp_d
        addi16  e_tab+12,r2
        mvi@    r2,r0
        addi    900,r0                  ; E >> 1
        b       sp_t
sp_s:   slr     r0,1
sp_t:   decr    r1
        bpl     sp_s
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
        mvo@    r0,r5                   ; (the sound chip's registers keep the low byte)
        swap    r0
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

; The priority sound (`sfx_noise`: the first inline word is the priority): lower than $0146 is ignored, higher accepted, equal accepted only when bit 0 of the priority is 0. Either way the caller is returned to.
; The stream format of the noise engine (type 12) is: the start state is kept, the engine does nothing.
        org     $1B47
sn_pr:  cmp     $0146,r3
        blt     sn_no2                  ; lower: rejected
        b       sn_cont                 ; (the rest is past the entry at $1A62, which is an entry of its own)
        if      * > $1B4D
        fatal   "the priority test overruns the edge piece at $1B4D"
        endif
; ($1A44-$1A60: the new $1853 fill, below)
        org     $1A44
fill_cs:
        pshr    r5                      ; the link
        mvi     CSMODE,r5
        andi    1,r5                    ; bit 0 set: no masking
        bneq    fs_m
        pshr    r4
        movr    r3,r5                   ; each later word: a copy with bit 13 cleared
        andi16  $DFFF,r5
        mvo@    r3,r4                   ; the first word, as it is
        decr    r0
        beq     fc_x
        clrc                            ; C is clear after a longer fill
fc_l:   mvo@    r5,r4
        decr    r0
        bneq    fc_l
fc_x:   pulr    r4
        pulr    r7
        if      * > $1A61
        fatal   "the fill overruns the stream entry at $1A61"
        endif
        org     $1A61
stream_ptr_inline:                      ; $1A61: R0 is the word after the call, then as $1A62
        mvi@    r5,r0
snd_ptr_entry:                          ; sets the stream pointer cells from R5 and counts entry 0 of the process table as `$1831` does
        je      snd_ptr                 ; (interrupts on)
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
        pshr    r2
        pshr    r3
        mvii    PSG,r4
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
        if      * > $1A97
        fatal   "psg_silence overruns the sound tick's counter at $1A97"
        endif
        org     $1853
fill_entry:
        b       fill_cs
        org     $1AAD
        j       snd_main                ; the sound step, called from a main loop
        org     $1ABD
        j       snd_tick                ; the sound tick, called from an interrupt hook
        org     $14F1
        j       ctl_scan                ; the hand-controller scan

; The tune and effect entries are tail calls: R5 points at the data (inline after a `jsr r5`), the routine stores it in $035F, sets the counters, silences the PSG and pops its return
; from the stack into the PC (the caller keeps its continuation there). STUB: the stream is not played.
        org     $1B27
tune_flute:
        mvii    2,r0
        j       tune_common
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
        mvi@    r5,r3                   ; the priority word
sfx_noise_pushed:                       ; $1BBF: the priority is in R3
        j       sn_pr

        org     $1EC4
razz:   j       fx_razz
        org     $1ED5
cheer:  pshr    r5
cheer_pushed:                           ; $1ED6
        b       fx_cheer
        org     $1F1B
whistle14:
        mvii    14,r0
whistle:
        j       fx_whistle

        include "exec_builtin.s"

; ------------------------------------------------------------------ the fill with the colour-stack rule ($1853), in the free words
; $1853: R0 = the count (0 is 65536), R3 = the value, R4 = the destination; the first word is written as it is, each later one with bit 13 cleared when bit 0 of CSMODE is clear.
; R1 to R4 are kept, R0 = 0 on return (R5 is left as scratch: nothing reads it). The cost is 475 + 62 n cycles
; the mode is read once and each mode has its own loop. The mode bit set: the loop writes R3 through R5 as the pointer (R4 is untouched); the default mode: R4 is saved, the first word is written from R3
; and the others from a copy with bit 13 cleared.
        org     $1A3C                   ; (free words after the sound step)
dur_tab:
        word    0,4,2,6,1,5,3,7
