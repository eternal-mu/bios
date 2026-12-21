; SPDX-License-Identifier: MPL-2.0
; boot-*: the hand-off carts. One source, four builds by -D PATH=<n>:
;   0  header cartridge with the "run code after the title" flag: the post-title code snapshots the machine, returns through R5, then the program start snapshots it again
;   1  header cartridge without that flag: the program start snapshots it
;   2  no header: a program at $4800 (the early-boot window), snapshot at its entry
;   3  no header: a program at $7000, snapshot at its entry
; A snapshot is SP, R0..R5, the status word, RAM $0100-$01EF and $0200-$035F (layout.inc SNAP_*), taken in the first instructions, so the host compares what each Executive
; leaves for a program. After that the cart installs a frame-counting interrupt hook, enables interrupts, sets stage 3 and parks: the hook keeps R_TICKS counting.
; "Viable ROM" at $4800 and $7000: the window's first word reads as a 10-bit word (an empty window reads $FFFF on the core); the entry is a `j` to the body. The Executive checks $7000 first.
        cpu     CP-1600
        include "layout.inc"
        include "common.inc"
        if      PATH<2
        if      PATH=0
HDR_FLAGS equ   $03C0                   ; skip the ECS title screen, run code after the title, Intellivision II bit set
POST_INLINE equ 1                       ; the post-title code sits right after the title string (header.inc)
        else
HDR_FLAGS equ   $0340
        endif
        include "header.inc"
        org     CODE_B
START:  snapshot SNAP_B
        j       BODY
        else
        if      PATH=2
        org     $4800
        else
        org     $7000
        endif
ENTRY:  j       START
        org     ENTRY+$10
START:  snapshot SNAP_A
        j       BODY
        endif
HOOK:   ldi     R_TICKS,r4
        mvi@    r4,r0
        incr    r0
        decr    r4
        mvo@    r0,r4
        jr      r5
BODY:   ldi     SP_BASE,r6
        setw    R_STAGE,1
        setw    R_TICKS,0
        setw    R_ID,2
        setw    $0100,HOOK&$FF
        setw    $0101,HOOK>>8
        eis
        setw    R_STAGE,3
park:   b       park
        end
