; SPDX-License-Identifier: MPL-2.0
; gromtest: copies the graphics ROM ($3000-$37FF, 2048 bytes) into RAM, one byte per word at GROM_BUF, 16 words per frame from the interrupt hook (the graphics ROM is visible to the
; CPU only in vertical blank, which is when the hook runs). The host reads GROM_BUF.
; Stage 3 when all 2048 words are copied (128 frames). R_HOOK holds the copy index.
        cpu     CP-1600
        include "layout.inc"
        include "common.inc"
HDR_FLAGS equ   $0340
        include "header.inc"
        org     CODE
START:  ldi     SP_BASE,r6
        setw    R_STAGE,1
        setw    R_TICKS,0
        setw    R_ID,4
        setw    R_HOOK,0
        setw    $0100,HOOK&$FF
        setw    $0101,HOOK>>8
        eis
park:   b       park
HOOK:   movr    r5,r3                   ; the return path (the dispatcher saved the rest)
        ldi     R_HOOK,r4
        mvi@    r4,r2                   ; r2 = the index
        ldi     2048,r1
        cmpr    r1,r2
        beq     done
        ldi     GROM_BASE,r4
        addr    r2,r4
        ldi     GROM_BUF,r5
        addr    r2,r5
        mvii    16,r1
$$cp:   mvi@    r4,r0
        mvo@    r0,r5
        decr    r1
        bneq    $$cp
        addi    16,r2
        ldi     R_HOOK,r4
        mvo@    r2,r4
        ldi     2048,r1
        cmpr    r1,r2
        bneq    done
        setw    R_STAGE,3
done:   ldi     R_TICKS,r4
        mvi@    r4,r0
        incr    r0
        decr    r4
        mvo@    r0,r4
        movr    r3,r5
        jr      r5
        end
