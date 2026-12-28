; SPDX-License-Identifier: MPL-2.0
; The boot jingle on the 2A03 (branding/jingles/converge.json, its numbers in jingle_data.inc, generated at build time). The falling line is pulse 1, the climbing
; line pulse 2. No late A and no noise: there is no room for them. The pulses fade by their own hardware envelopes, so only the note starts are written and no
; RAM is used. BootTitle calls JingleFrame in place of its vertical blank wait; the last frame puts every sound register the jingle wrote back at its power-on
; zero, with the length counters clear and $4015 as the reset wrote it. JingleQuiet does the same when the disk comes out during the title.
; Timing: VINTWait's loop takes 3 cycles a turn, so which cycle it sees the blank on depends on when it was entered, and that carries on to the hand-off. Every
; way through JingleTick (its JSR and RTS counted) therefore costs a multiple of 3 cycles, and the JMP to the wait makes it 3 more: the wait is entered on the
; same phase as without the jingle. The NOPs are there for that; a change to any path must keep it (test_jingle.py measures the hand-off cycle).
; The code sits in the free bytes behind pinned entries, a piece a slot: there is no room for it in one place. Included last, like gaps.s.
        .include "jingle_data.inc"

        .segment "LOW"
JingleFrame:                            ; BootTitle's wait, the frame's jingle first
        jsr JingleTick
        jmp WaitVBlank

        .segment "WriteFile"
JingleTick:                             ; A_FRAME = the frame the animation is about to show
        lda A_FRAME
        cmp #BOOT_FRAMES - 1
        beq @end
        nop
        nop
        ldx #JT_NOTES - 1
@f:     cmp JingleFrames,x
        beq @hit
        nop
        nop
        dex
        bpl @f
        rts
@end:   jmp JingleOff
@hit:   jmp JingleHit

        .segment "MemFill"
JingleHit:                              ; X = which note: both lines strike together
        lda JingleP1,x
        sta $4002
        lda #$08                        ; period high 0, length counter index 1 (254)
        sta $4003
        lda JingleP2Lo,x
        sta $4006
        jmp JingleHit2

        .segment "GetNumFiles"
JingleHit2:
        lda JingleP2Hi,x
        sta $4007
        lda #JT_ENV                     ; duty 50 %, hardware decay (read at each envelope clock, so the order after the note start does not matter)
        jmp JingleHit3

        .segment "Delay131"
JingleHit3:
        sta $4000
        sta $4004
        rts

        .segment "LoadTileset"
JingleOff:                              ; carry is kept
        lda #$00
        sta APUSTAT                     ; every channel off, which clears the length counters
        ldx #$0B                        ; the two pulses and the triangle's slots; this count also keeps the path's cycles a multiple of 3
        jmp JingleOff2

        .segment "FileMatchTest"
JingleOff2:
@r:     sta $4000,x
        dex
        bpl @r
        lda #$0F
        sta APUSTAT
        rts

        .segment "PrepareVRAMStrings"
JingleFrames:   .byte JT_FRAMES
JingleQuiet:                            ; ShowInsert: the sound off at once, then A = 0 for its message
        jsr JingleOff
        lda #$00
        rts

        .segment "FetchArgsProtect"
JingleP1:       .byte JT_P1
        .segment "HIGH"
JingleP2Lo:     .byte JT_P2LO
        .segment "ReadOrDownVerifyPads"
JingleP2Hi:     .byte JT_P2HI
