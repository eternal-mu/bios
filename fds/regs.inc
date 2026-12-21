; SPDX-License-Identifier: MPL-2.0
; Registers, zero-page names and constants of the open FDS BIOS (public documentation only).

; ---- PPU and APU ----
PPUCTRL         = $2000
PPUMASK         = $2001
PPUSTAT         = $2002
OAMADDR         = $2003
PPUSCROLL       = $2005
PPUADDR         = $2006
PPUDATA         = $2007
SQ_DMC_FREQ     = $4010
OAMDMA          = $4014
APUSTAT         = $4015
JOY1            = $4016
JOY2            = $4017

; ---- the disk system ----
FDS_TIMER_LO    = $4020
FDS_TIMER_HI    = $4021
FDS_TIMER_CTRL  = $4022
FDS_IOENABLE    = $4023         ; bit 0 disk I/O, bit 1 sound, bit 7 DRAM refresh watchdog interrupts
FDS_WRITEDATA   = $4024
FDS_CONTROL     = $4025         ; bit 0 scan, 1 motor stop, 2 read mode, 3 arrangement, 4 CRC transfer, 5 always 1, 6 CRC enable, 7 byte-transfer IRQ
FDS_EXTOUT      = $4026
FDS_STATUS      = $4030         ; bit 0 timer IRQ, 1 watchdog IRQ, 4 CRC error, 6 end of head, 7 byte transfer
FDS_READDATA    = $4031
FDS_DRIVE       = $4032         ; bit 0 no disk, 1 not ready, 2 write protected
FDS_EXTIN       = $4033         ; bit 7 drive power good
FDS_VOLUME      = $4080
FDS_ENVSPEED    = $408A

; ---- the BIOS's zero page ----
ZP_PAD1         = $F5           ; pad 1 data or newly pressed
ZP_PAD2         = $F6
ZP_PAD1HELD     = $F7
ZP_PAD2HELD     = $F8
ZP_4026         = $F9           ; mirror of $4026
ZP_4025         = $FA           ; mirror of $4025
ZP_4016         = $FB           ; mirror of $4016 (latch bits)
ZP_SCROLLY      = $FC
ZP_SCROLLX      = $FD
ZP_PPUMASK      = $FE           ; mirror of PPUMASK
ZP_PPUCTRL      = $FF           ; mirror of PPUCTRL

; ---- the stack page's controls ----
SEL_NMI         = $0100         ; bits 7-6: 00 VINTWait handler, 01 $DFF6, 10 $DFF8, 11 $DFFA
SEL_IRQ         = $0101         ; 00nnnnnn skip, 01 transfer, 10 acknowledge and delay, 11 $DFFE
RESET_FLAG      = $0102         ; $35 once the boot files are loaded
RESET_TYPE      = $0103         ; $AC first boot, $53 soft reset
VRAMBUF         = $0300         ; $0300 max index, $0301 end index, $0302 data

; ---- game-supplied vectors in PRG-RAM ----
GAME_NMI1       = $DFF6
GAME_NMI2       = $DFF8
GAME_NMI3       = $DFFA
GAME_RESET      = $DFFC
GAME_IRQ        = $DFFE

; ---- the disk routines' temporaries ($00-$0F belong to the BIOS) ----
T_PTR0          = $00           ; 2: the Disk ID pointer (or the destination of GetDiskInfo); FetchDirectPtr's output
T_PTR1          = $02           ; 2: the file list pointer (or the file header of a write)
T_SP            = $04           ; stack pointer saved at the entry of a disk call: an error unwinds to it
T_BOOT          = $05           ; the boot read file code of the info block
T_COUNT         = $06           ; files left on the disk (GetNumFiles' output, SkipFiles' input)
T_ID            = $07           ; the current file's ID
T_TRY           = $08           ; attempts left
T_MATCH         = $09           ; FileMatchTest's result: 0 matched, $FF no
T_DEST          = $0A           ; 2: the load address
T_SIZE          = $0C           ; 2: the file size
T_MODE          = $0F           ; the info and header routines' mode (shares the byte of T_TYPE, which the header routine sets last)
WCTL            = $0F           ; the write path's $4025 value (the info and header routines are not running then)
T_LOADED        = $0E           ; files matched so far (Y at return)
T_TYPE          = $0F           ; the file's type

; ---- $4025 values (bit 5 is always 1; bit 3, the nametable arrangement, comes from ZP_4025) ----
CTL_IDLE        = $26           ; motor stopped, not scanning, read mode: also rewinds both emulators' drive models
CTL_SCAN        = $25           ; motor on, scanning, read mode
CTL_WRITE       = $21           ; motor on, scanning, write mode
CTL_GATE        = $C0           ; CRC enable (bit 6) and byte-transfer IRQ (bit 7)
CTL_CRC         = $10           ; CRC transfer

; A branch to a label in another segment (ca65 cannot resolve those): the offset is the linker's. The target must be within reach.
        .macro FarBne target
        .byte $D0, <(target - * - 1)
        .endmacro
        .macro FarBeq target
        .byte $F0, <(target - * - 1)
        .endmacro
        .macro FarBmi target
        .byte $30, <(target - * - 1)
        .endmacro
        .macro FarBvc target
        .byte $50, <(target - * - 1)
        .endmacro

; Phase knobs. The cycle probes of the vectors disk read the cycle count since the hand-off. The first boot's hand-off now comes a fixed number of vertical blanks after the load
; (HANDOFF_FRAMES), so its place in the frame is set by the last VINTWait's return and the code after it. A count of cycles is padding: an odd count starts with a
; 3-cycle read of page zero, then NOPs of 2 cycles (no register or flag that matters is touched: A is loaded right after). RESET_PAD goes in front of the soft reset path's wait for the
; vertical blank (a 7-cycle poll); PHASE_CYCLES goes before the last register setup of the hand-off and moves both alike. The selector 01 transfer is inline at the dispatcher with no pad.
RESET_PAD = 7                   ; 7 (not 4) lands the vectors disk's spin loop where a game's cycle probe expects it
FIELD_PAD = 28                  ; cycles before the $4025 write of a header field read (reads 239 cycles apart)
FE_LOAD = $0E                   ; the PPUMASK mirror while the boot files load (the boot screen has the background on); the cold path puts $06 back before the hand-off
PHASE_CYCLES = 3
; The hand-off phase: the display goes off PHASE_D1 = 5 * PHASE_D1_X + 1 = 1,166 cycles after the last VINTWait returns and the hand-off follows PHASE_D2 cycles later:
; (ldy, jsr Delayms: 1,790 * PHASE_D2_Y + 13) + (5 * PHASE_D2_X + 1) = 48,343 + 201 = 48,544. Together 49,710 more than before: 49,844 cycles after the last NMI in all.
PHASE_D1_X = 1
PHASE_D2_Y = 27
PHASE_D2_X = 36
IDLE_MASK = $0E                 ; PPUMASK while the hand-off waits (background on)
HANDOFF_FRAMES = 323            ; vertical blanks the first boot idles after the load before the hand-off (323 with the title hold at 25 puts the hand-off on a fixed frame)
HOLD_C1 = $80                   ; the hold's counters: the first reloads 9, the second ($A2, started at $20) counts a step on each reload
HOLD_C2 = $A2
HOLD_RAMP = $C0
HOLD_Z83 = $83
HOLD_Z84 = $84
HOLD_Z92 = $92
HOLD_ZA1 = $A1
HOLD_ZB1 = $B1
HOLD_C1_START = HANDOFF_FRAMES - 311    ; the first reload is on frame start + 1, then every 10: the second reaches 0 on frame start + 311
BOOT_PAD_MS = 12                ; the pad before the first boot's motor start: a 12 ms delay and two countdowns, 23,0xx cycles, so the first byte IRQ sits at 6,076 in its frame
BOOT_PAD_X1 = 255
BOOT_PAD_X2 = 58
ID_PAD = 17                     ; read-to-wait of the first byte of a block, the pads below the same table: the documented cadence
STR_PAD = 14
STR_END_PAD = 3
CMP_PAD = 3
LAST_INFO_PAD = 3
COUNT_PAD = 3
HDR_ID_PAD = 6
NAME_PAD = 4
TYPE_WAIT_PAD = 38
TYPE_PAD = 3
LOOP_PAD = 27                   ; the data loops' read-to-wait: 87 (PRG) and 77 (PPU) in the documented cadence, 60 and 50 before
T_CMP = $10
T_BLK = $11                     ; the block code last read (0 at the start of a pass)
T_TRIM = $12
BLOCK_PAD = 19                  ; $6D to $ED: 31 cycles between the two writes
HOLD_PAD = 113                    ; cycles of padding in the hold's frame, to 742 a frame from the NMI's entry to the wait
        .macro CyclePad n
        .if n & 1
        lda $00
        .endif
        .repeat n / 2 - (n & 1)
        nop
        .endrepeat
        .endmacro

; PadN n: n cycles of filler (X clobbered above 11), n = 0, 2, 3 or 4 and up. Above 11 a counted loop (5k+1 cycles) plus CyclePad for the rest.
        .macro PadN n
        .if n >= 12
        .if ((n - 1) .mod 5) = 1
        _padk .set (n - 1) / 5 - 1
        .else
        _padk .set (n - 1) / 5
        .endif
        ldx #_padk
:       dex
        bne :-
_padr .set n - (5 * _padk + 1)
        CyclePad _padr
        .else
        CyclePad n
        .endif
        .endmacro

SKIP_Y = $00
LOAD_OK_P = $42
LOAD_ERR_P = $CF

; What every public disk routine leaves in the flags besides N and Z: carry clear, I clear, V set.
        .macro ClearCarryRet
        clc
        cli
        bit VMark
        .endmacro
CNT_ERR_Y = $23
CNT_ERR_P = $00
