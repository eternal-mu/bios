/* SPDX-License-Identifier: MPL-2.0 */
/* Two images in one link: the initial program (IP_ADDR) and the first-read program (FIRST_READ). build.sh cuts them with objcopy. */
INCLUDE layout.ld
ENTRY(_start_marker)
SECTIONS
{
  . = IP_ADDR;
  .ip : { *(.ip) }
  . = FIRST_READ;
  __fr_start = .;
  .start : { *(.start) }
  .text : { *(.text .text.*) *(.rodata .rodata.*) }
  .data : { *(.data .data.*) }
  . = ALIGN(4);
  __fr_end = .;
}
_start_marker = IP_ADDR;
