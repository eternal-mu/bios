; SPDX-License-Identifier: MPL-2.0
; hook-*: the interrupt path. A header cartridge installs a hook at $0100/$0101 and enables interrupts. On every entry the hook counts, records the
; stack pointer, and on the first entry the registers the dispatcher handed it (R5 should be the Executive's return path); after 8 entries it sets stage 3. Variants by -D HOOKV=<n>:
;   0  return through R5 (the documented way)
;   1  return by jumping to $1014 itself (the same restore, not through R5)
;   2  never return: reset the stack, re-enable interrupts and park (the dispatcher's frame is abandoned)
; The direct-restore variant (the hook popping the dispatcher's saved registers itself) needs the dispatcher's stack layout, which is not documented, so it is not built here.
; R_HOOK block: +0 entries, +1 SP at the first entry, +2..+7 R0..R5 at the first entry, +8 SP at the program start, +9 SP at the latest entry.
        cpu     CP-1600
        include "layout.inc"
        include "common.inc"
HDR_FLAGS equ   $0340
        include "header.inc"
        org     CODE
START:  movr    r6,r3                   ; the stack pointer the Executive left at the program start
        ldi     SP_BASE,r6
        setw    R_STAGE,1
        setw    R_TICKS,0
        setw    R_ID,3
        setw    R_HOOK,0
        ldi     R_HOOK+8,r4
        mvo@    r3,r4
        setw    $0100,HOOK&$FF
        setw    $0101,HOOK>>8
        eis
park:   b       park
HOOK:   pshr    r0
        pshr    r1
        pshr    r2
        pshr    r3
        pshr    r4
        pshr    r5
        movr    r6,r4
        subi    6,r4                    ; r4 -> the six saved words; its value is the stack pointer at hook entry (before our pushes)
        movr    r4,r3
        ldi     R_HOOK,r5
        mvi@    r5,r0                   ; r0 = entries so far; r5 -> R_HOOK+1
        tstr    r0
        bneq    later
        mvo@    r3,r5                   ; the stack pointer at the first entry
        mvii    6,r1
$$cp:   mvi@    r4,r0
        mvo@    r0,r5
        decr    r1
        bneq    $$cp
later:  ldi     R_HOOK+9,r5
        mvo@    r3,r5                   ; the latest stack pointer
        ldi     R_HOOK,r4
        mvi@    r4,r0
        incr    r0
        decr    r4
        mvo@    r0,r4                   ; entries + 1
        ldi     R_TICKS,r4
        mvi@    r4,r1
        incr    r1
        decr    r4
        mvo@    r1,r4
        cmpi    8,r0
        bneq    count_on
        setw    R_STAGE,3
count_on:
        pulr    r5
        pulr    r4
        pulr    r3
        pulr    r2
        pulr    r1
        pulr    r0
        if      HOOKV=0
        jr      r5
        endif
        if      HOOKV=1
        j       $1014
        endif
        if      HOOKV=2
        ldi     SP_BASE,r6
        eis
        j       park
        endif
        end
