# SPDX-License-Identifier: MPL-2.0
# Coprocessor 2 on, with the screen offset, projection distance and depth scales a program finds.
    .set noreorder
    .text
    .global gte_start
gte_start:
    mfc0  $t0, $12
    lui   $t1, 0x4000
    or    $t0, $t0, $t1
    mtc0  $t0, $12
    nop
    nop
    lui   $t0, 0x0140
    ctc2  $t0, $24                  # OFX
    lui   $t0, 0x00f0
    ctc2  $t0, $25                  # OFY
    li    $t0, 0x400
    ctc2  $t0, $26                  # H
    li    $t0, 0x155
    ctc2  $t0, $29                  # ZSF3
    li    $t0, 0x100
    ctc2  $t0, $30                  # ZSF4
    nop
    jr    $ra
    nop
