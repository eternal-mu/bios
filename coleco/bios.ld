/* SPDX-License-Identifier: MPL-2.0
 * reliaBIOS ColecoVision OS-7 replacement: 8 KiB image at $0000. Vectors and data bytes at $0000, RAND_GEN at $003B, fixed-address entry points from $00FC, code in the segments .tA to .tN from $0B00 (split around the direct-entry stubs, which sit at fixed routine addresses), the jump table at $1F61 to $1FFF. Code left in .text lands in .tA. */
OUTPUT_FORMAT(binary)
MEMORY { rom (rx) : ORIGIN = 0x0000, LENGTH = 0x2000 }
SECTIONS
{
  .vect  0x0000 : { *(.vect) } > rom
  .rand  0x003B : { *(.rand) } > rom
  .rand2 0x0052 : { *(.rand2) } > rom
  .vect2 0x0066 : { *(.vect2) } > rom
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
  .gap5  0x0101 : { *(.gap5) } > rom
  .gap6  0x0132 : { *(.gap6) } > rom
  .gap3  0x01D8 : { *(.gap3) } > rom
  .gap3b 0x0216 : { *(.gap3b) } > rom
  .gap3c 0x023E : { *(.gap3c) } > rom
  .gap7  0x07EB : { *(.gap7) } > rom
  .gap8  0x080E : { *(.gap8) } > rom
  .gap9  0x089B : { *(.gap9) } > rom
  .gap1  0x02F1 : { *(.gap1) } > rom
  .gap2  0x08C3 : { *(.gap2) } > rom
  .tA 0x0B00 : { *(.tA) *(.text .text.*) *(.rodata .rodata.*) } > rom
  .tB 0x1108 : { *(.tB) } > rom
  .tC 0x114D : { *(.tC) } > rom
  .tD 0x118E : { *(.tD) } > rom
  .tE 0x18D7 : { *(.tE) } > rom
  .tF 0x18EC : { *(.tF) } > rom
  .tG 0x18FA : { *(.tG) } > rom
  .e1968 0x1968 : { *(.e1968) } > rom
  .e196B 0x196B : { *(.e196B) } > rom
  .e196E 0x196E : { *(.e196E) } > rom
  .tH 0x1979 : { *(.tH) } > rom
  .tI 0x1AEE : { *(.tI) } > rom
  .tJ 0x1C2A : { *(.tJ) } > rom
  .tK 0x1C52 : { *(.tK) } > rom
  .tL 0x1CCD : { *(.tL) } > rom
  .tM 0x1D04 : { *(.tM) } > rom
  .tN 0x1D41 : { *(.tN) } > rom
  .e0213 0x0213 : { *(.e0213) } > rom
  .e023B 0x023B : { *(.e023B) } > rom
  .e1105 0x1105 : { *(.e1105) } > rom
  .e114A 0x114A : { *(.e114A) } > rom
  .e118B 0x118B : { *(.e118B) } > rom
  .e18D4 0x18D4 : { *(.e18D4) } > rom
  .e18E9 0x18E9 : { *(.e18E9) } > rom
  .e18F7 0x18F7 : { *(.e18F7) } > rom
  .e1AE1 0x1AE1 : { *(.e1AE1) } > rom
  .e1C27 0x1C27 : { *(.e1C27) } > rom
  .e1C4F 0x1C4F : { *(.e1C4F) } > rom
  .e1CCA 0x1CCA : { *(.e1CCA) } > rom
  .e1D01 0x1D01 : { *(.e1D01) } > rom
  .e1D3E 0x1D3E : { *(.e1D3E) } > rom
  .ctab  0x1F61 : { *(.ctab) } > rom
  /DISCARD/ : { *(.data .bss .comment .note*) }
}
ASSERT(SIZEOF(.gap4) <= 0x8E, "gap4 overflows into FREQ_SWEEP at $00FC")
ASSERT(SIZEOF(.gap5) <= 0x2E, "gap5 overflows into ATN_SWEEP at $012F")
ASSERT(SIZEOF(.gap6) <= 0x5E, "gap6 overflows into DECLSN at $0190")
ASSERT(SIZEOF(.gap3) <= 0x3B, "gap3 overflows into the entry at $0213")
ASSERT(SIZEOF(.gap3b) <= 0x25, "gap3b overflows into the entry at $023B")
ASSERT(SIZEOF(.gap3c) <= 0xB0, "gap3c overflows into EFXOVER at $02EE")
ASSERT(SIZEOF(.gap7) <= 0x20, "gap7 overflows into PUT_FRAME at $080B")
ASSERT(SIZEOF(.gap8) <= 0x8A, "gap8 overflows into GET_BKGRND at $0898")
ASSERT(SIZEOF(.gap9) <= 0x25, "gap9 overflows into CALC_OFFSET at $08C0")
ASSERT(SIZEOF(.gap1) <= 0x4F7, "gap1 overflows into PX_TO_PTRN_POS at $07E8")
ASSERT(SIZEOF(.gap2) <= 0x21D, "gap2 overflows into PM2 at $0AE0")
ASSERT(SIZEOF(.tA) <= 0x605, ".tA overflows into the entry stub at $1105")
ASSERT(SIZEOF(.tB) <= 0x42, ".tB overflows into the entry stub at $114A")
ASSERT(SIZEOF(.tC) <= 0x3E, ".tC overflows into the entry stub at $118B")
ASSERT(SIZEOF(.tD) <= 0x746, ".tD overflows into the entry stub at $18D4")
ASSERT(SIZEOF(.tE) <= 0x12, ".tE overflows into the entry stub at $18E9")
ASSERT(SIZEOF(.tF) <= 0xB, ".tF overflows into the entry stub at $18F7")
ASSERT(SIZEOF(.e1968) <= 3 && SIZEOF(.e196B) <= 3, "the delay entries are three bytes each")
ASSERT(SIZEOF(.e196E) <= 0xB, "the delay loop overflows into .tH at $1979")
ASSERT(SIZEOF(.tG) <= 0x6E, ".tG overflows into the entry stub at $1968")
ASSERT(SIZEOF(.tH) <= 0x168, ".tH overflows into the entry stub at $1AE1")
ASSERT(SIZEOF(.tI) <= 0x139, ".tI overflows into the entry stub at $1C27")
ASSERT(SIZEOF(.tJ) <= 0x25, ".tJ overflows into the entry stub at $1C4F")
ASSERT(SIZEOF(.tK) <= 0x78, ".tK overflows into the entry stub at $1CCA")
ASSERT(SIZEOF(.tL) <= 0x34, ".tL overflows into the entry stub at $1D01")
ASSERT(SIZEOF(.tM) <= 0x3A, ".tM overflows into the entry stub at $1D3E")
ASSERT(SIZEOF(.tN) <= 0x220, ".tN overflows into the jump table")
ASSERT(SIZEOF(.rand) <= 0x17, "RAND_GEN grew past $0052")
ASSERT(SIZEOF(.rand2) <= 0x14, ".rand2 overflows into the NMI vector at $0066")
