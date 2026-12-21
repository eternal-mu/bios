/* SPDX-License-Identifier: MPL-2.0
 * coleco-calltest: 8 KiB cartridge at $8000. Header, code, then the patchable case block at $9F00, $FF fill to $9FFF. */
OUTPUT_FORMAT(binary)
MEMORY { rom (rx) : ORIGIN = 0x8000, LENGTH = 0x2000 }
SECTIONS
{
  .hdr  0x8000 : { *(.hdr) } > rom
  .text 0x8100 : { *(.text .text.*) } > rom
  .case 0x9F00 : { *(.case) } > rom
  .pad  0x9FFF : { BYTE(0xFF) } > rom
  /DISCARD/ : { *(.data .bss .comment .note*) }
}
