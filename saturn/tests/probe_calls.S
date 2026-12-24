! SPDX-License-Identifier: MPL-2.0
! A first-read program for test_boot.py: what the test disc does not exercise. It registers a V-Blank-In function through SYS_SETUINT
! and lets interrupts in (the SCU routine must run it and put every register back), starts the slave through SYS_SETSINT(0x94) and SSHON, then
! calls SYS_EXECDMP, which must not return. Loaded at 0x06004000, the address the test disc's initial program jumps to.
! Results, eight words at 0x060A0000 (read by the host): calls of the function, slave mark, slave VBR, slave SP, SR inside the function,
! 1 when the registers survived, 1 when SYS_EXECDMP returned, last step reached.
    .equ    RESULT,     0x260A0000
    .equ    FRAMES,     60

    .section .start, "ax"
    .align 2
    .global start
start:
    bra     begin
    nop
    .long   0, 0                        ! build_disc.py writes the length and word sum here
begin:
    mov.l   .Lsr_masked,r0
    ldc     r0,sr
    mov.l   .Lresult,r14
    mov     #0,r0
    .irp    off,0,4,8,12,16,20,24,28
    mov.l   r0,@(\off,r14)
    .endr

    mov.l   .Lslot_scu_set,r1
    mov.l   @r1,r1
    mov     #0x40,r4
    mov.l   .Lhandler,r5
    jsr     @r1
    nop
    mov.l   .Lslot_mask_chg,r1
    mov.l   @r1,r1
    mov     #-2,r4                      ! let V-Blank-In through: stored = stored AND ~1
    mov     #0,r5
    jsr     @r1
    nop

    ! patterns in the registers an interrupt must give back
    mov.l   .Lpat,r0
    lds     r0,mach
    lds     r0,macl
    lds     r0,pr
    ldc     r0,gbr
    mov     #1,r1
    mov     #2,r2
    mov     #3,r3
    mov     #4,r4
    mov     #5,r5
    mov     #6,r6
    mov     #7,r7
    mov     #8,r8
    mov     #9,r9
    mov     #10,r10
    mov     #11,r11
    mov     #12,r12
    mov     #13,r13
    mov     #0,r0
    ldc     r0,sr                       ! interrupts on
1:  mov.l   @r14,r0
    cmp/hs  r13,r0                      ! 13 calls before the registers are looked at
    bf      1b
    mov.l   .Lsr_masked,r0
    ldc     r0,sr

    .irp    n,1,2,3,4,5,6,7,8,9,10,11,12,13
    mov     #\n,r0
    cmp/eq  r0,r\n
    bf      2f
    .endr
    mov.l   .Lpat,r1
    sts     mach,r0
    cmp/eq  r1,r0
    bf      2f
    sts     macl,r0
    cmp/eq  r1,r0
    bf      2f
    sts     pr,r0
    cmp/eq  r1,r0
    bf      2f
    stc     gbr,r0
    cmp/eq  r1,r0
    bf      2f
    mov     #1,r0
    mov.l   r0,@(20,r14)
2:  mov     #0,r0
    ldc     r0,sr
3:  mov.l   @r14,r0
    mov     #FRAMES,r1
    cmp/hs  r1,r0
    bf      3b
    mov.l   .Lsr_masked,r0
    ldc     r0,sr
    mov     #1,r0
    mov.l   r0,@(28,r14)

    ! the slave: its entry at vector 0x94, then SSHON
    mov.l   .Lslot_cpu_set,r1
    mov.l   @r1,r1
    mov.w   .Lv94,r4
    extu.b  r4,r4
    mov.l   .Lslave,r5
    jsr     @r1
    nop
    mov.l   .Lsf,r1
4:  mov.b   @r1,r0
    tst     #1,r0
    bf      4b
    mov     #1,r0
    mov.b   r0,@r1
    mov.l   .Lcomreg,r2
    mov     #2,r0                       ! SSHON
    mov.b   r0,@r2
5:  mov.l   @(4,r14),r0
    tst     r0,r0
    bt      5b
    mov     #2,r0
    mov.l   r0,@(28,r14)

    mov.l   .Lslot_cd,r1
    mov.l   @r1,r1
    jsr     @r1
    nop
    mov     #1,r0
    mov.l   r0,@(24,r14)
6:  bra     6b
    nop

! The registered function: counts, notes its SR, and spoils every register a C function may spoil.
handler:
    mov.l   .Lresult,r1
    stc     sr,r0
    mov.l   r0,@(16,r1)
    mov.l   @r1,r0
    add     #1,r0
    mov.l   r0,@r1
    mov     #-1,r0
    mov     r0,r2
    mov     r0,r3
    mov     r0,r4
    mov     r0,r5
    mov     r0,r6
    mov     r0,r7
    lds     r0,mach
    lds     r0,macl
    ldc     r0,gbr
    rts
    nop

slave_main:
    mov.l   .Lresult,r1
    stc     vbr,r0
    mov.l   r0,@(8,r1)
    mov.l   r15,@(12,r1)
    mov.l   .Lpat,r0
    mov.l   r0,@(4,r1)
7:  bra     7b
    nop

    .align 2
.Lsr_masked:    .long 0x000000F0
.Lresult:       .long RESULT
.Lslot_scu_set: .long 0x06000300
.Lslot_cpu_set: .long 0x06000310
.Lslot_mask_chg: .long 0x06000344
.Lslot_cd:      .long 0x0600026C
.Lhandler:      .long handler
.Lslave:        .long slave_main
.Lpat:          .long 0x5A5A5A5A
.Lsf:           .long 0x20100063
.Lcomreg:       .long 0x2010001F
.Lv94:          .word 0x0094
