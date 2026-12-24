/* SPDX-License-Identifier: MPL-2.0 */
/* The Japanese glyphs (fonts/, GNU Unifont, SIL OFL 1.1; gen_kanji.py), at the addresses bios.ld gives them, and the font's copyright and
   licence text, which go wherever the glyphs go. */
#include "kanji_data.h"

__attribute__((section(".romdata.kanji"), used)) const unsigned char kanji_glyphs[KANJI_BYTES] = KANJI_GLYPHS;
__attribute__((section(".romdata.notice"), used)) const char kanji_notice[] = KANJI_NOTICE;
