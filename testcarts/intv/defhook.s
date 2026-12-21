; SPDX-License-Identifier: MPL-2.0
; defhook: a header cartridge that keeps the Executive's own interrupt hook: the program start sets its stage and parks with interrupts on,
; so the Executive's default per-frame work (display strobe, the header's colours, the object and sound ticks) runs. Variants by -D DEFV=<n>:
;   0  the header's colour words are zero
;   1  the header's border control, colour-stack mode, colour stack and border words are non-zero
;   2  as 0, but the program start returns to the Executive's idle loop (R5 at entry), so its main-loop work (generator, object update, scheduler, controller scan, sound) runs too
        cpu     CP-1600
        include "layout.inc"
        include "common.inc"
HDR_FLAGS equ   $0340
        if      DEFV=1
HDR_BCTL equ    $0003
HDR_CSMODE equ  $0001
HDR_CS0 equ     $0005
HDR_CS1 equ     $0006
HDR_CS2 equ     $0007
HDR_CS3 equ     $0008
HDR_BORDER equ  $0009
        endif
        include "header.inc"
        org     CODE
START:  ldi     SP_BASE,r6
        setw    R_ID,5
        setw    R_STAGE,3
        eis                             ; the dispatcher never re-enables interrupts: a program that keeps the default hook has to
        if      DEFV=2
        jr      r5                      ; back into the idle loop at R5
        endif
park:   b       park
        end
