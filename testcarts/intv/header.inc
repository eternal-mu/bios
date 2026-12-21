; SPDX-License-Identifier: MPL-2.0
; The cartridge header every Executive-path test cart carries ($5000, 20 words, then the title), written from the public descriptions only.
; Expected: an empty list is two zero decles, the post-title code is the code right after the title string's terminator (flags bit 7), the Executive waits for a pad press. The MOB and background picture bases and the card table are not exercised yet.
; HDR_FLAGS: bits 9..8 skip the ECS title screen, bit 7 runs the code after the title string, bit 6 is Intellivision II, bits 5..0 key clicks.
;   needs: START (the program start), POSTCODE_ADDR (only with HDR_FLAGS bit 7)
;   optional (default 0): HDR_BCTL, HDR_CSMODE, HDR_CS0..HDR_CS3, HDR_BORDER (the border control, colour-stack mode, colour-stack and border words);
;   HDR_PROC (the address of a process table, default the empty list), HDR_MOBPIC (MOB picture base, default the empty list)
        ifndef  HDR_BCTL
HDR_BCTL equ    0
        endif
        ifndef  HDR_CSMODE
HDR_CSMODE equ  0
        endif
        ifndef  HDR_CS0
HDR_CS0 equ     0
HDR_CS1 equ     0
HDR_CS2 equ     0
HDR_CS3 equ     0
        endif
        ifndef  HDR_BORDER
HDR_BORDER equ  0
        endif
        ifndef  HDR_PROC
HDR_PROC equ    ZERO_LIST
        endif
        ifndef  HDR_MOBPIC
HDR_MOBPIC equ  ZERO_LIST
        endif
        org     HEADER
        bidecle HDR_MOBPIC              ; MOB picture base
        bidecle HDR_PROC                ; process table
        bidecle START                   ; program start
        bidecle ZERO_LIST               ; background picture base
        bidecle ONES_LIST               ; card table (which pictures go to graphics RAM)
        bidecle TITLE                   ; title and year
        word    HDR_FLAGS               ; flags
        word    HDR_BCTL                ; border control
        word    HDR_CSMODE              ; colour-stack mode (0: colour stack)
        word    HDR_CS0,HDR_CS1,HDR_CS2,HDR_CS3 ; colour-stack values
        word    HDR_BORDER              ; border colour
TITLE:  word    126                     ; year minus 1900
        word    84,69,83,84,32,67,65,82,84,0   ; "TEST CART" as numbers (asl drops a string constant in `word`)
        ifdef   POST_INLINE
POSTCODE:                               ; the code after the title string: the word after the terminator is where the Executive calls when flags bit 7 is set
        snapshot SNAP_A
        jr      r5
        endif
ZERO_LIST:
        word    0,0
ONES_LIST:
        word    1,0
