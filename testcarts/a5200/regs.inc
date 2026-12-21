; SPDX-License-Identifier: MPL-2.0
; 5200 hardware and monitor addresses used by the test carts.
; Page 0 shadows and page 2 RAM vectors
POKMSK  = $00
RTCLOK  = $01            ; high byte $01, low byte $02
CRITIC  = $03
ATRACT  = $04
SDLSTL  = $05
SDLSTH  = $06
SDMCTL  = $07
COLOR4  = $10
VVBLKI  = $0202          ; immediate VBI
VVBLKD  = $0204          ; deferred VBI
VDSLST  = $0206          ; DLI
VKYBDI  = $0208          ; keyboard IRQ
VKYBDF  = $020A          ; keypad continuation
VTIMR1  = $0216          ; POKEY timer 1
; Fixed ROM addresses a cart may jump to
SYSVBL  = $FCB8
SYSBODY = $FCBD
XITVBL  = $FCB2
; GTIA
COLBK   = $C01A
CONSOL  = $C01F
; ANTIC
DMACTL  = $D400
DLISTL  = $D402
DLISTH  = $D403
CHBASE  = $D409
NMIEN   = $D40E
; POKEY
AUDF1   = $E800
AUDC1   = $E801
AUDCTL  = $E808
STIMER  = $E809
KBCODE  = $E809          ; read
POTGO   = $E80B
IRQEN   = $E80E
IRQST   = $E80E          ; read
SKCTL   = $E80F
; Result block (testcarts/a5200/README.md)
RESULT  = $0400
; --- more, for probe.s
PCOLR0  = $08
COLOR0  = $0C
PADDL0  = $11
VIMIRQ  = $0200
VBREAK  = $020C
VBRK    = $020E
VSEROR  = $0210
VSEROC  = $0212
VSEROX  = $0214
VTIMR2  = $0218
VTIMR4  = $021A
POT0    = $E800
TRIG0   = $C010
AUDF2   = $E802
AUDC2   = $E803
AUDF4   = $E806
AUDC4   = $E807
SEROUT  = $E80D
VCOUNT  = $D40B
WSYNC   = $D40A
