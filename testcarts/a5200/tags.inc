; SPDX-License-Identifier: MPL-2.0
; Log tags of probe.s: `NAME = $nn   ; text` names a tag. One source for the cart and for the tools that read its log.
; A log entry is: tag, length n, then n data bytes. Tags with bit 7 set carry an approximate value. Entry data of the "entry" tags:
; A, X, Y, P (masked), S, then the stack bytes above S as listed.
TAG_END      = $00   ; end of log
TAG_VBI_IMM  = $10   ; immediate VBI vector entry: 0 0 0 P(N,V) S (A, X, Y there are the interrupted code's, so not logged; nor the stack)
TAG_VBI_DEF  = $11   ; deferred VBI vector entry: A X Y P(N,V,Z,C) S
TAG_RTC      = $12   ; RTCLOK low delta, deferred calls delta over the wait
TAG_ATR      = $13   ; ATRACT, RTCLOK high, RTCLOK low after a wait
TAG_DLI      = $14   ; DLI vector entry: A X Y P(N,V) S, then P PCL PCH
TAG_DLICNT   = $15   ; DLIs counted over 4 frames
TAG_REGS     = $16   ; A X Y at the first instruction after an interrupt returned
TAG_OSDLI    = $17   ; PCOLR0 after 4 frames of the default DLI
TAG_APX_STALL= $90   ; approximate: the largest VCOUNT jump the main loop saw (the stall of the default DLI)
TAG_IRQ_T1   = $20   ; timer 1 vector entry: A X Y P(N,Z,I) S, then A P PCL PCH
TAG_IRQ_T2   = $21   ; timer 2 vector entry (same shape)
TAG_IRQ_T4   = $22   ; timer 4 vector entry (same shape)
TAG_ORDER    = $23   ; vector order when timers 1, 2, 4 fire together (1, 2, 4 per entry)
TAG_NOMASK   = $24   ; timer 1 firing count with POKMSK zero and IRQEN set
TAG_BRK      = $25   ; BRK vector entry: A X Y P S, then X A P PCL PCH
TAG_SEROUT   = $26   ; serial output needed vector entry: A X Y P(N,Z,I) S, then A P PCL PCH
TAG_XMT      = $27   ; serial output finished vector entry (same shape)
TAG_SPUR     = $28   ; A X S after an interrupt with no serviceable source returned
TAG_BREAK    = $29   ; BREAK vector entry: A X Y P(N,Z,I) S, then A P PCL PCH
TAG_BRKORD   = $2A   ; order of BREAK and keypad vectors when both are pending (2 = BREAK, 5 = keypad)
TAG_KEY      = $30   ; keypad continuation entry: A X 0 P(N,Z) S (Y there is the interrupted code's)
TAG_POTS     = $40   ; stage number, POT0-POT7 shadows ($11-$18), TRIG0-TRIG3
