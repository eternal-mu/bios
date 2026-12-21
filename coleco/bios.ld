/* SPDX-License-Identifier: MPL-2.0
 * reliaBIOS ColecoVision OS-7 replacement: 8 KiB image at $0000. Vectors and data bytes at $0000, fixed-address entry points from $00FC, code from $0B00, the jump table at $1F61 to $1FFF. */
OUTPUT_FORMAT(binary)
MEMORY { rom (rx) : ORIGIN = 0x0000, LENGTH = 0x2000 }
SECTIONS
{
  .vect  0x0000 : { *(.vect) } > rom
  .fx1 0x00FC : { *(.fx1) } > rom
  .fx2 0x012F : { *(.fx2) } > rom
  .fx3 0x0190 : { *(.fx3) } > rom
  .fx4 0x01D5 : { *(.fx4) } > rom
  .fx5 0x02EE : { *(.fx5) } > rom
  .fx6 0x07E8 : { *(.fx6) } > rom
  .fx7 0x080B : { *(.fx7) } > rom
  .fx8 0x0898 : { *(.fx8) } > rom
  .fx9 0x08C0 : { *(.fx9) } > rom
  .fx10 0x0AE0 : { *(.fx10) } > rom
  .gap4  0x006E : { *(.gap4) } > rom
  .gap5  0x00FF : { *(.gap5) } > rom
  .gap6  0x0132 : { *(.gap6) } > rom
  .gap3  0x01D8 : { *(.gap3) } > rom
  .gap7  0x07EB : { *(.gap7) } > rom
  .gap8  0x080E : { *(.gap8) } > rom
  .gap9  0x089B : { *(.gap9) } > rom
  .gap1  0x02F1 : { *(.gap1) } > rom
  .gap2  0x08C3 : { *(.gap2) } > rom
  .text  0x0B00 : { *(.text .text.*) *(.rodata .rodata.*) } > rom
  .ctab  0x1F61 : { *(.ctab) } > rom
  /DISCARD/ : { *(.data .bss .comment .note*) }
}
ASSERT(SIZEOF(.gap4) <= 0x8E, "gap4 overflows into FREQ_SWEEP at $00FC")
ASSERT(SIZEOF(.gap5) <= 0x30, "gap5 overflows into ATN_SWEEP at $012F")
ASSERT(SIZEOF(.gap6) <= 0x5E, "gap6 overflows into DECLSN at $0190")
ASSERT(SIZEOF(.gap3) <= 0x116, "gap3 overflows into EFXOVER at $02EE")
ASSERT(SIZEOF(.gap7) <= 0x20, "gap7 overflows into PUT_FRAME at $080B")
ASSERT(SIZEOF(.gap8) <= 0x8A, "gap8 overflows into GET_BKGRND at $0898")
ASSERT(SIZEOF(.gap9) <= 0x25, "gap9 overflows into CALC_OFFSET at $08C0")
ASSERT(SIZEOF(.gap1) <= 0x4F7, "gap1 overflows into PX_TO_PTRN_POS at $07E8")
ASSERT(SIZEOF(.gap2) <= 0x21D, "gap2 overflows into PM2 at $0AE0")

