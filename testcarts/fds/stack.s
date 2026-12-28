; SPDX-License-Identifier: MPL-2.0
; FDS test disk "stack": one disk call at a time, on the runner's orders (tools/emuboot/fdsstack.py). The runner puts the call's parameter blocks in RAM
; (the stack page, mostly) while the program waits, names the call and the caller's stack pointer in the mailbox at $0400 and bumps GO; the program makes
; the call, records what came back and sets DONE. The runner then judges the registers, every byte of RAM and every block of the disk.
; The program keeps nothing in page zero or page one: everything it needs is in the mailbox and its own code. Runs on any FDS BIOS; it never reads BIOS bytes.
        .setcpu "6502"
        .include "tags.inc"

PPUCTRL = $2000
PPUMASK = $2001
JOY2    = $4017

MB      = $0400
READY   = MB+$00
GO      = MB+$01
DONE    = MB+$02
CALL    = MB+$03                ; index into the calls below
W_A     = MB+$04
W_S     = MB+$05                ; the caller's stack pointer before its JSR
P1      = MB+$06                ; 2: the Disk ID, or the buffer of GetDiskInfo
P2      = MB+$08                ; 2: the file list or the file header
R_A     = MB+$10
R_X     = MB+$11
R_Y     = MB+$12
R_P     = MB+$13
R_S     = MB+$14
R_06    = MB+$15
R_09    = MB+$16
R_0E    = MB+$17

        .segment "CODE"

reset:  sei
        cld
        ldx #$FF
        txs
        lda #$80
        sta $0100               ; a stray NMI returns
        lda #$00
        sta PPUCTRL
        sta PPUMASK
        sta GO
        sta DONE
        lda #$40
        sta JOY2                ; no APU frame interrupt: a disk call returns with interrupts on
        lda #$5A
        sta READY
idle:   sei
        lda $00                 ; a read outside PRG-RAM keeps the DRAM refresh watchdog quiet
        lda GO
        cmp DONE
        beq idle
        ldx #0                  ; the inline words of every call below
@p:     lda P1
        sta one+0,x
        lda P1+1
        sta one+1,x
        inx
        inx
        inx                     ; over the next stub's JSR opcode and address ...
        inx
        inx
        inx
        inx                     ; ... its words and its JMP
        inx
        cpx #ONE_BYTES
        bne @p
        ldx #0
@q:     lda P1
        sta two+0,x
        lda P1+1
        sta two+1,x
        lda P2
        sta two+2,x
        lda P2+1
        sta two+3,x
        txa
        clc
        adc #TWO_STRIDE
        tax
        cpx #TWO_BYTES
        bne @q
        lda CALL
        asl
        tax
        lda table,x
        sta go_to+1
        lda table+1,x
        sta go_to+2
        lda P1                  ; the low-level routines take their pointers in page zero
        sta $00
        lda P1+1
        sta $01
        lda P2
        sta $02
        lda P2+1
        sta $03
        lda W_S                 ; a low-level routine called on its own unwinds through $04: the caller's level
        sec
        sbc #2
        sta $04
        ldx W_S
        txs
        ldx #$00
        ldy #$00
        lda W_A
        clc
go_to:  jmp idle

; the calls with one inline word: JSR, word, JMP (8 bytes each)
        .macro One addr
        jsr addr
        .word 0
        jmp after
        .endmacro
; the calls with two: JSR, word, word, JMP (10 bytes each)
        .macro Two addr
        jsr addr
        .word 0, 0
        jmp after
        .endmacro

c_load:         jsr $E1F8
two:            .word 0, 0
                jmp after
c_append:       Two $E237
c_write:        Two $E239
c_loop:         Two own_loop
TWO_STRIDE = 10
TWO_BYTES = 40
c_check:        jsr $E2B7
one:            .word 0
                jmp after
c_adjust:       One $E2BB
c_set1:         One $E301
c_set:          One $E305
c_info:         One $E32A
ONE_BYTES = 40
c_header:       jsr $E445

after:  sta R_A
        stx R_X
        sty R_Y
        php
        pla
        sta R_P
        tsx
        stx R_S
        lda $06
        sta R_06
        lda $09
        sta R_09
        lda $0E
        sta R_0E
        ldx #$FF
        txs
        lda GO
        sta DONE
        jmp idle

table:  .addr c_load, c_append, c_write, c_check, c_adjust, c_set1, c_set, c_info, c_header, c_loop

; A program's own disk loop, in its usual shape: the routine fetches its pointers from behind its caller's JSR, keeps $0101 and calls its pass, which checks
; the disk, counts the files, and per file waits for the header, matches it and loads or drops the data.
own_loop:       lda #$FF
                jsr $E3E7
                lda $0101
                pha
                jsr own_pass            ; an error inside comes back here through $04
                tax
                pla
                sta $0101
                txa
                rts
own_pass:       jsr $E445
                jsr $E484
                lda #$00
                sta $0E
@file:          lda #$03
                jsr $E68F
                jsr $E4A0
                jsr $E4F9
                dec $06
                bne @file
                jmp $E778               ; the motor stops; A = 0

nmi:    rti
nmi_other:
        rti
irq:    rti

        .include "boot.inc"
