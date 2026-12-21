; SPDX-License-Identifier: MPL-2.0
; Lynx hardware addresses used by the probe carts (public: the Epyx hardware manual and cc65's lynx.inc).
RCART0   = $FCB2      ; Suzy: cart data, bank 0 (each read advances the cart counter)
RCART1   = $FCB3
TIM1BKUP = $FD04      ; Mikey timer 1 (not linked, not the display or the UART; timer 4 raises no interrupt in the core): backup, control A, count, control B
TIM1CTLA = $FD05
TIM1CNT  = $FD06
