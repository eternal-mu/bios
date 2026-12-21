; SPDX-License-Identifier: MPL-2.0
; Addresses the 7800 test carts use, each from public documentation.
INPTCTRL = $01          ; control register (write-only), through any of $00-$1F
INPT0    = $08          ; TIA inputs, read-only
INPT1    = $09
INPT2    = $0A
INPT3    = $0B
INPT4    = $0C
INPT5    = $0D
AUDV0    = $19
AUDV1    = $1A
BACKGRND = $20          ; MARIA
P0C1     = $21
P0C2     = $22
P0C3     = $23
WSYNC    = $24
MSTAT    = $28          ; read-only, bit 7 = vertical blank
DPPH     = $2C
DPPL     = $30
CHARBASE = $34
OFFSET   = $38
CTRL     = $3C
SWCHA    = $0280        ; RIOT
CTLSWA   = $0281
SWCHB    = $0282
CTLSWB   = $0283
INTIM    = $0284
TIMINT   = $0285        ; timer status (read)
TIM64T   = $0296
RIOTRAM  = $0480        ; RIOT RAM $480-$4FF

CTRL_DMA_ON = $40       ; S13
CTRL_BLKBORDER = $08
DLL_DLI  = $80          ; S13

; the result block, in system RAM (testcarts/a7800/README.md)
RESULT   = $1800
R_STAGE  = 0            ; 1 hand-off reached, 2 five NMIs and five frames seen
R_FRAME  = 1            ; 2 bytes, little endian: frames counted by the cart (MSTAT vertical blank edges)
R_A      = 3
R_X      = 4
R_Y      = 5
R_S      = 6            ; S after the PHP that saves P (entry S minus 1)
R_P      = 7
R_MSTAT  = 8            ; the readable registers, sampled at the first instructions
R_INPT0  = 9            ; INPT0..INPT5 at 9..14
R_SWCHA  = 15
R_SWCHB  = 16
R_CTLSWA = 17
R_CTLSWB = 18
R_INTIM  = 19
R_TIMINT = 20
R_NMI    = 21           ; NMIs counted by the cart's handler
R_TAG    = 22           ; 4 bytes, written once the registers above are sampled: the probe's own mark (a host checks it so a BIOS's RAM is never taken for the cart's block)
DLLBASE  = $1900        ; the cart's own display list list and display list
DLBASE   = $1A00
