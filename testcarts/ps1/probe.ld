/* SPDX-License-Identifier: MPL-2.0 */
/* The probe: one segment at the load address ps1layout.py gives, padded to the 2 KiB a PS-EXE is loaded in. */
OUTPUT_ARCH(mips)
ENTRY(_start)
SECTIONS {
    . = 0x80010000;
    .text : { *(.text.start) *(.text .text.*) *(.rodata .rodata.* .rdata) *(.data .data.* .sdata) . = ALIGN(2048); }
    .bss (NOLOAD) : { __bss_start = .; *(.sbss .bss .bss.* COMMON) . = ALIGN(4); __bss_end = .; }
    /DISCARD/ : { *(.MIPS.abiflags) *(.reginfo) *(.pdr) *(.gnu.attributes) *(.comment) *(.note.*) }
}
