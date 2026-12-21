/* SPDX-License-Identifier: MPL-2.0
 * Open Neo Geo BIOS: 128 KiB image; the vector table at 0, the region word and BIOS call table at $400, code after. */
OUTPUT_FORMAT(binary)
MEMORY { rom (rx) : ORIGIN = 0xC00000, LENGTH = 0x20000 }
SECTIONS
{
  .vectors   0xC00000 : { *(.vectors) } > rom
  .calltable 0xC00400 : { *(.calltable) } > rom
  .text      0xC00500 : { *(.text .text.*) *(.rodata .rodata.*) } > rom
  .pad       0xC1FFFF : { BYTE(0xFF) } > rom
  /DISCARD/ : { *(.data .bss .comment .note*) }
}
