/* SPDX-License-Identifier: MPL-2.0
 * Open Saturn BIOS: one 512 KiB image at address 0 of the master SH-2. The table of start and manual-reset words, then the exception
 * vectors (section .vectors, 0x400 bytes), then code and data; the image is padded with 0xFF to its full size. */
OUTPUT_FORMAT(binary)
MEMORY { rom (rx) : ORIGIN = 0x00000000, LENGTH = 0x80000 }
SECTIONS
{
  .vectors 0x00000000 : { *(.vectors) } > rom
  .text    0x00000400 : { *(.text .text.*) *(.rodata .rodata.*) } > rom
  .pad     0x0007FFFF : { BYTE(0xFF) } > rom
  .nodata 0x06000000 : { *(.data .data.* .bss .bss.* COMMON) }
  /DISCARD/ : { *(.comment .note*) }
}
ASSERT(SIZEOF(.nodata) == 0, "the image has no .data or .bss: keep state at a fixed work-RAM address (hw.h)")
