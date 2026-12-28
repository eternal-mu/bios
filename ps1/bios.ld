/* SPDX-License-Identifier: MPL-2.0 */
/* One 512 KiB image in two parts (DESIGN.md): the ROM part runs from cached ROM (9FC00000h), the resident part is linked at 80000500h and
   copied there by the reset code. Objects under src/boot/, the code of src/io/ and src/reset.s are the ROM part; everything else is
   resident. */
OUTPUT_ARCH(mips)
ENTRY(_reset)

SECTIONS {
    .rom 0x9fc00000 : AT(0xbfc00000) {
        KEEP(*reset.s.o(.text.reset))
        . = 0x100; KEEP(*reset.s.o(.rom.header))
        . = 0x200; *reset.s.o(.text .text.*)
        */boot/*.o(.text .text.* .rodata .rodata.* .data .data.*)
        */io/*.o(.text .text.* .rodata .rodata.*) /* pads and cards: no writable data, no room in RAM */
        . = ALIGN(16);
    }
    __resident_load = LOADADDR(.rom) + SIZEOF(.rom);
    .resident 0x80000500 : AT(__resident_load) {
        __resident_start = .;
        KEEP(*vectors.s.o(.text.exception)) /* first: H, whose low byte must be 00h-7Fh */
        *vectors.s.o(.data.card_words)      /* early, so that the low half of X stays under 8000h */

        /* The block at P: offsets from ChangeClearPAD that programs write at and call. The linker refuses a
           piece that outgrows the room before the next. The reserved words hold zeros that nothing reads or runs. */
        . = ALIGN(16);
        patch_p = .;
        KEEP(*patch.s.o(.patch.p))
        . = patch_p + 0x3c8; KEEP(*patch.s.o(.patch.filter1))  /* 16 bytes of set-up, then the output filter's 4 words at P+3D8h */
        . = patch_p + 0x4d0; KEEP(*patch.s.o(.patch.filter2))  /* and at P+4E0h */
        . = patch_p + 0x594; patch_error_words = .; . += 44;   /* patch_pad_error_handling zeroes them */
        . = patch_p + 0x62c; KEEP(*patch.s.o(.patch.ack))      /* patch_no_pad_card_auto_ack zeroes its 9 words */
        . = patch_p + 0x7a0; KEEP(*patch.s.o(.patch.output))   /* SetPadOutput, which programs call */
        . = patch_p + 0x884; KEEP(*patch.s.o(.patch.enable))   /* SetPadEnableFlag, which programs call */
        . = patch_p + 0x894; KEEP(*patch.s.o(.patch.disable))  /* ClearPadEnableFlag */
        . = patch_p + 0x9c8; patch_delay_words = .; . += 20;   /* patch_card_specific_delay calls its routine from them */
        /* resident code up to the one word far from P that patch_card_info_step4 zeroes */
        *event.c.o(.text .text.*)
        *gpu.c.o(.text .text.*)
        *thread.c.o(.text .text.*)
        *timers.c.o(.text .text.*)
        *sort.c.o(.text .text.*)
        . = patch_p + 0x1988; patch_info_word = .; . += 4;

        *(.text .text.*)
        *(.rodata .rodata.* .rdata)
        *(.data .data.* .sdata)
        . = ALIGN(16);
        __resident_end = .;
    }
    .bss (NOLOAD) : ALIGN(16) {
        __bss_start = .;
        *(.sbss .bss .bss.* .scommon COMMON)
        . = ALIGN(16);
        __bss_end = .;
    }
    /DISCARD/ : { *(.MIPS.abiflags) *(.reginfo) *(.pdr) *(.gnu.attributes) *(.comment) *(.note.*) }

    /* The Japanese glyphs where psx-spx places the two 16x15 sets, BFC66000h and (524 glyphs on) BFC69D68h; their licence text after the resident
       image's load copy. */
    .fontnotice (__resident_load + SIZEOF(.resident)) : AT(__resident_load + SIZEOF(.resident)) {
        KEEP(*(.romdata.notice))
    }
    .kanji 0xbfc66000 : AT(0xbfc66000) {
        KEEP(*(.romdata.kanji))
    }

    _reset = 0xbfc00000;
    __vector_80 = 0x80; __vector_a0 = 0xa0; __vector_b0 = 0xb0; __vector_c0 = 0xc0; /* physical, as pins.toml has them */
    __boot_stack = 0x8000cff0;
    __exception_stack = 0x8000def0;
    ASSERT(__bss_end <= 0x8000c000, "the resident part does not fit below the stacks")
    ASSERT(__bss_end + 0x700 <= 0x8000c000, "no room for the boot picture's ground list above the resident part (picture.c)")

    /* What programs that patch the kernel write into: checked here, so that no later change moves it unseen. */
    ASSERT((exception_entry & 0xff) < 0x80, "H: the low byte must be 00h-7Fh")
    ASSERT((exception_entry + 0x8000) >> 16 == 0x8000, "H: the byte at 80h, the low byte of the vector's upper half, must stay 00h")
    ASSERT(exception_unused == exception_entry + 0x20 && exception_unused == 0x80000520, "a program writes 80000520h: the word there is set aside")
    ASSERT(exception_gte == exception_entry + 0x38, "the replaceable block is 14 words")
    ASSERT(exception_card_slot == exception_entry + 0x70, "the card slot is at H+70h")
    ASSERT(exception_slot2 == exception_entry + 0x80, "the second slot is at H+80h")
    ASSERT(exception_saves == exception_entry + 0x90, "the second slot is 4 words")
    ASSERT((card_words & 3) == 0 && (card_words & 0xffff) >= 0x500 && (card_words & 0xffff) < 0x8000, "X: the two halves must add as unsigned")
    ASSERT(ChangeClearPAD == patch_p, "P is ChangeClearPAD itself")
    ASSERT(patch_error_words == ChangeClearPAD + 0x594, "11 reserved words at P+594h")
    ASSERT(patch_filter_first_words == ChangeClearPAD + 0x3d8, "the output filter for the first byte is at P+3D8h")
    ASSERT(patch_filter_second_words == ChangeClearPAD + 0x4e0, "the output filter for the second byte is at P+4E0h")
    ASSERT(SetPadOutput == ChangeClearPAD + 0x7a0, "SetPadOutput is at P+7A0h")
    ASSERT(patch_acknowledge == ChangeClearPAD + 0x62c && patch_acknowledge_end == ChangeClearPAD + 0x650, "the acknowledge is 9 words at P+62Ch")
    ASSERT(SetPadEnableFlag == ChangeClearPAD + 0x884, "SetPadEnableFlag is at P+884h")
    ASSERT(ClearPadEnableFlag == ChangeClearPAD + 0x894, "ClearPadEnableFlag is at P+894h")
    ASSERT(patch_delay_words == ChangeClearPAD + 0x9c8, "5 reserved words at P+9C8h")
    ASSERT(patch_info_word == ChangeClearPAD + 0x1988, "a reserved word at P+1988h")
    ASSERT((config_record & 0xf) == 0, "GetConf's loads of the configuration record share one upper half")
    ASSERT(__exception_stack <= 0x8000df80 && __boot_stack < 0x8000df80, "DF80h-DFFFh is the programs' to write")
    ASSERT(card_words >= 0x80000500 && card_words + 0x40 <= 0x8000df80, "X: a block in kernel RAM, clear of DF80h-DFFFh")
}
