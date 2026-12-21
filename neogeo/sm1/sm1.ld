/* SPDX-License-Identifier: MPL-2.0
 * reliaBIOS Neo Geo sm1: the static Z80 code area $0000-$7FFF. build.sh pads the binary to 128 KiB with $FF. Vectors at $0000, $0038, $0066; code follows from $0100. */
OUTPUT_FORMAT(binary)
MEMORY { rom (rx) : ORIGIN = 0x0000, LENGTH = 0x8000 }
SECTIONS
{
  .vect  0x0000 : { *(.vect) } > rom
  .text  0x0100 : { *(.text .text.*) *(.rodata .rodata.*) } > rom
  /DISCARD/ : { *(.data .bss .comment .note*) }
}
