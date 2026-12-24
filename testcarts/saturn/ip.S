! SPDX-License-Identifier: MPL-2.0
! The Saturn test disc's initial program (IP.BIN): the system-ID header, a zero licence area, the four per-region entry stubs and the
! common entry. The common entry records the master SH-2's registers exactly as the BIOS left them, then jumps to the first-read program.
! Written for this project; it contains no SDK or console-maker code. The licence area (0x100..0xDFF) is zero here: build_disc.py can
! fill it from a file you supply for a console that checks it (never stored in this repo).
    .include "layout.inc"
    .section .ip, "ax"
    .align 2
    .ascii  "SEGA SEGASATURN "          ! 0x00 hardware ID
    .ascii  "RELIABIOS TEST  "          ! 0x10 maker
    .ascii  "RB-SAT-01 "                ! 0x20 product number
    .ascii  "V1.000"                    ! 0x2A version
    .ascii  "20261220"                  ! 0x30 release date
    .ascii  "CD-1/1  "                  ! 0x38 device
    .ascii  "JTUE      "                ! 0x40 areas
    .ascii  "      "                    ! 0x4A
    .ascii  "J               "          ! 0x50 peripherals
    .ascii  "reliaBIOS Saturn test disc"
    .space  112-26, 0x20                ! 0x60 title, padded to 112
    .long   0,0,0,0                     ! 0xD0 reserved
    .long   IP_SIZE                     ! 0xE0 IP size
    .long   0                           ! 0xE4 reserved
    .long   MASTER_STACK                ! 0xE8 Stack-M
    .long   SLAVE_STACK                 ! 0xEC Stack-S
    .long   FIRST_READ                  ! 0xF0 first read address
    .long   FIRST_SIZE                  ! 0xF4 first read size
    .long   0,0                         ! 0xF8
    .space  0xD00, 0                    ! 0x100 licence area
    .org    0xE00
    bra     ip_entry                    ! 0xE00 area J/T
    nop
    .org    0xE20
    bra     ip_entry                    ! 0xE20 area U
    nop
    .org    0xE40
    bra     ip_entry                    ! 0xE40 area E
    nop
    .org    0xE60
    bra     ip_entry                    ! 0xE60 spare
    nop
    .org    0xE80
ip_entry:
    ! r0..r15 stored at RES+0x10.., then SR, GBR, VBR, PR; r15 is the BIOS's own stack (the header's Stack-M).
    mov.l   r1,@-r15
    mov.l   r0,@-r15
    mov.l   .Lent_end,r0                ! RES + O_ENTRY + 16*4
    mov     r15,r1
    add     #8,r1
    mov.l   r1,@-r0                     ! r15
    mov.l   r14,@-r0
    mov.l   r13,@-r0
    mov.l   r12,@-r0
    mov.l   r11,@-r0
    mov.l   r10,@-r0
    mov.l   r9,@-r0
    mov.l   r8,@-r0
    mov.l   r7,@-r0
    mov.l   r6,@-r0
    mov.l   r5,@-r0
    mov.l   r4,@-r0
    mov.l   r3,@-r0
    mov.l   r2,@-r0
    mov.l   @r15+,r1                    ! original r0
    mov.l   @r15+,r2                    ! original r1
    mov.l   r2,@-r0
    mov.l   r1,@-r0
    mov.l   .Lent_end,r5
    stc     sr,r1
    mov.l   r1,@r5
    stc     gbr,r1
    mov.l   r1,@(4,r5)
    stc     vbr,r1
    mov.l   r1,@(8,r5)
    sts     pr,r1
    mov.l   r1,@(12,r5)
    mov.l   .Lstage,r5
    mov     #1,r1
    mov.l   r1,@r5
    mov.l   .Lfirst,r1
    jmp     @r1
    nop
    .align 2
.Lent_end:  .long RES + O_ENTRY + 64
.Lstage:    .long RES + O_STAGE
.Lfirst:    .long FIRST_READ
