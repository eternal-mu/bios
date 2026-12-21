; SPDX-License-Identifier: MPL-2.0
; Probe D, IRQ: start Mikey timer 1 with its interrupt enabled, leave MAPCTL alone (the IRQ vector is read from the boot ROM), enable
; interrupts and spin. What the ROM's IRQ vector does with it is visible in the state after a few frames. Nothing here reads $FE00-$FFFF.
        .setcpu "65C02"
        .include "lynx.inc"
        lda #$40
        sta TIM1BKUP
        lda #$9B          ; interrupt enable, reload, count enable, 8 us period
        sta TIM1CTLA
        cli
spin:   jmp spin
