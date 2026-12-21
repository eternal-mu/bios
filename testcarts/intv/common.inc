; SPDX-License-Identifier: MPL-2.0
; Macros shared by the Intellivision test carts (Macroassembler AS, CP-1600, -relaxed).
; Every ROM word must stay a 10-bit decle: a 16-bit constant is loaded with `ldi` (SDBD splits it into two decles), a RAM cell is reached through a pointer register
; (the direct forms of mvi and mvo only reach $0000-$03FF).

ldi     macro   value,reg
        sdbd
        mvii    value,reg
        endm

; two ROM decles holding the low byte then the high byte of a 16-bit value (the form a header pointer takes)
bidecle macro   value
        word    (value)&$FF, ((value)>>8)&$FF
        endm

; copy n words from [src] to [dst]: R4 and R5 walk, R1 counts, R0 is the data register. `$$lp` is asl's macro-local label.
copyw   macro   src,dst,n
        ldi     src,r4
        ldi     dst,r5
        ldi     n,r1
$$lp:   mvi@    r4,r0
        mvo@    r0,r5
        decr    r1
        bneq    $$lp
        endm

; store the constant `value` in the word at [addr] (R4 is the pointer, R0 the data register)
setw    macro   addr,value
        ldi     addr,r4
        ldi     value,r0
        mvo@    r0,r4
        endm

; The snapshot: SP at entry, R0..R5, the status word, then RAM $0100-$01EF and $0200-$035F, written to `dst` onward. Every register comes back as it was
; except the status flags (R5 is the Executive's return address in the post-title code).
snapshot macro  dst
        pshr    r0
        pshr    r1
        pshr    r2
        pshr    r3
        pshr    r4
        pshr    r5
        gswd    r0
        pshr    r0
        movr    r6,r4
        subi    7,r4                    ; r4 -> the seven saved words; also the stack pointer at entry
        ldi     dst,r5
        mvo@    r4,r5                   ; word 0: the stack pointer at entry
        mvii    7,r1
$$cpregs:
        mvi@    r4,r0
        mvo@    r0,r5
        decr    r1
        bneq    $$cpregs
        ldi     SNAP_LOW,r4
        ldi     SNAP_LOW_N,r1
$$cplow:
        mvi@    r4,r0
        mvo@    r0,r5
        decr    r1
        bneq    $$cplow
        ldi     SNAP_SYS,r4
        ldi     SNAP_SYS_N,r1
$$cpsys:
        mvi@    r4,r0
        mvo@    r0,r5
        decr    r1
        bneq    $$cpsys
        pulr    r0                      ; the status word copy
        pulr    r5
        pulr    r4
        pulr    r3
        pulr    r2
        pulr    r1
        pulr    r0
        endm
