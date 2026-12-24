/* SPDX-License-Identifier: MPL-2.0 */
ENTRY(start)
SECTIONS { . = 0x06004000; .start : { *(.start) *(.text .text.*) *(.rodata .rodata.*) *(.data .data.*) *(.bss .bss.* COMMON) } }
