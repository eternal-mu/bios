; SPDX-License-Identifier: MPL-2.0
; FDS test disk "save": saving, through two boots. The runner (tools/emuboot/fdssave.py) boots it, keeps the disk the drive wrote, and boots that again.
; A boot that finds neither new file writes one (WriteFile, at the position after the last) and appends the other (AppendFile); a boot that finds them
; has loaded both into internal RAM, where the runner compares every byte. The file list, the headers and the addresses come from mkdisks.py (save.inc).
; Result block at $0400: stage, phase, then the A of the first LoadFiles, its Y (files loaded), the A of WriteFile and the A of AppendFile ($FF: not called).
; Runs on any FDS BIOS. It never reads $E000-$FFFF.
        .setcpu "6502"
        .include "tags.inc"
        .include "save.inc"

PPUCTRL = $2000
PPUMASK = $2001
LOADFILES  = $E1F8
APPENDFILE = $E237
WRITEFILE  = $E239

H_STAGE  = RES+0
H_PHASE  = RES+1
H_LOAD_A = RES+2
H_LOAD_Y = RES+3
H_WRITE  = RES+4
H_APPEND = RES+5

        .segment "CODE"

reset:  sei
        cld
        ldx #$FF
        txs
        lda #$80
        sta $0100               ; a stray NMI returns (the other test disks say why)
        lda #$00
        sta PPUCTRL
        sta PPUMASK
        lda #1
        sta H_STAGE             ; handed off
        lda #0
        sta H_PHASE
        lda #$FF
        sta H_WRITE
        sta H_APPEND
        ldx #0                  ; nothing the last boot left may pass for a loaded file
        lda #$EE
@c:     sta $0500,x
        sta $0600,x
        sta $0700,x
        inx
        bne @c
        jsr LOADFILES
        .word disk_id, file_list
        sta H_LOAD_A
        sty H_LOAD_Y
        cpy #0
        bne @read
        lda #1
        sta H_PHASE
        lda #SAVE_POSITION
        jsr WRITEFILE
        .word disk_id, header_written
        sta H_WRITE
        lda #$00
        sta PPUCTRL
        jsr APPENDFILE
        .word disk_id, header_appended
        sta H_APPEND
        jmp done
@read:  lda #2
        sta H_PHASE
done:   lda #3
        sta H_STAGE
@idle:  lda $00                 ; a read outside PRG-RAM keeps the DRAM refresh watchdog quiet
        jmp @idle

disk_id:
        .byte $FF, $FF, $FF, $FF, $FF, $FF, $00, $00, $FF, $FF
file_list:
        SAVE_LIST
header_written:
        SAVE_HEADER_WRITTEN
header_appended:
        SAVE_HEADER_APPENDED

nmi:    rti
nmi_other:
        rti
irq:    rti

        .include "boot.inc"
