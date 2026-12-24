# SPDX-License-Identifier: MPL-2.0
# A(43h) Exec(header, a0, a1) (psx-spx): s0, gp, fp, sp and ra are kept in the header while the program runs; 1 when it returns.
    .set noreorder
    .text
    .global exe_exec
exe_exec:
    sw    $s0, 0x28($a0)
    sw    $gp, 0x2c($a0)
    sw    $fp, 0x30($a0)
    sw    $sp, 0x34($a0)
    sw    $ra, 0x38($a0)
    move  $s0, $a0
    lw    $t0, 0x18($s0)            # memfill: start and length
    lw    $t1, 0x1c($s0)
    nop
1:  beqz  $t1, 2f
    nop
    sb    $zero, 0($t0)
    addiu $t0, $t0, 1
    b     1b
    addiu $t1, $t1, -1
2:  lw    $t0, 0x20($s0)            # stack base; 0 leaves the stack as it is
    lw    $t1, 0x24($s0)
    beqz  $t0, 3f
    nop
    addu  $sp, $t0, $t1
    move  $fp, $sp
3:  lw    $gp, 4($s0)
    lw    $t0, 0($s0)
    move  $a0, $a1
    jalr  $t0
    move  $a1, $a2
    lw    $ra, 0x38($s0)
    lw    $sp, 0x34($s0)
    lw    $fp, 0x30($s0)
    lw    $gp, 0x2c($s0)
    lw    $s0, 0x28($s0)
    li    $v0, 1
    jr    $ra
    nop
