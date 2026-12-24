# SPDX-License-Identifier: MPL-2.0
# The parts that cannot be C: the four-instruction vectors, the call dispatchers, saving and restoring a thread's registers around an
# exception (into its TCB, psx-spx "Thread Control Blocks"), the syscalls, setjmp/longjmp and the cache flush.
    .set noreorder
    .set noat

    .text

# ---- vectors: copied to 80h, A0h, B0h, C0h ----
    .macro vector name, target
    .global \name
\name:
    lui   $k0, %hi(\target)
    addiu $k0, $k0, %lo(\target)
    jr    $k0
    nop
    .endm
    vector vector_exception, exception_entry
    .macro callvector name, target
    .global \name
\name:
    lui   $t0, %hi(\target)
    addiu $t0, $t0, %lo(\target)
    jr    $t0
    nop
    .endm
    callvector vector_a, dispatch_a
    callvector vector_b, dispatch_b
    callvector vector_c, dispatch_c

# ---- dispatch: the number is in t1; a0-a3, the stack and ra are the callee's ----
dispatch_a:
    sltiu $t0, $t1, 0xc0
    beqz  $t0, call_null
    sll   $t0, $t1, 2
    lui   $at, 0x8000
    addu  $t0, $t0, $at
    lw    $t0, 0x200($t0)
    nop
    jr    $t0
    nop
dispatch_c:
    sltiu $t0, $t1, 0x80
    bnez  $t0, 1f
    nop
    addiu $t1, $t1, -0x80           # C(80h+n) is B(n)
    b     dispatch_b
    nop
1:  sltiu $t0, $t1, 0x1e
    beqz  $t0, call_null
    sll   $t0, $t1, 2
    lui   $at, %hi(kernel_c_table)
    addu  $at, $at, $t0
    lw    $t0, %lo(kernel_c_table)($at)
    nop
    jr    $t0
    nop
dispatch_b:
    sltiu $t0, $t1, 0x5e
    beqz  $t0, call_null
    sll   $t0, $t1, 2
    lui   $at, %hi(kernel_b_table)
    addu  $at, $at, $t0
    lw    $t0, %lo(kernel_b_table)($at)
    nop
    jr    $t0
    nop
call_null:                          # documented as a jump to address 0; returning is the harmless form
    jr    $ra
    move  $v0, $zero

# The slot nothing has filled: records table and number (t1 is still the dispatcher's), returns 0.
    .macro stub name, table
    .global \name
\name:
    li    $a0, \table
    lui   $t0, %hi(kernel_stub)
    addiu $t0, $t0, %lo(kernel_stub)
    jr    $t0
    move  $a1, $t1
    .endm
    stub  stub_a, 0xa0
    stub  stub_b, 0xb0
    stub  stub_c, 0xc0

# ---- the card slot's words: a program computes X, the address they load, from the two halves ----
    .macro load_card_words
    lui   $v0, %hi(card_words)      # bios.ld keeps the low half under 8000h, so that the two halves add as unsigned
    ori   $v0, $v0, %lo(card_words)
    .endm

# X: a block in RAM that nothing here reads or runs, for what early_card_irq_patch writes at X+28h..3Fh.
    .section .data.card_words, "aw", @progbits
    .balign 16
    .global card_words
card_words:
    .space 64

# What InitCARD2 puts back into the slot.
    .section .rodata.card_slot_template, "a", @progbits
    .balign 4
    .global card_slot_template
card_slot_template:
    load_card_words

# ---- exception entry and exit ----
# H, where the vector jumps and C(06h) points: programs write into this code, so every offset is fixed (.org refuses to
# move backwards, bios.ld checks the labels). k0 is the only register that may be changed before it is saved.
    .section .text.exception, "ax", @progbits
    .global exception_entry, exception_unused, exception_gte, exception_card_slot, exception_slot2, exception_saves
exception_entry:
    # +00h: 14 words a program may replace as one block. It leaves k0 = the thread block + 8, at, v0, v1, ra saved, v0 = cause.
    lw    $k0, 0x108($zero)         # the process block: points to the current TCB
    nop
    lw    $k0, 0($k0)
    nop
    addiu $k0, $k0, 8               # reg[n] is at 4n from here
    sw    $at, 0x04($k0)
    b     1f                        # over +20h, 80000520h: a program writes that word in play
    sw    $v0, 0x08($k0)
exception_unused:
    .word 0                         # +20h: nothing of the kernel's runs or reads it
1:  sw    $v1, 0x0c($k0)
    sw    $ra, 0x7c($k0)            # +28h: not AF410004h, so a check-then-write patch finds no match
    mfc0  $v0, $13

    .org  exception_entry + 0x38
exception_gte:                      # relies on the block's k0, v0 and four saves only; uses at, v0, v1, ra
    mfc0  $at, $14                  # EPC
    andi  $v1, $v0, 0x7c            # an interrupt that lands on a GTE command: the command has run, step over it
    bnez  $v1, 1f
    sw    $v0, 0x90($k0)            # cause
    lw    $v1, 0($at)
    addiu $ra, $zero, 0x25
    srl   $v1, $v1, 25
    bne   $v1, $ra, 1f
    nop
    addiu $at, $at, 4
1:  sw    $at, 0x80($k0)            # the PC to come back to

    .org  exception_entry + 0x70
exception_card_slot:                # +70h: 3 words run on every exception, a program's to write; +7Ch: the delay slot of a call at +78h
    load_card_words
    nop
    nop

    .org  exception_entry + 0x80
exception_slot2:                    # +80h: 4 words, the same; a routine called from either slot keeps all but at, v0, v1, ra

    .org  exception_entry + 0x90
exception_saves:                    # everything else; nothing held in at, v0, v1, a0-a3, t0-t9 or ra across the slots is relied on
    lw    $k0, 0x108($zero)
    mfhi  $v0
    lw    $k0, 0($k0)
    mflo  $v1
    .irp n, 4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,27,28,29,30
    sw    $\n, 8+4*\n($k0)
    .endr
    sw    $v0, 0x8c($k0)
    sw    $v1, 0x90($k0)
    mfc0  $v0, $12
    mfc0  $s3, $13                  # the cause as it was: a handler's own syscall would change the register
    move  $gp, $zero                # what runs from here does not see the program's
    sw    $v0, 0x94($k0)
    lui   $sp, %hi(__exception_stack - 16)
    addiu $sp, $sp, %lo(__exception_stack - 16)
    # The four priority chains (the heads 8 bytes apart, from the address at 100h), each element's verifier and then, for a non-zero answer,
    # its handler. Here and not in C: every saved register is free, and a compiler would save them a second time on every interrupt.
    move  $s2, $zero                # the head's offset
1:  lw    $v0, 0x100($zero)
    nop
    addu  $v0, $v0, $s2
    lw    $s0, 0($v0)
    nop
2:  beqz  $s0, 4f
    nop
    lw    $v0, 8($s0)               # the verifier
    lw    $s1, 0($s0)               # the next element, read before anything can take this one off
    beqz  $v0, 3f
    nop
    jalr  $v0
    nop
    beqz  $v0, 3f
    move  $a0, $v0
    lw    $v0, 4($s0)               # the handler
    nop
    beqz  $v0, 3f
    nop
    jalr  $v0
    nop
3:  b     2b
    move  $s0, $s1
4:  addiu $s2, $s2, 8
    sltiu $v0, $s2, 32
    bnez  $v0, 1b
    nop
    jal   exception_finish          # never comes back
    move  $a0, $s3

# B(17h) ReturnFromException: the current TCB's registers, SR and PC.
    .global ReturnFromException
ReturnFromException:
    mtc0  $zero, $12                # no interrupt while the registers are being put back
    nop
    lw    $k0, 0x108($zero)
    nop
    lw    $k0, 0($k0)
    nop
    lw    $v0, 0x8c($k0)
    lw    $v1, 0x90($k0)
    mthi  $v0
    mtlo  $v1
    lw    $v0, 0x94($k0)
    nop
    mtc0  $v0, $12                  # as saved at entry: interrupts still off until the rfe
    .irp n, 1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,27,28,29,30,31
    lw    $\n, 8+4*\n($k0)
    .endr
    lw    $k0, 0x88($k0)
    nop
    jr    $k0
    rfe

    .text
# ---- syscalls ----
    .global EnterCriticalSection
EnterCriticalSection:
    li    $a0, 1
    syscall
    nop
    jr    $ra
    nop
    .global ExitCriticalSection
ExitCriticalSection:
    li    $a0, 2
    syscall
    nop
    jr    $ra
    nop
# int change_thread_syscall(Tcb *next): SYS(03h); returns 1 when this thread is switched back to.
    .global change_thread_syscall
change_thread_syscall:
    move  $a1, $a0
    li    $a0, 3
    syscall
    nop
    jr    $ra
    nop

# ---- A(9Dh) GetConf(&events, &threads, &stack_top): a program reads the record's address out of the first two instructions, a load-upper
# and a word load which together give the record + 8 ----
    .global GetConf
GetConf:
    lui   $v0, %hi(config_record + 8)
    lw    $v0, %lo(config_record + 8)($v0)
    lui   $v1, %hi(config_record)
    sw    $v0, 0($a2)
    lw    $v0, %lo(config_record)($v1)
    lw    $v1, %lo(config_record + 4)($v1)
    sw    $v0, 0($a1)
    jr    $ra
    sw    $v1, 0($a0)

# ---- A(3Fh) printf: the arguments made one row of words; the count is also left at the caller's sp - 24h ----
    .global printf_entry
printf_entry:
    sw    $a0, 0($sp)
    sw    $a1, 4($sp)
    sw    $a2, 8($sp)
    sw    $a3, 12($sp)
    addiu $sp, $sp, -32
    sw    $ra, 28($sp)
    jal   printf_core
    addiu $a1, $sp, 36
    lw    $ra, 28($sp)
    addiu $sp, $sp, 32
    jr    $ra
    sw    $v0, -0x24($sp)

# ---- A(13h) setjmp, A(14h) longjmp: ra, sp, fp, s0-s7, gp ----
    .global bios_setjmp
bios_setjmp:
    sw    $ra, 0($a0)
    sw    $sp, 4($a0)
    sw    $fp, 8($a0)
    .irp n, 0,1,2,3,4,5,6,7
    sw    $s\n, 12+4*\n($a0)
    .endr
    sw    $gp, 44($a0)
    jr    $ra
    move  $v0, $zero

    .global bios_longjmp
bios_longjmp:
    lw    $ra, 0($a0)
    lw    $sp, 4($a0)
    lw    $fp, 8($a0)
    .irp n, 0,1,2,3,4,5,6,7
    lw    $s\n, 12+4*\n($a0)
    .endr
    lw    $gp, 44($a0)
    jr    $ra
    move  $v0, $a1

# ---- A(44h) FlushCache: tags and words of the instruction cache cleared (psx-spx, "FFFE0130h"), run uncached ----
# The clearing is in ROM (reset.s) and is reached at its ROM address. A recompiler may take a register jump in RAM as one within the same
# segment, so the uncached copy of a routine in RAM is out of reach.
    .global FlushCache
FlushCache:
    lui   $t0, %hi(flush_rom + 0x20000000)      # 9FCxxxxxh -> BFCxxxxxh
    addiu $t0, $t0, %lo(flush_rom + 0x20000000)
    jr    $t0
    nop

# void tty_putchar(int c): through B(3Dh) as a program would, so a patched entry or a debugger sees the character
    .global tty_putchar
tty_putchar:
    li    $t1, 0x3d
    li    $t2, 0x800000b0          # the vector in this code's own segment
    jr    $t2
    nop
