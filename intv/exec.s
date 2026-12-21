; SPDX-License-Identifier: MPL-2.0
; Open Intellivision Executive ROM, CP1610, Macroassembler AS (build/cp1610.mk). Written from public documentation only.
; One 4096-word image at $1000-$1FFF; a gap is the fill word $0000 (HLT), so a stray jump stops the CPU. Every word is a 10-bit value (a 16-bit constant goes through SDBD: the `ldi` macro).
; The CPU has no call table: games call routines by address (`jsr r5, <address>`), so every pinned routine sits at its address (intv/pins.toml; pin-check): a short body inline, or a `j` to a body
; placed in the free words between the pins. Pointer registers of the indirect moves are R1-R6 (R4 and R5 advance after each use; R0 cannot point); shifts and rotates take R0-R3 only.
; This file builds the boot, the cartridge header and hand-off, the dispatcher, the memory, print, random and arithmetic routines. The process table, the motion-object engine, the controller decode
; and the sound stream are stubs at their documented entry points (a `jr r5`, or a jump back into the main loop for the return points), marked STUB.
; Text is written as numbers (asl drops a string constant in `word` without an error); the boot animation's data and the graphics ROM come from intv/gen_boot.py and intv/gen_grom.py at build time.
        cpu     CP-1600

; Cycle padding: a game can see how long a routine takes, so each routine is padded to a fixed cost. `pad n` spends exactly n cycles (n = 4 or 6 and up) with no effect on any register
; or flag a game reads: nop = 6, clrc = 4 (the status word is saved before a hook runs and carries no result), nopp = 7 (two words), a branch to the next word = 9 (two words).
; `dly n,r` spends exactly n cycles (n = 40 and up) in a counting loop on register `r` (kept, pushed and pulled): 27 + 15 a count, the rest by `pad`.
pad     macro   n
        if      (n)#6 = 0
        rept    (n)/6
        nop
        endm
        elseif  (n)#6 = 1
        rept    (n)/6-1
        nop
        endm
        nopp
        elseif  (n)#6 = 2
        rept    (n)/6-1
        nop
        endm
        clrc
        clrc
        elseif  (n)#6 = 3
        rept    (n)/6-1
        nop
        endm
        b       *+2
        elseif  (n)#6 = 4
        rept    (n)/6
        nop
        endm
        clrc
        else
        rept    (n)/6-1
        nop
        endm
        clrc
        nopp
        endif
        endm
dly     macro   n,r
        pshr    r
        mvii    ((n)-33)/15,r
$$l:    decr    r
        bneq    $$l
        pulr    r
        pad     (n)-27-15*(((n)-33)/15)
        endm

ldi     macro   value,reg               ; a 16-bit constant: SDBD turns the immediate into two decles
        sdbd
        mvii    value,reg
        endm
andi16  macro   value,reg
        sdbd
        andi    value,reg
        endm
xori16  macro   value,reg
        sdbd
        xori    value,reg
        endm
addi16  macro   value,reg
        sdbd
        addi    value,reg
        endm

        ifndef  HAND_SPIN
HAND_SPIN equ   723                     ; hand-off delay loop count (21 cycles each; the route test before it costs 35 cycles)
        endif
STACK   equ     $02F1                   ; R6 at reset: the Executive's stack grows up from here
HOOK    equ     $0100                   ; the interrupt hook, low byte then high byte
FRAMECT equ     $0102                   ; the hook's phase code (at or above $80) or frame countdown
PERIOD  equ     $0103                   ; the main loop's frame period, 3 to 6, not a key code
CSMODE  equ     $0105                   ; the header's colour-stack mode word, copied at hand-off
CARTHDR equ     $02F0                   ; the active cartridge header pointer ($5014 put there at boot)
POSTADR equ     $0319                   ; Executive scratch (16-bit RAM used as scratch): the post-title code address
FRMCNT  equ     $031A                   ; Executive scratch: the hook counts frames here while a phase code is in $0102 (the boot waits on it)
SOUNDP  equ     $035F                   ; the sound engine's stream pointer
SNDRUN  equ     $0145                   ; the sound engine's run flag (0 = run, $FF = stopped)
SNDRELD equ     $0147                   ; the sound tick's reload value
SNDCNT  equ     $0148                   ; the sound tick's free-running 8-bit down counter
SNDTYPE equ     $0149                   ; the sound type (0 = idle)
PADOLD  equ     $0123                   ; the controller scan's complemented copies of the pad bytes: left, then right
SCN_IDX equ     $0319                   ; the scan's own cells (16-bit RAM used as scratch, boot-only cells shared): the controller index it is on
SCN_PK  equ     $031A                   ; the old pad byte (low) and the new one (high), complemented
SCN_STG equ     $031C                   ; the stage of events (1 button release, 2 button press or repeat, 3 disc release, 4 disc press, 5 keypad)
PROC    equ     $0125                   ; the process table's counters, two cells an entry
SEED    equ     $035E
CTLTAB  equ     $035D                   ; the hand-controller dispatch table pointer
BACKTAB equ     $0200
HDR     equ     $5000                   ; the cartridge header: 20 words, then the title
STIC    equ     $0000
PSG     equ     $01F0

; ------------------------------------------------------------------ vectors and the interrupt dispatcher
        org     $1000
reset:  j       boot                    ; hardware reset vector: the CPU starts here
        org     $1004
interrupt:                              ; hardware interrupt vector (the STIC's frame interrupt); the CPU has pushed R7 (the return address)
        pshr    r0
        gswd    r0
        pshr    r0                      ; the status word
        pshr    r1
        pshr    r2
        pshr    r3
        pshr    r4
        pshr    r5
        mvii    HOOK,r4
        sdbd
        mvi@    r4,r0                   ; r0 = the hook: low byte at $0100, high byte at $0101
        clrc                            ; (the hook is entered 123 cycles after the interrupt, the hardware takes 12; the rest of the cycles are in call_hook)
        jsr     r5,call_hook            ; R5 = the word after this jsr = isr_return
        if      * <> $1014
        fatal   "the dispatcher must end at $1013 so that R5 = $1014"
        endif
isr_return:                             ; a hook that returns through R5 lands here: restore everything and return to the interrupted code
        pulr    r5
        pulr    r4
        pulr    r3
        pulr    r2
        pulr    r1
        pulr    r0                      ; the status word
        rswd    r0
        pulr    r0
        pulr    r7
        org     $1066                   ; (free words after the record loader)
call_hook:
        nopp
        jr      r0

; The return points the Executive hands to cart code in R5: they resume the main loop or the scan.
        org     $106C
        j       handoff                 ; the continue point the post-title code pops or jumps to
        org     $158E
        j       scan_step               ; return from a controller handler: the scan goes on with its next event
        org     $155E
        j       scan_step               ; return from a side-button release handler
        org     $10A6
        j       scan_step               ; return from a disc or keypad handler
        org     $17FA
        j       sch_back                ; return from a process-table callback

; The main loop. A program start returns here (R5 = $108F). Every pass begins with `eis`: the dispatcher never re-enables interrupts.
; When the hook's countdown has run down (zero, or $FF: the 8-bit cell cannot hold a negative) it is reloaded from the frame period ($0103), then in order: the generator advances by the
; elapsed frames, the object update, the process-table scheduler, the controller scan and the sound step (the end of a stream).
        org     $108F
idle:   eis                             ; the spin loop costs 29 cycles a pass: eis, the read, the test, the branch
        mvi     FRAMECT,r0
        tstr    r0
        bneq    idle                    ; still counting (or a phase code); the hook never leaves a negative count (hk_neg)
idl1:   jsr     r5,rand_main            ; the frame count reload and one random step (the words are needed for the return point at $10A6)
        jsr     r5,obj_update
        jsr     r5,sched
        jsr     r5,ctl_scan
        jsr     r5,snd_main
        b       idle
        if      * > $10A6
        fatal   "the main loop overruns the pad return point at $10A6"
        endif
        org     $1069                   ; (3 free words: the idle scan's jump)
sc_i2:  j       sc_idle
        org     $10AA                   ; (the stub at $10A6 sits in the words between)

; ------------------------------------------------------------------ the process table
; The header's process table (header words 2 and 3 point at it): pairs of 16-bit words (routine address, period), a zero address ends the list. The setup copies each period to its counter
; (two cells an entry from $0125). The scheduler, once a main-loop pass: a counter of 0 is disabled, else it is decremented, and at 0 it is reloaded and the routine called.
; The callback gets R0 = its address, R2 = its counter's address, R3 = the period, R4 = the next counter's address, R5 = $17FA, and returns by `jr r5` with the stack balanced.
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
sched:
        pshr    r5
        ldi     HDR+2,r4
        sdbd
        mvi@    r4,r1
        tstr    r1
        beq     sch_x
        mvii    PROC,r2
sch_lp: movr    r1,r4
        sdbd
        mvi@    r4,r0                   ; the routine (the list ends on a zero)
        tstr    r0
        beq     sch_x
        pshr    r0
        sdbd
        mvi@    r4,r3                   ; the period
        movr    r4,r1                   ; the next entry
        movr    r2,r4
        sdbd
        mvi@    r4,r0                   ; the counter; R4 = the next counter's address
        tstr    r0
        bmi     sch_d                   ; bit 15 set: suspended, skipped with its count kept
        bneq    sch_a
sch_d:  pulr    r0
        movr    r4,r2                   ; disabled: on to the next
        b       sch_lp
sch_a:  decr    r0
        bneq    sch_s
        movr    r3,r0                   ; at 0 the period is reloaded and the routine called
        jsr     r5,st16
        movr    r2,r4                   ; R4 = the next counter's address
        subi    2,r2                    ; R2 = this entry's counter
        pulr    r0                      ; R0 = the routine
        pshr    r1
        pshr    r4
        eis
        ldi     $17FA,r5
        jr      r0
sch_s:  jsr     r5,st16
        pulr    r0
        b       sch_lp
sch_x:  pulr    r7
        if      * > $1126
        fatal   "the process table overruns vblank_blank at $1126"
        endif

; The Executive's own interrupt hook, and the "video blank" routine games call from theirs (pinned): the body is elsewhere (hook_body).
        org     $111A
rand_main:
        mvi     PERIOD,r0
        mvo     r0,FRAMECT
        mvii    1,r0
        j       rb0                     ; one step a pass, whatever the period (265 cycles; the body's pushes make it about 30 more)
        if      * > $1126
        fatal   "rand_main overruns the hook at $1126"
        endif
        org     $1126
vblank_blank:
        j       hook_body
        org     $1129                   ; (the free words between the video blank entry and the boot hold the boot's table)
init_tab:                               ; (address, value) pairs ending in a zero address: the random seed, the sound counters, the title's state cells
        word    SEED,$03FF
        word    $0147,1
        word    $0115,$0C
        word    $0116,$A0
        word    $0117,$08
        word    $0118,$60
        word    $0119,$08
        word    $0104,8
        word    $0102,$84
        word    0

; ------------------------------------------------------------------ boot: reset to hand-off
; Order: stack, PSG silenced, the hook, $02F0, the early-bypass windows ($7000 then $4800: viable = the first word is a 10-bit decle, an empty window reads $FFFF),
; then RAM $0102-$01FF cleared, the init table, interrupts on, the boot animation, the title (the cartridge's title and year), the post-title code, the key wait and the program start.
bypass  macro   win,link
        ldi     win,r1
        mvi@    r1,r0
        andi16  $FC00,r0
        bneq    $$no
        mvii    $01FE,r4                ; R0 = 0, R1 = the window, R4 = $01FE, R5 = the word after that check's operand
        ldi     link,r5
        jr      r1
$$no:
        endm

        org     $1140
boot:   mvii    STACK,r6
        clrr    r0
        mvo     r0,STIC+$20             ; the STIC raises no frame interrupt until the display enable is written
        jsr     r5,psg_silence
        mvii    $26,r0                  ; the hook: vblank_blank, $1126
        mvo     r0,HOOK
        mvii    $11,r0
        mvo     r0,HOOK+1
        ldi     $5014,r0
        mvo     r0,CARTHDR
        bypass  $7000,$103D
        bypass  $4800,$1041
        mvii    $0102,r4
        mvii    254,r0
        jsr     r5,clear_mem            ; this also clears the PSG registers at $01F0-$01FD: on the title path they stay zero, the mixer included
        ldi     init_tab,r4
it1:    mvi@    r4,r1
        tstr    r1
        beq     it2
        mvi@    r4,r0
        mvo@    r0,r1
        b       it1
it2:    eis
        jsr     r5,wait_frame
        ; the STIC, inside the first vertical blank: the documented values (MOB X registers, colour stack 0 and border, delays), black for our screen
        mvii    $0B,r0
        mvii    STIC,r4
        mvii    8,r1
it3:    mvo@    r0,r4
        decr    r1
        bneq    it3
        clrr    r0
        mvii    STIC+$28,r4             ; the colour stack, the border, the delays and the border control: $28 to $32 in one loop (the three registers between are unused and read back 0)
        mvii    11,r1
it4:    mvo@    r0,r4
        decr    r1
        bneq    it4
        mvi     STIC+$21,r0             ; a read selects colour-stack mode
        mvii    BACKTAB,r4
        mvii    240,r0
        jsr     r5,clear_mem
        ; the graphics RAM, 64 cards of 8 bytes
        ; cards 49 to 63 zero; the last frame's 8 bytes past the end land on the mirror of card 0
        ldi     $3808,r4
        mvii    8,r3
gc1:    jsr     r5,wait_frame
        mvii    64,r2
        mvii    $FF,r0                  ; six frames of solid cards, then two of zero
        cmpi    2,r3
        bgt     gc2
        clrr    r0
gc2:    mvo@    r0,r4
        decr    r2
        bneq    gc2
        decr    r3
        bneq    gc1
        jsr     r5,wait_frame
        mvii    1,r0                    ; card 0 keeps one pixel in its third row
        ldi     $3802,r4
        mvo@    r0,r4
        ; the boot animation (intv/gen_boot.py, played by `play` after the data at $1C00): packed elements per frame; the foreground colour is 4 + the palette index
        j       play
        if      * > $11D4
        fatal   "the boot overruns the cheer cap at $11D4"
        endif
        org     $11DB                   ; the words after the cheer cap
cp_tab:
        ldi     HDR+2,r4                ; the process table's counters
        sdbd
        mvi@    r4,r1                   ; the table: pairs of (routine, period) words, a zero routine ends it
        tstr    r1
        beq     cp_x
        mvii    PROC,r5
        movr    r1,r4
cp_l:   sdbd
        mvi@    r4,r0
        tstr    r0
        beq     cp_x
        sdbd
        mvi@    r4,r1
        mvo@    r1,r5
        swap    r1
        mvo@    r1,r5
        b       cp_l
        if      * > $11F3
        fatal   "cp_tab overruns the animation's hand-over at $11F3"
        endif
        org     $11F3                   ; the animation's hand-over
anh:
        mvii    BR_HOLD,r3              ; the finished picture stays up for half a second
an4:    jsr     r5,wait_frame
        decr    r3
        bneq    an4
        ; the title: the cartridge's title and year, in white on black (the maker's own title screen is not specified and not copied)
        mvii    $88,r0                  ; the phase code of the title and the key wait
        mvo     r0,FRAMECT
        mvii    BACKTAB,r4
        mvii    216,r0                  ; the first 216 cells (the picture and the title lie inside; the last 24 are blank from the boot's first clear): 24 cycles a cell, 576 less than 240
        jsr     r5,clear_mem
        ldi     HDR+10,r4
        sdbd
        mvi@    r4,r1                   ; r1 = the title pointer
        movr    r1,r4
        mvi@    r4,r0                   ; r0 = the year minus 1900; r4 -> the first character
        pshr    r0
        movr    r4,r2                   ; r2 = the text
tl1:    mvi@    r4,r1
        tstr    r1
        bneq    tl1                     ; r4 -> the word after the terminator: the post-title code
        mvo     r4,POSTADR
        subr    r2,r4                   ; length + 1
        cmpi    182,r4
        bgt     tl_near                 ; 182 characters or more: clipped to 181, which ends at cell $02EF
        ldi     $52D,r0
        subr    r4,r0                   ; $52C - length: the string is centred on cell $0296
        slr     r0,1                    ; ($52C - length) >> 1
        movr    r0,r4
        movr    r2,r1
        mvii    7,r3
        jsr     r5,print_at
tl_back:
        pulr    r0
        addi16  1900,r0
        mvii    4,r1
        mvii    7,r3
        mvii    BACKTAB+$D0,r4          ; row 10, column 8: where a program that overwrites the copyright line writes it
        jsr     r5,print_num_zero
        ; everything the hand-off needs that does not depend on the press is prepared here, so that the jump to the program follows the frame's interrupt within a few hundred cycles
        ; (a program that installs its own hook must get it in before the next interrupt: the default hook's colour run in phase $90 would overwrite the title's $0B)
        ; the post-title code (header flags bit 7) is called with R5 = $1E87 (the key wait's entry) and the continue point $106C on top of the stack: a `jr r5` waits for
        ; the press, a lone pop into the program counter (or a jump to $106C) runs straight to the program start; either way the stack is balanced. Interrupts are off.
        ldi     $106C,r0
        pshr    r0
        ldi     HDR+12,r4
        mvi@    r4,r0
        andi    $80,r0
        beq     key_wait
        mvi     POSTADR,r0
        ldi     $1E87,r5
        dis
        jr      r0
key_wait:                               ; $1E87 is a jump here: wait until every button is up, then for a press; the sound tick runs each frame from here (the free-running counter)
kw1:    jsr     r5,wait_frame
        jsr     r5,snd_tick
        mvi     $01FE,r0                ; the two hand controllers' raw bytes ANDed: $FF when nothing is pressed
        mvi     $01FF,r1
        andr    r1,r0
        cmpi    $FF,r0
        bneq    kw1
kw2:    jsr     r5,wait_frame
        mvi     $01FF,r1                ; the left pad
        mvi     $01FE,r2                ; the right pad
        movr    r1,r0
        andr    r2,r0
        cmpi    $FF,r0
        bneq    pressed
        jsr     r5,snd_tick
        b       kw2
        ; The hand-off, right after the frame's interrupt. $0103 is the main loop's frame period from the press: b = the complemented left pad byte, or the right one if the left is 0;
        ; the period is 3, except b = $21: 6, $41: 5, $81: 4 (the low five bits of b must be 1 for those). The key word in R5 (its low byte is b) is what the code at $1E8A takes.
pressed:
        xori    $FF,r1
        andi    $FF,r1
        bneq    pr1
        movr    r2,r1
        xori    $FF,r1
        andi    $FF,r1
pr1:    movr    r1,r5
key_go:                                 ; $1E8A: R5 = the key word, the low byte decides; interrupts off, then the continue point is popped
        movr    r5,r1
        andi    $FF,r1
        movr    r1,r0
        andi    $1F,r0
        cmpi    1,r0
        bneq    pr3
        mvii    6,r0
        cmpi    $21,r1
        beq     pr4
        mvii    5,r0
        cmpi    $41,r1
        beq     pr4
        mvii    4,r0
        cmpi    $81,r1
        beq     pr4
pr3:    mvii    3,r0
pr4:    mvo     r0,PERIOD
        dis
        pulr    r7
handoff:                                ; $106C, the continue point: the hand-off to the program, no key wait and $0103 untouched
        jsr     r5,obj_clear            ; $17B3: the objects' process pointers
        mvii    $0B,r0                  ; the title's own colour stack 0 and border: the header's come from the hook's first pass
        mvo     r0,STIC+$28
        mvo     r0,STIC+$2C
        mvii    $90,r0
        mvo     r0,FRAMECT
        mvii    $18,r0
        mvo     r0,$0111
        mvii    $02,r0
        mvo     r0,$0114
        mvii    $FF,r0
        mvo     r0,$011D
        mvii    $19,r0
        mvo     r0,$011E
        mvii    $40,r0
        mvo     r0,$011F
        mvo     r0,$0120
        ldi     $1906,r0
        mvo     r0,CTLTAB
        b       cp_tab                  ; the process table's counters (at $11DB)
cp_x:   ldi     HDR+14,r4
        mvi@    r4,r0                   ; the colour-stack mode word, kept for the print routines' bit 0 test
        mvo     r0,CSMODE
        ldi     HDR+4,r4
        sdbd
        mvi@    r4,r0                   ; the program start: low byte then high byte; R4 = $5006 afterwards
        pshr    r0                      ; the jump goes through the stack so that R0 to R3 can hold their values
        mvii    $18,r0
        mvii    2,r1
        clrr    r2
        j       hand_t2

; one frame: the hook counts into FRMCNT while a phase code is in $0102 (the boot's own waits); every pass re-enables interrupts (the dispatcher leaves them off). Clobbers R0.
wait_frame:
        clrr    r0
        mvo     r0,FRMCNT
wf1:    eis
        mvi     FRMCNT,r0
        tstr    r0
        beq     wf1
        jr      r5

; ------------------------------------------------------------------ the Executive's own interrupt hook (the dispatcher's default, `vblank_blank` at $1126) and the sound tick
; $0102 at or above $80 is a phase code: the hook strobes the display enable, counts the frame in FRMCNT, and at phase $90 (set just before the program start) applies the header's
; border control, colour-stack mode, colour stack and border colour, then makes $0102 = 3. Below $80 it is the frame countdown: decrement; a negative result strobes and runs the sound tick,
; 3 or more only strobes, 2, 1 and 0 each do one frame third (2: motion objects 0-3 to the STIC, 1: objects 4-7, 0: the collision registers into $0107-$010E), and when $0114 equals the count it is cleared.
; The graphics-RAM upload and the animation pass run when $0114 is 0 or equals the count (gfx_pass); the sound tick runs every pass.
; R5 is kept (a program calls this from its own hook), the other registers are not.
hook_body:
        pshr    r5
        mvi     FRAMECT,r0
        movr    r0,r1
        andi16  $FF80,r1
        cmpi    $80,r1
        bneq    hk_cnt
        cmpi    $90,r0
        bneq    hk_ph
        jsr     r5,hdr_colours          ; phase $90: the header's colours first, then the display enable strobe
        mvo     r0,STIC+$20
        mvi     FRMCNT,r1
        incr    r1
        mvo     r1,FRMCNT
        mvii    3,r0
        mvo     r0,FRAMECT
        b       hk_end
hk_ph:  mvo     r0,STIC+$20             ; a phase code: the display enable strobe
        mvi     FRMCNT,r1
        incr    r1
        mvo     r1,FRMCNT
        cmpi    $80,r0
        bneq    hk_end
        mvii    $81,r0                  ; the attract path's $80 becomes $81 on the next pass and stays
        mvo     r0,FRAMECT
hk_end: clrr    r1                      ; R1 = 0 and Z set afterwards
        pulr    r5
        jr      r5
hk_cnt: decr    r0
        bmi     hk_strobe               ; the count was already 0: strobe and tick only, the cell stays 0 for the main loop to reload
        mvo     r0,FRAMECT
        cmpi    3,r0
        bge     hk_strobe               ; a new count of 3 or more: strobe and tick only, never the $0114 test
        cmpi    2,r0
        bneq    hk_n2
        clrr    r3                      ; objects 0 to 3
        jsr     r5,mob_copy
        mvii    2,r0
        b       hk_114
hk_n2:  cmpi    1,r0
        bneq    hk_n1
        mvii    4,r3                    ; objects 4 to 7
        jsr     r5,mob_copy
        mvii    1,r0
        b       hk_114
hk_n1:  mvii    STIC+$18,r4             ; the collision registers into $0107-$010E
        mvii    $0107,r5
        mvii    8,r3
        clrr    r2                      ; (R0 is 0 here: the count) R2 and R0 collect bit 8 and bit 9 of each register, the eight bits rotating in at bit 15
hk_n3:  mvi@    r4,r1
        mvo@    r1,r5
        swap    r1                      ; bit 8 and bit 9 of the register to bit 0 and 1
        rrc     r1,1
        rrc     r2,1                    ; bit 8: the background collision mask, in the high byte when the loop ends
        rrc     r1,1
        rrc     r0,1                    ; bit 9: the border collision mask
        decr    r3
        bneq    hk_n3
        swap    r2                      ; (the masks to the low bytes)
        swap    r0
        mvo     r2,$010F                ; the two masks of this pass, whole words: an object's mask bit says it touched a card or the border
        clrc                            ; (the stores are 15 cycles apart)
        mvo     r0,$0110
        clrr    r0
hk_114: mvi     $0114,r1                ; the wait value: 0, or the count at which the graphics-RAM upload and the animation pass run
        tstr    r1
        beq     hk_run
        cmpr    r0,r1
        bneq    hk_strobe
hk_run: clrr    r1
        mvo     r1,$0114
        mvo     r0,STIC+$20
        jsr     r5,gfx_pass
        b       hk_tick
hk_strobe:
        mvo     r0,STIC+$20
hk_tick:
        jsr     r5,snd_tick             ; once a hook pass
        b       hk_end

; Four motion objects from the data base ($031D + 8 per object) to the STIC: R3 = the first object (0 or 4). Clobbers R0-R5.
mob_copy:
        pshr    r5
mc1:    movr    r3,r1
        sll     r1,2
        sll     r1,1
        addi16  $031D,r1
        movr    r1,r4
        mvi@    r4,r0                   ; word 0
        mvi@    r4,r1                   ; word 1
        mvi@    r4,r2                   ; word 2
        mvi@    r4,r5                   ; word 3
        ; X: $FF when word 1 is 0 or the object is past the count, else ((w0 & $3800) >> 3) xor the high byte of word 2
        tstr    r1
        beq     mc2
        mvi     $0104,r4
        cmpr    r4,r3
        bc      mc2
        movr    r0,r1
        andi16  $3800,r1
        slr     r1,2
        slr     r1,1
        swap    r2
        andi    $FF,r2
        xorr    r2,r1
        b       mc3
mc2:    mvii    $FF,r1
mc3:    movr    r3,r4
        mvo@    r1,r4                   ; X register
        ; Y: ((((w0 >> 1) & $3E0) << 2) xor (the high byte of word 3 & $7F)
        movr    r0,r1
        slr     r1,1
        andi16  $3E0,r1
        sll     r1,2
        movr    r5,r2
        swap    r2
        andi    $7F,r2
        xorr    r2,r1
        movr    r3,r4
        addi    8,r4
        mvo@    r1,r4                   ; Y register
        ; attribute: ((((w0 & $30) xor 8) << 8) xor (w0 & 7) xor the word at (the header pointer in $02F0) + object
        mvi     CARTHDR,r4
        addr    r3,r4
        mvi@    r4,r5
        movr    r0,r1
        andi    $30,r1
        xori    8,r1
        swap    r1
        xorr    r5,r1
        andi    7,r0
        xorr    r0,r1
        movr    r3,r4
        addi    $10,r4
        mvo@    r1,r4                   ; attribute register
        clrr    r0
        movr    r3,r4
        addi    $18,r4
        mvo@    r0,r4                   ; the collision register is cleared
        incr    r3
        movr    r3,r0
        andi    3,r0
        bneq    mc1
        pulr    r5
        jr      r5

; ------------------------------------------------------------------ the hand-controller scan
; Entry $14F1 (the main loop calls it; some programs call it from their own hook): for the left pad ($01FF, index 0) and then the right pad ($01FE, index 1) the complemented byte is compared with
; the copy kept in $0123/$0124. On a change (or while a side button is held) both bytes are decoded into (side button entry 2-4, disc direction 0-15, keypad key 0-11; $FF = none) and the events go
; to the handler table at the pointer in $035D (16-bit addresses as two decles, low first; entry 0 disc, 1 keypad, 2 to 4 the buttons; a zero address is no handler) in this order: button release,
; button press (or repeat), disc release, disc press, keypad press. A handler is entered by `jr` with R0 = the argument (the direction or key, 1 on a button press, 0 on a repeat while the button stays
; down, $FFFF on a release), R1 = the controller index, R2 = its own address, R4 = $0019 (also stored in $011E), R5 = $158E, and returns by `jr r5`, which continues the scan.
; The raw encodings are the public hand-controller ones (the wiki's Hand Controller page): the complemented byte is the button bits $E0 (two of them for a side button, one for a keypad row)
; and the direction or key column in the low five bits.
ctl_scan:
        pshr    r5
        pshr    r1
        pshr    r2
        pshr    r3
        pshr    r4
        ; the attract countdown: $011D (low) and $011E (high), once a pass while neither raw pad byte is $5A; when it reaches 0 the hook countdown cell becomes $80
        ; (the hook makes it $81 and the main loop's wait never ends). (The $5A pad byte path is open.)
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
at_x:   clrr    r0
        mvo     r0,SCN_IDX
sc_read:                                ; the controller SCN_IDX: sampled once a pass: the first pass on a state only records it, the second dispatches the presses, the passes after it repeat a side button
        mvi     SCN_IDX,r1
        mvii    $01FF,r4
        subr    r1,r4
        mvi@    r4,r0
        xori    $FF,r0
        andi    $FF,r0                  ; the sample (complemented byte)
        mvii    PADOLD,r4
        addr    r1,r4
        mvi@    r4,r2                   ; the previous sample
        decr    r4
        mvo@    r0,r4                   ; keep the new one
        mvii    $011F,r4
        addr    r1,r4                   ; the latch cell: 0 the state was sampled once and not dispatched, else it was dispatched (or idle)
        mvi@    r4,r3
        decr    r4
        cmpr    r0,r2
        beq     sc_same
        movr    r2,r1                   ; the state changed: what was dispatched is released (the old state decoded), the new state is a first sample (decoded as nothing)
        tstr    r3
        bneq    sc_ch
        clrr    r1                      ; the old state was never dispatched: nothing to release
sc_ch:  clrr    r0
        mvo@    r0,r4                   ; the latch: not dispatched
        movr    r1,r2
        b       sc_pk                   ; R2 = the old state as dispatched, R0 = 0: the new state as nothing
sc_same:
        tstr    r0
        beq     sc_i2                   ; idle and no change (the scan spends 640 cycles more a controller here)
        tstr    r3
        bneq    sc_pk                   ; dispatched: a repeat pass (the old and the new state are the same: only a side button calls)
        clrr    r2                      ; the second pass on the state: it is dispatched now (nothing was dispatched before)
        mvii    2,r3
        mvo@    r3,r4
sc_pk:  movr    r0,r3
        swap    r3
        xorr    r2,r3                   ; old in the low byte, new in the high byte
        mvo     r3,SCN_PK
        clrr    r0
        mvo     r0,SCN_STG
scan_step:                              ; the next stage of this controller's events (a handler returns here through $158E)
        mvi     SCN_STG,r0
        incr    r0
        mvo     r0,SCN_STG
        cmpi    1,r0
        beq     sc_brel
        cmpi    2,r0
        beq     sc_bpress
        cmpi    3,r0
        beq     sc_drel
        cmpi    4,r0
        beq     sc_dpress
        cmpi    5,r0
        beq     sc_key
sc_nxt: mvi     SCN_IDX,r1
        incr    r1
        mvo     r1,SCN_IDX
        cmpi    2,r1
        bneq    sc_read
        pulr    r4
        pulr    r3
        pulr    r2
        pulr    r1
        pulr    r5
        jr      r5
sc_brel:                                ; the button that was down and no longer is (the decode clobbers R1: the old value waits on the stack)
        jsr     r5,sc_old
        pshr    r2
        jsr     r5,sc_new
        pulr    r1
        cmpi    $FF,r1
        beq     scan_step
        cmpr    r2,r1
        beq     scan_step
        movr    r1,r3
        clrr    r0
        decr    r0                      ; $FFFF: a release
        b       sc_callr
sc_bpress:                              ; the button that is down: a press (R0 = 1), or a repeat (R0 = 0) on every pass that finds the same state again
        jsr     r5,sc_old
        pshr    r2
        jsr     r5,sc_new
        pulr    r1
        cmpi    $FF,r2
        beq     scan_step
        movr    r2,r3
        cmpr    r1,r2
        bneq    sb_new
        clrr    r0
        b       sc_call
sb_new: mvii    1,r0
        b       sc_call
sc_drel:
        jsr     r5,sc_old
        pshr    r3
        jsr     r5,sc_new
        pulr    r1
        cmpi    $FF,r1
        beq     scan_step
        cmpr    r3,r1
        beq     scan_step
        clrr    r0
        decr    r0
        clrr    r3                      ; entry 0
        b       sc_calld
sc_dpress:
        jsr     r5,sc_old
        pshr    r3
        jsr     r5,sc_new
        pulr    r1
        cmpi    $FF,r3
        beq     scan_step
        cmpr    r1,r3
        beq     scan_step
        movr    r3,r0
        clrr    r3
        b       sc_calld
sc_key: jsr     r5,sc_old
        pshr    r4
        jsr     r5,sc_new
        pulr    r1
        cmpi    $FF,r4
        beq     scan_step
        cmpr    r1,r4
        beq     scan_step
        movr    r4,r0
        mvii    1,r3
sc_calld:                               ; a disc or keypad call returns to $10A6
        ldi     $10A6,r5
        b       sc_c2
sc_call:                                ; R3 = the entry number, R0 = the argument: find the handler and enter it (R5 = $158E; a side-button release enters with $155E)
        ldi     $158E,r5
        b       sc_c2
sc_callr:
        ldi     $155E,r5
sc_c2:  mvi     CTLTAB,r4
        addr    r3,r4
        addr    r3,r4
        sdbd
        mvi@    r4,r2
        tstr    r2
        beq     scan_step
        mvi     SCN_IDX,r1
        mvii    $19,r4
        mvo     r4,$011E
        jr      r2
sc_old: pshr    r5                      ; the old and the new byte decoded: R2 = the button entry, R3 = the disc direction, R4 = the key
        mvi     SCN_PK,r0
        andi    $FF,r0
        jsr     r5,ctl_decode
        pulr    r7
sc_new: pshr    r5
        mvi     SCN_PK,r0
        swap    r0
        andi    $FF,r0
        jsr     r5,ctl_decode
        pulr    r7

; the post-title code returns here (R5 = $1E87): the key wait. The key word it hands on is in R5 at $1E8A (three words on: a post-title code that adds 3 to R5 lands there).
        org     $1E87
        j       key_wait
        org     $1E8A
        j       key_go

        org     $14F4                   ; (free words after the scan's entry: a branch reaches only 1023 words)
tl_near:
        mvii    $23B,r4                 ; the first 181 characters of a longer title go to cells $023B to $02EF
        j       tl_long
        org     $1EB5                   ; (free words before the cheer script; $1EB4 itself stays empty)
tl_long:                                ; white on black: the card is (character - 32) x 8 + 7 (the characters are plain ASCII)
        mvii    181,r5
tc1:    mvi@    r2,r0
        sll     r0,2
        sll     r0,1
        subi    249,r0
        mvo@    r0,r4
        decr    r5
        bneq    tc1
        j       tl_back
        if      * > $1EC4
        fatal   "tl_long overruns the next block at $1EC4"
        endif

; ------------------------------------------------------------------ arithmetic and random
        org     $1668
sign_extend:                            ; the low byte of R0 sign-extended to the full word
        pad     18                      ; pads the path to 78 cycles: this, the jump (13) and the body
        j       sx_body
        org     $16B7                   ; (free words after the record loader's entries)
sx_body:
        andi    $FF,r0
        xori    $80,r0
        subi    $80,r0
        jr      r5

        org     $167D
rand_bits:
        j       rand_body
; (rand_body, its loop and its end are in exec_objects.s, after the bit helpers)

        org     $169E
random:
        j       random_body
        org     $17D5
random_body:                            ; R0 = a limit: R0 = a value from 0 to R0 - 1: a limit of 0 gives 0 and leaves the generator alone; otherwise as many bits as the limit has, redrawn while not below it
                                        ; R1, R2, R3 and R4 kept (R1 and R2 by the generator's body, which each draw calls past its zero test, rb0). Cycles (85 + 21 n + d (137 + 122 n)
                                        ; for an n-bit limit and d draws): the bit-length loop is three words a bit (21 cycles)
        pshr    r3
        pshr    r4
        pshr    r5
        tstr    r0
        beq     rn4
        movr    r0,r3                   ; the limit
        nop                             ; (the cycles of the copy the bit count no longer needs)
        clrr    r4
rn1:    incr    r4                      ; r4 = the bit length of the limit (R0 shifts down to 0)
        slr     r0,1
        bneq    rn1
rn2:    movr    r4,r0
        jsr     r5,rb0
        cmpr    r3,r0
        bge     rn2
rn4:    pulr    r5
        pulr    r4
        pulr    r3
        jr      r5

        org     $1903                   ; (a gap of 13 free words)
hand_tail:                              ; the end of the hand-off: the teardown runs on with interrupts off for about HAND_SPIN x 21 cycles more: the frame's vertical-blank interrupt is never taken
        mvii    HAND_SPIN,r3            ; and the program starts later in a display-off frame; R3 ends 0
hs1:    decr    r3
        nop
        bneq    hs1
        j       hand_end
        org     $1DEA                   ; (14 free words between square and divide)
hand_end:
        ldi     $108B,r5
        addi    4,r5                    ; the last flag-setting instruction: R5 = $108F, positive, non-zero, no carry, so S Z O C all clear
        dis                             ; interrupts off: the program's own `eis` turns them on once its hook is in place
        pulr    r7


; ------------------------------------------------------------------ the process counters' suspend and resume
; A cartridge calls `jsr r5,$1838` (suspend) or `jsr r5,$1844` (resume) with R1 = a pointer into its own process table (an entry's address). The entry's counter (two decles at PROC + 2 i, i the entry's index from
; the header's table, four decles an entry) gets bit 15 set or cleared; the scheduler skips a counter with bit 15 set. R1 is kept, R0 and R5 are lost, the flags change, R2 to R4 are kept.
        org     $179C
pc_cell:                                ; R1 = an entry pointer: R2 = the counter's high decle address; R0 = the table base; R5 is the link
        ldi     HDR+2,r4
        sdbd
        mvi@    r4,r0
        movr    r1,r2
        subr    r0,r2
        slr     r2,2                    ; the entry's index
        sll     r2,1
        addi    PROC+1,r2
        jr      r5
pc_hi:  jsr     r5,pc_cell              ; R3 = the bit to put at bit 7 of the high decle ($80 suspends, 0 resumes)
        b       pc_hi2                  ; (the rest sits in two free pieces: $17AE is an entry of its own)
        org     $17AE
obj_zero2:                              ; R1 = a pointer; a zero decle at R1 + 1; R0 = 0 and R1 kept on return
        clrr    r0
        incr    r1
        mvo@    r0,r1
        decr    r1
        jr      r5
        org     $17B8
pc_suspend:
        pshr    r5
        pshr    r2
        pshr    r3
        pshr    r4
        mvii    $80,r3
        b       pc_hi
        org     $1583
pc_resume:
        pshr    r5
        pshr    r2
        pshr    r3
        pshr    r4
        clrr    r3
        b       pc_hi
pc_end: pulr    r4
        pulr    r3
        pulr    r2
        pulr    r7

        org     $1790
key_tab:                                ; by row (the low column bit 1, 2, 4, 8) then column (the row bit $80, $40, $20)
        word    1,2,3,4,5,6,7,8,9,10,0,11
        org     $1B9A
disc_tab:                               ; the five low bits of a complemented byte to the direction number (0 east, counter-clockwise in steps of 22.5 degrees); $FF = not a pattern of the disc
        word    255,12,0,13,4,255,1,255,8,9,255,255,5,255,255,255
        word    255,11,15,14,3,255,2,255,7,10,255,255,6,255,255,255

        org     $1DDB
square:                                 ; R2 = R0 squared: R0 copied to R1, then multiply
        movr    r0,r1
multiply:                               ; R2 = R0 x R1, the low 16 bits (the same bits signed or unsigned); R0 is shifted and R1 run down to zero, R3 is kept
                                        ; cycles: the loop runs once for each significant bit of R1, so the cost follows the bit length of R1 (about 40 a bit)
        clrr    r2
        tstr    r1
        beq     mu3
mu1:    clrc
        rrc     r1,1
        bnc     mu2
        addr    r0,r2
mu2:    sll     r0,1
        tstr    r1
        bneq    mu1
mu3:    jr      r5

        org     $1DF8
divide:                                 ; R0 = the quotient, R1 = the remainder of the magnitude of (R1 + half of R2, arithmetic shift) over the magnitude of R2; the sign is the operands'; R2 = 0 gives R0 = 0, R1 kept
                                        ; R3 and R4 kept. The divisor is shifted left until its top bit is set (k = 16 minus its bit length steps), then k + 1 trial subtractions run, so the cost falls about
                                        ; 63 cycles for each bit of divisor length
        tstr    r2
        bneq    dvA                     ; (the saves of R3, R2 and R4 sit in a free piece: R2 is kept; the jump out of the tail below costs what the jump here saved)
        clrr    r0
        jr      r5
dv1c:   movr    r2,r3
        sar     r3,1
        addr    r3,r1                   ; the sum as a signed word (it wraps)
        movr    r1,r4
        xorr    r2,r4                   ; the quotient's sign: bit 15 of the sum xor R2
        clrr    r0                      ; the quotient
        clrr    r3                      ; k
        tstr    r1
        bpl     dv2
        negr    r1
dv2:    tstr    r2
        bpl     dv3
        negr    r2
dv3:    bmi     dv5                     ; the flags are the divisor's: already normalized
dv4:    incr    r3
        sll     r2,1
        bpl     dv4
dv5:    sll     r0,1
        cmpr    r2,r1
        bnc     dv6
        subr    r2,r1
        incr    r0
dv6:    slr     r2,1
        decr    r3
        bpl     dv5
        tstr    r4
        bpl     dv7
        negr    r0
dv7:    b       dvC                     ; (the last two words sit in the free block after the extra pieces, so that $1E23 is free)

        org     $1E81
dvA:    pshr    r3
        pshr    r2
        pshr    r4
        b       dv1c
        org     $1E23
        b       isq
        org     $1EB2
dvB:    pulr    r2
        pulr    r3
        jr      r5

; ------------------------------------------------------------------ memory
; Every routine that starts with `pshr r5` is also entered at its second word: the caller's own link word is then already on the stack and the routine ends by popping it.
        org     $1730
copy:                                   ; (not pinned) R0 words from the address in R4 to the address in R1
        pshr    r5
        j       copy_body               ; the second word, $1731, is the entry of a jump that has pushed its own link
        org     $1738
clear_mem:                              ; R0 words from R4 set to zero (a count of 0 is 65536); R0, R1, R2 kept, R4 = the address after the block, R5 = 0 afterwards
        pshr    r5
        pshr    r0                      ; $1739 is the second entry
        clrr    r5
cm1:    mvo@    r5,r4
        decr    r0
        bneq    cm1
        pulr    r0
        pulr    r7
        if      * <> $1741
        fatal   "clear_mem must end at $1740"
        endif
fill_mem:                               ; R0 words from R4 set to R1 (a count of 0 is 65536)
        pshr    r5
        j       fill_body               ; ($1742 is the entry of a jump that has pushed its own link; the entry at $1745 follows)

        org     $18B0
fill_body:
        movr    r0,r5                   ; the count runs in R5: R0 is kept
        pad     10                      ; fill_mem is meant to cost 22 cycles more: this and the two moves
fill_lp:
        mvo@    r1,r4
        decr    r5
        bneq    fill_lp
        movr    r1,r5                   ; R5 = the fill value
        pulr    r7
copy_body:
        pshr    r2
        movr    r1,r5                   ; the destination runs in R5 (it counts up with the store): 32 cycles a word
cb1:    mvi@    r4,r2
        mvo@    r2,r5
        decr    r0
        bneq    cb1
        movr    r2,r1                   ; R1 = the last word moved, R5 = the destination's end
        pulr    r2
        tstr    r0                      ; Z set, C clear on return (SW $4040)
        pulr    r7

        org     $1777
addr_to_xy:                             ; R1 = the address of four words: R2 = the high byte of the third, R3 = the high byte of the fourth; R1 is kept, R5 = R1 + 4 (the return is through the stack)
        pshr    r5
        movr    r1,r5
        addi    2,r5
        mvi@    r5,r2
        mvi@    r5,r3
        swap    r2
        swap    r3
        andi    $FF,r2
        andi    $FF,r3
        pulr    r7

        org     $17C1
push_r1_r4:                             ; R1 to R4 and then $17D0 pushed, the link a sixth word that the return pops; R0 to R4 kept, R5 = the stack pointer before + 4, C = 1. The caller's next `pulr r7` pulls them all back (R4 to R1) and returns to the caller's caller
        pshr    r1
        pshr    r2
        pshr    r3
        pshr    r4
        ldi     $17D0,r4                ; R4 is scratch here: its own saved copy comes back below
        pshr    r4
        pshr    r5
        movr    r6,r5
        subi    3,r5                    ; no borrow: C = 1
        mvi@    r5,r4                   ; R4 from its saved word; R5 = the stack pointer before + 4
        pulr    r7                      ; the link (513 cycles, the 0.1.7 body less the jump to a shared tail)
        org     $17D0
        pulr    r4
        pulr    r3
        pulr    r2
        pulr    r1
        pulr    r7

; ------------------------------------------------------------------ print
; A character decle: its low seven bits minus 32, shifted left 3, exclusive-or the attribute word R3 (all 16 bits); the string ends on a decle whose low seven bits are 0.
; Bit 15 of R3 is forced first (print_at sets it, print_inline clears it); with the colour-stack mode word's bit 0 clear (`$0105`), bit 13 of R3 is cleared after each cell, so only the first has it.
; The core: R5 = the string, R3 = the attribute, R4 = the destination (advanced a cell a character); R2 is clobbered; afterwards R5 = the word after the terminator and R0 = 0.
; Both entries share the one loop below (bit 15 of R3 tells them apart at the end: print_at set it, print_inline cleared it).
        org     $1867
print_at:                               ; the string at R1 (kept), attribute R3, destination R4: R5 = the word after the terminator; returns to the caller's own link
        j       print_at_body
        org     $187B
print_inline:                           ; the string follows the call: returns to the word after the terminator
        j       print_inline_body
        org     $1871
fill_inline:                            ; R0 cells from R4 filled with R3 (the $1853 fill)
        j       fi_body
pn_f0:  pulr    r2                      ; print_num's no-digits exit, out of its full slot
        j       pn_fin
        if      * > $1878
        fatal   "fill_inline overruns the cheer dispatch's jump at $1878"
        endif
        org     $1890
        org     $1500
print_at_body:
        pshr    r5
        pshr    r2
        movr    r1,r5
pat_c:  sll     r3,1                    ; bit 15 of the attribute set
        setc
        rrc     r3,1
        b       pr_core
print_inline_body:
        pshr    r2
        sll     r3,1                    ; bit 15 of the attribute cleared
        slr     r3,1
pr_core:
        mvi     CSMODE,r2
        andi    1,r2
pr_lp:  mvi@    r5,r0
        andi    $7F,r0
        beq     pr_done
        pad     12                      ; pads each character to 111 cycles
        subi    32,r0
        sll     r0,2
        sll     r0,1
        xorr    r3,r0
        mvo@    r0,r4
        tstr    r2
        bneq    pr_lp
        andi16  $DFFF,r3
        b       pr_lp
pr_done:
        pulr    r2
        tstr    r3                      ; bit 15 set: the print_at entry, which pops its caller's link into the PC
        bmi     pr_at
        jr      r5
pr_at:  pulr    r7

; R0 printed as R1 digits at R4 (attribute R3): R0 is signed, a negative one prints a minus cell ($68 xor R3) first and takes one digit off R1. The digits come high first, each the quotient of what is left
; of R0 by the divisor of its position, the divisors being the table pow_tab: 1, 10, 100, 1000 for the positions 1 to 4 and, for the positions 5 to 8, the four words read past the table
; (a digit is not limited to 0-9: the leftmost takes what is left whole). Zero padded, or (print_num_space) leading zeros are blank cells (a blank cell is R3 alone; the last digit always
; prints). Afterwards R1, R3 and R4 are as they were, R0 = R2 = 0, Z set.
        org     $1591
pnz_body:
        pshr    r2                      ; the caller's R2 comes back at the end
        clrr    r2
        b       pn_core
pns_body:
        pshr    r2
        mvii    1,r2
pn_core:                                ; R2 = 1 for blank leading zeros
        pshr    r5
        pshr    r1
        pshr    r4
        pshr    r2
        tstr    r0
        bpl     pn_pos
        negr    r0
        mvii    $68,r2
        xorr    r3,r2
        mvo@    r2,r4
        decr    r1
pn_pos: tstr    r1
        ble     pn_f0                   ; no digits, or a negative count
        cmpi    8,r1
        ble     pn_ok
        mvii    8,r1
pn_ok:  pulr    r2
        swap    r2
        sll     r2,1                    ; the blank flag in bit 9 of R1, "a digit has been printed" will be bit 8
        addr    r2,r1
pn_lp:  pad     20                      ; pads each digit by about 20 cycles
        movr    r1,r5
        andi    $FF,r5
        addi16  pow_tab-1,r5
        mvi@    r5,r2                   ; the divisor of this position
        clrr    r5                      ; the digit
pn_q:   cmpr    r2,r0
        bnc     pn_qd
        subr    r2,r0
        incr    r5
        b       pn_q
pn_qd:  tstr    r5
        bneq    pn_dg
        movr    r1,r2
        andi16  $300,r2
        cmpi    $200,r2                 ; blanks are still being written and no digit yet
        bneq    pn_dg
        movr    r1,r2
        andi    $FF,r2
        cmpi    1,r2
        beq     pn_dg                   ; the last digit always prints
        tstr    r1
        bmi     pn_ad                   ; the dropped mode (bit 15 of R1): no cell for a leading zero
        mvo@    r3,r4                   ; a blank
        b       pn_ad
pn_dg:  movr    r1,r2
        andi    $100,r2
        bneq    pn_d2
        addi    $100,r1
pn_d2:  movr    r5,r2
        addi    16,r2                   ; the digit's card
        sll     r2,2
        sll     r2,1
        xorr    r3,r2
        mvo@    r2,r4
pn_ad:  decr    r1
        movr    r1,r2
        andi    $FF,r2
        bneq    pn_lp
pn_fin: pulr    r4
        pulr    r1
        pulr    r5
        pulr    r2
        clrr    r0
        jr      r5
        if      * > $15FB
        fatal   "print_num overruns its slot"
        endif
        org     $1112                   ; in a hole: the digit loop's padding took the words after it
pow_tab:
        word    1,10,100,1000,629,624,136,4
        if      * > $1126
        fatal   "pow_tab overruns the hook"
        endif

        org     $189E
print_num_left:                         ; R0 = the number, R1 = the cells filled with R3
        j       num_left
        if      * > $18A2
        fatal   "print_num_left overruns the words after it"
        endif
        org     $18AD
print_num_zero:
        j       pnz_body
        org     $18C5
print_num_space:
        j       pns_body
        org     $1910
read_number:                            ; entered by `jsr r4,read_number` with the controller table inline after the call
        j       rn_body


        include "exec_sound.s"

; ------------------------------------------------------------------ the boot animation's data, generated by intv/gen_boot.py into boot_data.inc at every build
; The player (the stream and its tables
; the lower card << 2)
; the next frame (a wait)
; R4 the stream, R2 the previous element's cell
        org     $1C00
play:   ldi     br_frames,r4
        mvii    $3FF,r2                 ; above every cell: the first element starts a frame
pl_e:   mvi@    r4,r1
        movr    r1,r0
        slr     r0,2
        slr     r0,2
        slr     r0,1                    ; the kind
        cmpi    BR_PAIRS,r0
        bge     pl_s
        pshr    r0
        movr    r1,r0
        slr     r0,2
        slr     r0,1
        andi    3,r0                    ; the row
        addi16  br_rows,r0
        movr    r0,r5
        mvi@    r5,r0
        andi    7,r1
        addr    r1,r0                   ; the upper cell's address
        movr    r0,r3
        cmpr    r0,r2
        blt     pl_sm                   ; above the previous cell: the same frame
        jsr     r5,wait_frame
pl_sm:  movr    r3,r2
        pulr    r1
        sll     r1,1
        addi16  br_pairs,r1
        mvi@    r1,r0
        incr    r1
        mvi@    r1,r1
        sll     r0,1
        addi    4+BR_MARK_COLOUR,r0     ; the BACKTAB word: card << 3, the foreground colour 4 + the mark's palette index
        mvo@    r0,r3
        sll     r1,1
        addi    4+BR_MARK_COLOUR,r1
        addi    20,r3
        mvo@    r1,r3
        b       pl_e
pl_s:   cmpi    BR_PAIRS+2,r0
        beq     pl_dn
        andi    $1F,r1
        cmpi    BR_PAIRS,r0
        bneq    pl_r
pl_k:   jsr     r5,wait_frame           ; a skip
        decr    r1
        bneq    pl_k
pl_x:   mvii    $3FF,r2                 ; the next element starts a frame
        b       pl_e
pl_r:   jsr     r5,wait_frame           ; the wordmark: the same cards, the next colour
        addi    4+BR_WORD_CARD*8,r1
        mvii    BACKTAB+BR_WORD_CELL,r2
        mvii    BR_WORD_N,r3
pl_l:   mvo@    r1,r2
        incr    r2
        addi    8,r1
        decr    r3
        bneq    pl_l
        b       pl_x
pl_dn:  pshr    r0                      ; 26 cycles (9 + 11 + 6)
        pulr    r0
        nop
        j       anh
        include "boot_data.inc"
play_end:
; The effects' extra pieces, in the words after the data.
fx_lw:  mvi@    r4,r2                   ; $3FD, the count, an image word: $0159 falls with this image's tick, the loop goes back `count` words (the script's count includes the 3 words of the loop itself)
        mvi@    r4,r1
        mvi     $0159,r0
        decr    r0
        mvo     r0,$0159
        beq     fx_lw1
        subr    r2,r4
fx_lw1: mvo     r4,SOUNDP
        b       fx_img1
fx_mix: mvii    $38,r0                  ; an image's first write also sets the mixer, which stayed 0 from the call
        mvo     r0,PSG+8
        mvii    1,r0
        mvo     r0,PSG+9
fx_t:   mvi     SNDRELD,r1              ; R2 = the ticks: the next step is read after R2 x SNDRELD sound ticks
        tstr    r1
        bneq    fx_t2
        incr    r1
fx_t2:  clrr    r0
fx_m:   addr    r2,r0
        decr    r1
        bneq    fx_m
        mvo     r0,SNDCNT
        pulr    r7
fxs_av: mvo     r0,PSG+11               ; the cheer sweep A's volumes: R0 = volume 11, volume 12 is 2 more
        addi    2,r0
        mvo     r0,PSG+12
        b       fxs_e
; $1871 (the entry is a jump at $1871)
fi_body:                                ; $1871: R0 cells from R4 filled with R3, then the inline string: no bit 15 forced (R3 comes back with it cleared)
        pshr    r5                      ; the string's address
        sll     r3,1
        slr     r3,1                    ; bit 15 of the attribute cleared: the cells never have it
        jsr     r5,fill_entry
        pulr    r5
        j       print_inline_body
num_left:
        pshr    r5
        pshr    r3
        pshr    r0
        movr    r1,r0
        jsr     r5,fill_entry           ; R1 cells from R4 get R3
        pulr    r0
        sll     r3,1
        setc
        rrc     r3,1                    ; bit 15 set: the digit cells show it
        pshr    r2
        mvii    $41,r2                  ; print_num's blank mode (bit 0) and the dropped mode (bit 6
        jsr     r5,pn_core
        pulr    r3
        pulr    r7

        include "exec_objects.s"

        org     $1FDC
; The header's border control, colour-stack mode, colour stack and border colour into the STIC; must run in the vertical blank. Called by the default hook's first pass and by the hand-off
; (a program with its own hook never runs the default one). Clobbers R0, R1, R4; R5 kept.
hdr_colours:
        pshr    r5
        ldi     HDR+13,r4               ; the first run after the program start: the header's colours
        mvi@    r4,r0
        mvo     r0,STIC+$32             ; border control
        mvi     STIC+$21,r1             ; a read selects colour-stack mode
        mvi@    r4,r0                   ; the colour-stack mode word
        andi    1,r0
        beq     hk_c1
        mvo     r1,STIC+$21             ; a write selects foreground/background mode
hk_c1:  mvii    $28,r5                  ; (only R4 and R5 advance after a use)
        mvii    4,r1
hk_cl:  mvi@    r4,r0
        mvo@    r0,r5
        decr    r1
        bneq    hk_cl
        mvi@    r4,r0                   ; the border colour: kept at $0106 (an 8-bit cell), then read back into the STIC, written twice
        mvo     r0,$0106
        mvi     $0106,r0
        mvo     r0,STIC+$2C
        mvo     r0,STIC+$2C
        pulr    r7
hdr_end:
        if      * > $2000
        fatal   "hdr_colours overruns the image"
        endif


; ------------------------------------------------------------------ the process counter's restart ($181E) and the fill with the colour-stack rule ($1853)
; Both are placed in the free words that are left, a few at a time, each piece ending in a branch to the next.
; $181E, R1 = an entry pointer: the counter becomes the entry's second 16-bit word (the period) with bit 15 cleared. R1 is kept; R0, R2 to R5 are not.
        org     $175A
pc_restart:
        pshr    r5
        jsr     r5,pc_cell              ; R2 = the counter's high decle address
        b       pc_r2
        org     $1752
pc_r2:  movr    r1,r4
        addi    2,r4                    ; the period: the entry's decles 3 and 4
        b       pc_r3
        org     $14F9
pc_r3:  mvi@    r4,r0                   ; low
        mvi@    r4,r3                   ; high
        andi    $7F,r3                  ; bit 15 cleared
        mvo@    r3,r2
        b       pc_r4
        org     $1763
pc_r4:  decr    r2
        mvo@    r0,r2
        pulr    r7
; ------------------------------------------------------------------ p
        org     $10F3
sk_st:  mvi     SNDTYPE,r1              ; a stopped type-12 effect (the end flag $FF set at the script's end): the next tick clears it
        cmpi    12,r1
        bneq    sk_st1
        clrr    r1
        mvo     r1,SNDRUN
        mvo     r1,$0146
        mvo     r1,SNDTYPE
sk_st1: jr      r5
tune_common:                            ; R0 = the sound type: the tune entries' common tail
        mvo     r5,SOUNDP
tune_c2:                                ; (the noise start has stored the stream pointer itself)
        mvo     r0,SNDTYPE
        mvii    2,r0
        mvo     r0,SNDCNT
        clrr    r0
        mvo     r0,SNDRUN               ; run
        jsr     r5,psg_silence
        pulr    r7
        if      * > $1112
        fatal   "the tick's stop piece and tune_common overrun the words the setup freed"
        endif
        org     $190C
sk_hop: j       sk_st
        org     $1B53
sch_back:                               ; the callback's return ($17FA): the walk of the list goes on
        pulr    r2                      ; the next counter's address
        pulr    r1                      ; the next entry
        j       sch_lp
        org     $16AC
pc_hi2: mvi@    r2,r0                   ; the first piece of the counter's high decle update
        andi    $7F,r0
        xorr    r3,r0
        b       pc_hi3
        org     $1541
pc_hi3: mvo@    r0,r2
        b       pc_end
; ------------------------------------------------------------------ $17AE, $1831 and $1A62: pieces in the words that the shared print loop freed and in small gaps
        org     $152B
snd_ptr:                                ; R5 = the stream (the call's link): its low byte at $0143, its high byte at $0144; R1 = entry 0 of the process table, on to the counter set with R0
        mvo     r5,$0143
        movr    r5,r2
        swap    r2
        mvo     r2,$0144
        ldi     HDR+2,r4
        sdbd
        mvi@    r4,r1
        b       pc_set
pc_set2:                                ; (the counter set's second half: R2 = the high decle address, the stack holds R0 and the link)
        pulr    r0
        decr    r2
        movr    r2,r5                   ; R5 = the cell address
        mvo@    r0,r2                   ; the low byte
        incr    r2
        swap    r0
        mvo@    r0,r2                   ; the high byte; R0 stays swapped
        pulr    r7
        if      * > $1541
        fatal   "the counter set overruns pc_hi3 at $1541"
        endif
        org     $1B17
sn_no2: ldi     $1BC2,r4                ; rejected: R0 to R3 kept, R4 = $1BC2, R5 after the inline word
        pulr    r7
        org     $1734
sn_h:   pshr    r5                      ; the noise start's continuation (its link is the word after the call) goes under the tune start's return
        j       tune_c2
        org     $1BF9
ao_adv2:
        incr    r0
        movr    r0,r2
        andi    15,r2
        cmpr    r5,r2
        b       ao_adv3
        org     $18A2
ao_adv3:
        bneq    ao_st
        b       ao_s2
