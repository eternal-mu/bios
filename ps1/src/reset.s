# SPDX-License-Identifier: MPL-2.0
# Power on: bus timing and RAM size (psx-spx, "Memory Control"), interrupts off, caches, the resident part into RAM, then bootMain.
    .set noreorder
    .set noat

    .section .text.reset, "ax", @progbits
    .global reset_entry
reset_entry:
    lui   $t0, 0x0013
    ori   $t0, $t0, 0x243f
    lui   $at, 0x1f80
    sw    $t0, 0x1010($at)          # ROM delay
    lui   $t0, %hi(reset_continue)  # on in cached ROM
    addiu $t0, $t0, %lo(reset_continue)
    jr    $t0
    nop

    .section .rom.header, "a", @progbits
    .word 0x20261223                # +100h: the date, BCD
    .word 0x00000000
    .asciz "reliaBIOS (MPL-2.0)"    # +108h: who made it

    .section .text, "ax", @progbits
    .global reset_continue
    .global warm_entry
warm_entry:                         # A(A0h) _boot: as at power on, but into boot_warm
    lui   $s7, %hi(boot_warm)
    b     1f
    addiu $s7, $s7, %lo(boot_warm)
reset_continue:
    lui   $s7, %hi(boot_main)
    addiu $s7, $s7, %lo(boot_main)
1:
    lui   $at, 0x1f80
    li    $t0, 0x00000b88
    sw    $t0, 0x1060($at)          # RAM size and timing
    mtc0  $zero, $12                # interrupts off, cache not isolated, BEV clear
    nop
    mtc0  $zero, $13
    sw    $zero, 0x1074($at)        # I_MASK
    sw    $zero, 0x1070($at)        # I_STAT
    # bus delays of the other devices (psx-spx, "Memory Control": the usual values)
    lui   $t0, 0x1f00
    sw    $t0, 0x1000($at)
    lui   $t0, 0x1f80
    ori   $t0, $t0, 0x2000
    sw    $t0, 0x1004($at)
    lui   $t0, 0x0013
    ori   $t0, $t0, 0x243f
    sw    $t0, 0x1008($at)          # expansion 3
    lui   $t0, 0x2009
    ori   $t0, $t0, 0x31e1
    sw    $t0, 0x1014($at)          # SPU
    lui   $t0, 0x0002
    ori   $t0, $t0, 0x0943
    sw    $t0, 0x1018($at)          # CD-ROM
    li    $t0, 0x3022
    sw    $t0, 0x100c($at)
    lui   $t0, 0x0007
    ori   $t0, $t0, 0x0777
    sw    $t0, 0x101c($at)
    li    $t0, 0x132c
    sw    $t0, 0x1020($at)          # COM delay
    jal   cache_clear_from_reset
    nop
    lui   $sp, %hi(__boot_stack)
    addiu $sp, $sp, %lo(__boot_stack)
    move  $fp, $sp
    jalr  $s7
    nop
1:  b     1b
    nop

# Invalidates the instruction cache and switches both caches on (psx-spx, "FFFE0130h - BCC"). Runs from uncached ROM.
cache_clear_from_reset:
    move  $t9, $ra
    lui   $t0, %hi(cache_clear)
    addiu $t0, $t0, %lo(cache_clear)
    lui   $t1, 0x2000
    addu  $t0, $t0, $t1             # 9FCxxxxxh -> BFCxxxxxh
    jalr  $t0
    nop
    jr    $t9
    nop

cache_clear:
    lui   $t2, 0xfffe
    li    $t0, 0x00000804           # TAG, IS1
    sw    $t0, 0x130($t2)
    lui   $t0, 0x0001               # IsC
    mtc0  $t0, $12
    nop
    nop
    move  $t0, $zero
    li    $t1, 0x1000
1:  sw    $zero, 0($t0)
    addiu $t0, $t0, 16
    bne   $t0, $t1, 1b
    nop
    mtc0  $zero, $12
    nop
    nop
    lui   $t0, 0x0001
    ori   $t0, $t0, 0xe988          # RAM, DS, IBLKSZ 4, IS1, RDPRI, NOPAD, BGNT, LDSCH
    sw    $t0, 0x130($t2)
    lw    $t0, 0x130($t2)
    jr    $ra
    nop

# What A(44h) FlushCache does, called by the program's jump to its ROM address: the caches' setup is put back as it was, SR too.
    .global flush_rom
flush_rom:
    mfc0  $t3, $12
    nop
    mtc0  $zero, $12
    nop
    lui   $t2, 0xfffe
    lw    $t4, 0x130($t2)           # the cache setup to come back to
    li    $t0, 0x00000804
    sw    $t0, 0x130($t2)
    lui   $t0, 0x0001
    mtc0  $t0, $12
    nop
    nop
    move  $t0, $zero
    li    $t1, 0x1000
1:  sw    $zero, 0($t0)
    addiu $t0, $t0, 16
    bne   $t0, $t1, 1b
    nop
    mtc0  $zero, $12
    nop
    nop
    sw    $t4, 0x130($t2)
    lw    $t4, 0x130($t2)
    nop
    mtc0  $t3, $12
    nop
    jr    $ra
    nop
