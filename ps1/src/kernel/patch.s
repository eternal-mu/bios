# SPDX-License-Identifier: MPL-2.0
# The pad handler's pieces at fixed places from P, the address of B(5Bh) ChangeClearPAD, which programs write into.
# Each sits in a section of its own that bios.ld places; the rest of the handler is in ROM (src/io) and calls them. The C convention, no gp.
    .set noreorder
    .set noat

# int ChangeClearPAD(int flag): the flag it replaces. This is P.
    .section .patch.p, "ax", @progbits
    .global ChangeClearPAD
ChangeClearPAD:
    lui   $v1, %hi(pad_acknowledge)
    lw    $v0, %lo(pad_acknowledge)($v1)
    jr    $ra
    sw    $a0, %lo(pad_acknowledge)($v1)

# P+62Ch: the whole of the vertical blank acknowledge, 9 words the pad handler calls; a program zeroes them and nothing is acknowledged. The
# return is behind them.
    .section .patch.ack, "ax", @progbits
    .global patch_acknowledge, patch_acknowledge_end
patch_acknowledge:
    lui   $v0, %hi(pad_acknowledge)
    lw    $v0, %lo(pad_acknowledge)($v0)
    lui   $v1, 0x1f80
    beqz  $v0, patch_acknowledge_end
    addiu $v0, $zero, -2            # every other interrupt's bit left as it is
    sw    $v0, 0x1070($v1)          # I_STAT
    nop
    nop
    nop
patch_acknowledge_end:
    jr    $ra
    nop

# P+884h: SetPadEnableFlag, the vertical blank reads the pads into the program's buffers again. 16 bytes.
    .section .patch.enable, "ax", @progbits
    .global SetPadEnableFlag
SetPadEnableFlag:
    lui   $v0, %hi(pad_enabled)
    addiu $v1, $zero, 1
    jr    $ra
    sw    $v1, %lo(pad_enabled)($v0)

# P+894h: ClearPadEnableFlag, it stops doing so; the card part goes on.
    .section .patch.disable, "ax", @progbits
    .global ClearPadEnableFlag
ClearPadEnableFlag:
    lui   $v0, %hi(pad_enabled)
    jr    $ra
    sw    $zero, %lo(pad_enabled)($v0)

# P+3D8h and P+4E0h: the output filter, 4 words a byte of the buffer passes on its way to the pad, for the first and the second byte of each
# halfword. In: v0 the byte, s5 all ones while output is on for this poll, else 0. Out: v0, here 1 when both are non-zero; a program makes it
# v0 AND s5. Each is uint8_t (uint32_t byte, uint32_t on); what runs before the 4 words sets s5 up and leaves no load pending.
    .macro output_filter name, section
    .section \section, "ax", @progbits
    .global \name, \name\()_words
\name:
    addiu $sp, $sp, -8
    sw    $s5, 0($sp)
    move  $s5, $a1
    move  $v0, $a0
\name\()_words:
    sltu  $v0, $zero, $v0
    and   $v0, $v0, $s5
    nop
    nop
    lw    $s5, 0($sp)
    jr    $ra
    addiu $sp, $sp, 8
    .endm
    output_filter patch_filter_first, .patch.filter1
    output_filter patch_filter_second, .patch.filter2

# P+7A0h: SetPadOutput(buf1, len1, buf2, len2), the buffers whose bytes are sent to the pads; the lengths are ignored.
    .section .patch.output, "ax", @progbits
    .global SetPadOutput
SetPadOutput:
    lui   $v0, %hi(pad_output)
    addiu $v0, $v0, %lo(pad_output)
    sw    $a0, 0($v0)
    jr    $ra
    sw    $a2, 4($v0)
