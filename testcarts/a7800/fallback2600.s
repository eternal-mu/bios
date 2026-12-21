; SPDX-License-Identifier: MPL-2.0
; Atari 7800 test cart "fallback2600": a 4 KiB 2600-style program for the 2600 fallback check.
; $FFF8-$FFF9 are program bytes (zero), so no footer rule holds and a 7800 BIOS starts it in 2600 mode. It records a marker and what a 2600 cart can read
; at its first instructions (the RIOT ports, INTIM and its status, the TIA inputs) into RIOT RAM at $0480 (the same RAM in both maps), then spins.
        .setcpu "6502"
ROMSIZE = $1000
        .include "header.inc"
RIOTRAM = $0480

        .segment "CODE"
start:
        sei
        cld
        lda $0282               ; SWCHB
        sta RIOTRAM+1
        lda $0280               ; SWCHA
        sta RIOTRAM+2
        lda $0284               ; INTIM
        sta RIOTRAM+3
        lda $0285               ; timer status
        sta RIOTRAM+4
        ldx #5
rd:     lda $08,x               ; INPT0..INPT5
        sta RIOTRAM+5,x
        dex
        bpl rd
        lda #$26                ; marker: the cart ran
        sta RIOTRAM
        lda #$A5                ; and finished its record
        sta RIOTRAM+11
spin:   jmp spin

        .segment "FOOTER"
        .byte 0, 0              ; program bytes: no region byte, no range byte

        .segment "VECTORS"
        .word 0, start, 0
