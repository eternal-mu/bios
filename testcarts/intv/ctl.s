; SPDX-License-Identifier: MPL-2.0
; ctl: a header cartridge that installs its own hand-controller dispatch table at $035D (80 two-decle entries, every entry a stub that logs which entry it is)
; and returns to the Executive's idle loop, so the Executive's controller scan, running in its main loop, calls the stubs. Each call is logged in the scratch RAM:
; word $0C00 is the count (at most 40 events), then five words per event: the entry number, and R0, R1, R2 and R4 as the stub was entered.
; Generated stubs follow the table; written from the public memory map only.
        cpu     CP-1600
        include "layout.inc"
        include "common.inc"
HDR_FLAGS equ   $0340
        include "header.inc"
        org     CODE
START:  ldi     SP_BASE,r6
        setw    SCRATCH,0
        setw    $035D,TABLE
        setw    R_ID,6
        setw    R_STAGE,3
        eis
        jr      r5                      ; back into the idle loop at R5
common: pshr    r0
        pshr    r1
        pshr    r2
        pshr    r4
        ldi     SCRATCH,r4
        mvi@    r4,r2                   ; the count; r4 now points at the first event
        cmpi    40,r2
        bpl     out
        movr    r2,r0
        sll     r0,2
        addr    r2,r0                   ; 5 x count
        addr    r0,r4
        mvo@    r3,r4                   ; the entry number
        movr    r6,r2
        subi    4,r2                    ; r2 -> the pushed R0, R1, R2, R4
        mvi@    r2,r0
        mvo@    r0,r4
        incr    r2
        mvi@    r2,r0
        mvo@    r0,r4
        incr    r2
        mvi@    r2,r0
        mvo@    r0,r4
        incr    r2
        mvi@    r2,r0
        mvo@    r0,r4
        ldi     SCRATCH,r4
        mvi@    r4,r2
        incr    r2
        decr    r4
        mvo@    r2,r4
out:    pulr    r4
        pulr    r2
        pulr    r1
        pulr    r0
        jr      r5
TABLE:
        bidecle stub0
        bidecle stub1
        bidecle stub2
        bidecle stub3
        bidecle stub4
        bidecle stub5
        bidecle stub6
        bidecle stub7
        bidecle stub8
        bidecle stub9
        bidecle stub10
        bidecle stub11
        bidecle stub12
        bidecle stub13
        bidecle stub14
        bidecle stub15
        bidecle stub16
        bidecle stub17
        bidecle stub18
        bidecle stub19
        bidecle stub20
        bidecle stub21
        bidecle stub22
        bidecle stub23
        bidecle stub24
        bidecle stub25
        bidecle stub26
        bidecle stub27
        bidecle stub28
        bidecle stub29
        bidecle stub30
        bidecle stub31
        bidecle stub32
        bidecle stub33
        bidecle stub34
        bidecle stub35
        bidecle stub36
        bidecle stub37
        bidecle stub38
        bidecle stub39
        bidecle stub40
        bidecle stub41
        bidecle stub42
        bidecle stub43
        bidecle stub44
        bidecle stub45
        bidecle stub46
        bidecle stub47
        bidecle stub48
        bidecle stub49
        bidecle stub50
        bidecle stub51
        bidecle stub52
        bidecle stub53
        bidecle stub54
        bidecle stub55
        bidecle stub56
        bidecle stub57
        bidecle stub58
        bidecle stub59
        bidecle stub60
        bidecle stub61
        bidecle stub62
        bidecle stub63
        bidecle stub64
        bidecle stub65
        bidecle stub66
        bidecle stub67
        bidecle stub68
        bidecle stub69
        bidecle stub70
        bidecle stub71
        bidecle stub72
        bidecle stub73
        bidecle stub74
        bidecle stub75
        bidecle stub76
        bidecle stub77
        bidecle stub78
        bidecle stub79
stub0:  mvii    0,r3
        b       common
stub1:  mvii    1,r3
        b       common
stub2:  mvii    2,r3
        b       common
stub3:  mvii    3,r3
        b       common
stub4:  mvii    4,r3
        b       common
stub5:  mvii    5,r3
        b       common
stub6:  mvii    6,r3
        b       common
stub7:  mvii    7,r3
        b       common
stub8:  mvii    8,r3
        b       common
stub9:  mvii    9,r3
        b       common
stub10:  mvii    10,r3
        b       common
stub11:  mvii    11,r3
        b       common
stub12:  mvii    12,r3
        b       common
stub13:  mvii    13,r3
        b       common
stub14:  mvii    14,r3
        b       common
stub15:  mvii    15,r3
        b       common
stub16:  mvii    16,r3
        b       common
stub17:  mvii    17,r3
        b       common
stub18:  mvii    18,r3
        b       common
stub19:  mvii    19,r3
        b       common
stub20:  mvii    20,r3
        b       common
stub21:  mvii    21,r3
        b       common
stub22:  mvii    22,r3
        b       common
stub23:  mvii    23,r3
        b       common
stub24:  mvii    24,r3
        b       common
stub25:  mvii    25,r3
        b       common
stub26:  mvii    26,r3
        b       common
stub27:  mvii    27,r3
        b       common
stub28:  mvii    28,r3
        b       common
stub29:  mvii    29,r3
        b       common
stub30:  mvii    30,r3
        b       common
stub31:  mvii    31,r3
        b       common
stub32:  mvii    32,r3
        b       common
stub33:  mvii    33,r3
        b       common
stub34:  mvii    34,r3
        b       common
stub35:  mvii    35,r3
        b       common
stub36:  mvii    36,r3
        b       common
stub37:  mvii    37,r3
        b       common
stub38:  mvii    38,r3
        b       common
stub39:  mvii    39,r3
        b       common
stub40:  mvii    40,r3
        b       common
stub41:  mvii    41,r3
        b       common
stub42:  mvii    42,r3
        b       common
stub43:  mvii    43,r3
        b       common
stub44:  mvii    44,r3
        b       common
stub45:  mvii    45,r3
        b       common
stub46:  mvii    46,r3
        b       common
stub47:  mvii    47,r3
        b       common
stub48:  mvii    48,r3
        b       common
stub49:  mvii    49,r3
        b       common
stub50:  mvii    50,r3
        b       common
stub51:  mvii    51,r3
        b       common
stub52:  mvii    52,r3
        b       common
stub53:  mvii    53,r3
        b       common
stub54:  mvii    54,r3
        b       common
stub55:  mvii    55,r3
        b       common
stub56:  mvii    56,r3
        b       common
stub57:  mvii    57,r3
        b       common
stub58:  mvii    58,r3
        b       common
stub59:  mvii    59,r3
        b       common
stub60:  mvii    60,r3
        b       common
stub61:  mvii    61,r3
        b       common
stub62:  mvii    62,r3
        b       common
stub63:  mvii    63,r3
        b       common
stub64:  mvii    64,r3
        b       common
stub65:  mvii    65,r3
        b       common
stub66:  mvii    66,r3
        b       common
stub67:  mvii    67,r3
        b       common
stub68:  mvii    68,r3
        b       common
stub69:  mvii    69,r3
        b       common
stub70:  mvii    70,r3
        b       common
stub71:  mvii    71,r3
        b       common
stub72:  mvii    72,r3
        b       common
stub73:  mvii    73,r3
        b       common
stub74:  mvii    74,r3
        b       common
stub75:  mvii    75,r3
        b       common
stub76:  mvii    76,r3
        b       common
stub77:  mvii    77,r3
        b       common
stub78:  mvii    78,r3
        b       common
stub79:  mvii    79,r3
        b       common
        end
