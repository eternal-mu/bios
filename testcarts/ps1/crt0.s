# SPDX-License-Identifier: MPL-2.0
# The probe's entry and the few things C cannot say. Registers are stored before anything else touches them.
    .set noreorder
    .set noat

    .section .text.start, "ax", @progbits
    .global _start
_start:
    lui   $k0, 0x8008          # RESULT
    sw    $sp, 4($k0)
    sw    $gp, 8($k0)
    sw    $fp, 12($k0)
    sw    $ra, 16($k0)
    sw    $a0, 20($k0)
    sw    $a1, 24($k0)
    mfc0  $t0, $12
    mfc0  $t1, $13
    sw    $t0, 28($k0)
    sw    $t1, 32($k0)
    la    $t0, __bss_start
    la    $t1, __bss_end
1:  sltu  $t2, $t0, $t1
    beqz  $t2, 2f
    nop
    sw    $zero, 0($t0)
    b     1b
    addiu $t0, $t0, 4
2:  jal   probeMain
    addiu $sp, $sp, -16
3:  b     3b
    nop

    .text

# int ps1call(uint32_t table, uint32_t function, const uint32_t args[6])
    .global ps1call
ps1call:
    addiu $sp, $sp, -40
    sw    $ra, 32($sp)
    move  $t2, $a0
    move  $t1, $a1
    move  $t0, $a2
    lw    $a0, 0($t0)
    lw    $a1, 4($t0)
    lw    $a2, 8($t0)
    lw    $a3, 12($t0)
    lw    $t3, 16($t0)
    lw    $t4, 20($t0)
    sw    $t3, 16($sp)
    jalr  $t2
    sw    $t4, 20($sp)
    lw    $ra, 32($sp)
    nop
    jr    $ra
    addiu $sp, $sp, 40

# uint32_t ps1syscall(uint32_t number, uint32_t a1)
    .global ps1syscall
ps1syscall:
    syscall
    nop
    jr    $ra
    nop

# A breakpoint the kernel's handlers do not know: returns only if something handles it.
    .global do_break
do_break:
    break 0, 0
    jr    $ra
    nop

    .global do_overflow
do_overflow:
    lui   $t0, 0x7fff
    add   $t0, $t0, $t0
    jr    $ra
    nop

# uint32_t registers_survive(uint32_t loops): every register the kernel must keep across an interrupt is given a value, the CPU spins
# with interrupts on, and the result has bit n set for register n changed. $k0 and $k1 belong to the kernel; $sp is checked by returning.
    .global registers_survive
registers_survive:
    addiu $sp, $sp, -64
    sw    $ra, 0($sp)
    sw    $s0, 4($sp)
    sw    $s1, 8($sp)
    sw    $s2, 12($sp)
    sw    $s3, 16($sp)
    sw    $s4, 20($sp)
    sw    $s5, 24($sp)
    sw    $s6, 28($sp)
    sw    $s7, 32($sp)
    sw    $fp, 36($sp)
    sw    $gp, 40($sp)
    sw    $a0, 44($sp)
    li    $at, 0x0101
    li    $v0, 0x0202
    li    $v1, 0x0303
    li    $a1, 0x0505
    li    $a2, 0x0606
    li    $a3, 0x0707
    li    $t0, 0x0808
    li    $t1, 0x0909
    li    $t2, 0x0a0a
    li    $t3, 0x0b0b
    li    $t4, 0x0c0c
    li    $t5, 0x0d0d
    li    $t6, 0x0e0e
    li    $t7, 0x0f0f
    li    $s0, 0x1010
    li    $s1, 0x1111
    li    $s2, 0x1212
    li    $s3, 0x1313
    li    $s4, 0x1414
    li    $s5, 0x1515
    li    $s6, 0x1616
    li    $s7, 0x1717
    li    $t8, 0x1818
    li    $t9, 0x1919
    li    $gp, 0x1c1c
    li    $fp, 0x1e1e
    li    $ra, 0x1f1f
    mthi  $t0
    mtlo  $t1
1:  addiu $a0, $a0, -1
    bgtz  $a0, 1b
    nop
    move  $a0, $zero
    .macro expect reg, value, bit
    li    $k0, \value
    beq   \reg, $k0, 2f
    nop
    lui   $k0, ((1 << \bit) >> 16)
    ori   $k0, $k0, ((1 << \bit) & 0xffff)
    or    $a0, $a0, $k0
2:
    .endm
    # $k0 is used here only after the spin: an interrupt may clobber it at any time, so keep interrupts off for the compare.
    mfc0  $k1, $12
    nop
    li    $k0, -2
    and   $k0, $k1, $k0
    mtc0  $k0, $12
    nop
    expect $at, 0x0101, 1
    expect $v0, 0x0202, 2
    expect $v1, 0x0303, 3
    expect $a1, 0x0505, 5
    expect $a2, 0x0606, 6
    expect $a3, 0x0707, 7
    expect $t0, 0x0808, 8
    expect $t1, 0x0909, 9
    expect $t2, 0x0a0a, 10
    expect $t3, 0x0b0b, 11
    expect $t4, 0x0c0c, 12
    expect $t5, 0x0d0d, 13
    expect $t6, 0x0e0e, 14
    expect $t7, 0x0f0f, 15
    expect $s0, 0x1010, 16
    expect $s1, 0x1111, 17
    expect $s2, 0x1212, 18
    expect $s3, 0x1313, 19
    expect $s4, 0x1414, 20
    expect $s5, 0x1515, 21
    expect $s6, 0x1616, 22
    expect $s7, 0x1717, 23
    expect $t8, 0x1818, 24
    expect $t9, 0x1919, 25
    expect $gp, 0x1c1c, 28
    expect $fp, 0x1e1e, 30
    expect $ra, 0x1f1f, 31
    mfhi  $v0
    expect $v0, 0x0808, 26
    mflo  $v0
    expect $v0, 0x0909, 27
    mtc0  $k1, $12
    nop
    move  $v0, $a0
    lw    $ra, 0($sp)
    lw    $s0, 4($sp)
    lw    $s1, 8($sp)
    lw    $s2, 12($sp)
    lw    $s3, 16($sp)
    lw    $s4, 20($sp)
    lw    $s5, 24($sp)
    lw    $s6, 28($sp)
    lw    $s7, 32($sp)
    lw    $fp, 36($sp)
    lw    $gp, 40($sp)
    jr    $ra
    addiu $sp, $sp, 64

    # uint32_t bios_setjmp(uint32_t *buffer): A(13h) reached by a jump, not a call, so the buffer records the caller's own return address and stack.
    # A stub with a frame of its own would leave longjmp returning into a frame that has been used again since.
    .globl bios_setjmp
bios_setjmp:
    li    $t2, 0xa0
    jr    $t2
    li    $t1, 0x13
