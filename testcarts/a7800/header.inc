; SPDX-License-Identifier: MPL-2.0
; The a78 header (version 3, 128 bytes) for the test carts.
; Defines before including: ROMSIZE (the ROM size without the header, four bytes big endian in the file), PAL (1 sets TV type bit 0).
        .segment "HEADER"
        .byte 3                         ; header version
        .byte "ATARI7800"               ; magic, 16 bytes
        .res 7, 0
        .byte "RELIABIOS PROBE"         ; title, 32 bytes
        .res 17, 0
        .dbyt ROMSIZE >> 16             ; ROM size without header, big endian (four bytes at offset 49)
        .dbyt ROMSIZE & $FFFF
        .dbyt 0                         ; cart type: no banking, no POKEY (offset 53)
        .byte 1                         ; controller 1: 7800 joystick (offset 55)
        .byte 1                         ; controller 2: 7800 joystick (offset 56)
.ifdef PAL
        .byte 1                         ; TV type: PAL (offset 57)
.else
        .byte 0                         ; TV type: NTSC
.endif
        .res 42, 0                      ; save device .. v4 fields (offsets 58-99)
        .byte "ACTUAL CART DATA STARTS HERE"   ; the end magic, 28 bytes (offset 100)
