; SPDX-License-Identifier: MPL-2.0
; calltest: one case per cartridge build, patched by tools/intvcase. A header cartridge: the Executive prints its title, then enters START.
; START sets stage 1, installs a frame-counting interrupt hook, copies the case's RAM presets into place, snapshots the RAM windows (SNAP_B), loads R0..R4, the status flags and the interrupt state from the case block,
; sets stage 2 and calls (or jumps to) one Executive address through the patched stub. When the routine returns (through R5: the stub's NOP area runs on to `j RETURNED`),
; RETURNED stores R0..R5, the status word and the stack pointer to the result block, the stack's first words, a second snapshot of the RAM windows (SNAP_A), sets stage 3 and parks WITHOUT
; touching the interrupt-enable state, so the hook's tick count over the following frames shows whether the routine left interrupts on.
; The cart reads nothing of the Executive and holds none of its code. Result block, case block and stub: layout.inc.
        cpu     CP-1600
        include "layout.inc"
        include "common.inc"
HDR_FLAGS equ   $0340                   ; skip the ECS title screen, no code after the title, Intellivision II bit set, no key clicks
        include "header.inc"
        org     CODE
START:  ldi     SP_BASE,r6
        setw    R_STAGE,1
        setw    R_TICKS,0
        setw    R_ID,1
        setw    $0100,HOOK&$FF
        setw    $0101,HOOK>>8
        ; RAM presets: the stream after CASE_NPRE
        ldi     CASE_NPRE,r4
        mvi@    r4,r1                   ; r1 = the number of presets
        tstr    r1
        beq     presets_done
preset: sdbd
        mvi@    r4,r2                   ; the destination: low byte, high byte
        mvi@    r4,r3                   ; the word count (1..255)
        movr    r2,r5
$$cp:   sdbd
        mvi@    r4,r0
        mvo@    r0,r5
        decr    r3
        bneq    $$cp
        decr    r1
        bneq    preset
presets_done:
        snapshot SNAP_B                 ; the RAM windows just before the call: the host compares what the call changed, not the Executive's own leftovers
        ; interrupt state
        ldi     CASE_EI,r4
        mvi@    r4,r0
        tstr    r0
        beq     ints_off
        eis
        b       ints_set
ints_off:
        dis
ints_set:
        setw    R_STAGE,2
        ldi     CASE_KIND,r4
        mvi@    r4,r0
        subi    2,r0
        bneq    nopush
        ldi     RETURNED,r0             ; kind 2: the routine ends by popping its return address
        pshr    r0
nopush:
        ; status flags (S Z O C in bits 7..4 of the stored word), then the registers
        ldi     CASE_FLAGS,r4
        mvi@    r4,r0
        rswd    r0
        ldi     CASE_REGS,r5
        sdbd
        mvi@    r5,r0
        sdbd
        mvi@    r5,r1
        sdbd
        mvi@    r5,r2
        sdbd
        mvi@    r5,r3
        sdbd
        mvi@    r5,r4
        ldi     RETURNED,r5             ; a jump case returns here through R5; a call overwrites it
        j       STUB
HOOK:   ldi     R_TICKS,r4
        mvi@    r4,r0
        incr    r0
        decr    r4
        mvo@    r0,r4
        jr      r5
        org     RETURNED
returned:
        pshr    r0
        pshr    r1
        pshr    r2
        pshr    r3
        pshr    r4
        pshr    r5
        gswd    r0
        pshr    r0
        movr    r6,r4
        subi    7,r4                    ; r4 -> the seven saved words
        movr    r4,r3                   ; r3 = the stack pointer the routine left
        ldi     R_AFTER,r5
        mvii    7,r1
$$cp:   mvi@    r4,r0
        mvo@    r0,r5
        decr    r1
        bneq    $$cp
        mvo@    r3,r5                   ; the eighth word: the stack pointer
        ldi     SP_BASE,r6
        copyw   SP_BASE,R_STACK,R_STACK_LEN
        snapshot SNAP_A
        setw    R_STAGE,3
park:   b       park
        org     STUB
        jsr     r5,0                    ; patched: the routine's address (a jump case: `j`)
        rept    STUB_INLINE_LEN
        nop
        endm
        j       RETURNED
        end
