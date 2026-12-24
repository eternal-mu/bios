/* SPDX-License-Identifier: MPL-2.0 */
/* Which glyph a Shift-JIS code names (Krom2RawAdd and Krom2Offset, psx-spx "BIOS Character Sets"). No hardware here: the host tests load it. */
#include <stdint.h>

#include "kanji_runs.h"

/* The glyph's number counting both sets, or -1. */
int32_t krom_glyph(uint32_t code) {
    code &= 0xffff;
    for (unsigned i = 0; i < sizeof kanji_runs / sizeof kanji_runs[0]; i++)
        if (code >= kanji_runs[i][0] && code <= kanji_runs[i][1]) return (int32_t)(kanji_runs[i][2] + (code - kanji_runs[i][0]));
    return -1;
}

/* Which glyph of its own set: the named codes before it. A code inside a set's range that names nothing gives itself,
   which no program can use; outside both ranges, -1. */
int32_t krom_offset(uint32_t code) {
    code &= 0xffff;
    int32_t glyph = krom_glyph(code);
    if (glyph >= 0) return glyph >= KANJI_SET2 ? glyph - KANJI_SET2 : glyph;
    if ((code >= 0x8140 && code <= 0x84be) || (code >= 0x889f && code <= 0x9872)) return (int32_t)code;
    return -1;
}

/* Where the code's glyph is, in glyphs from the start of set 2; -1 outside both ranges. */
int32_t krom_place(uint32_t code) {
    int32_t offset = krom_offset(code);
    return offset < 0 || (code & 0xffff) < 0x889f ? offset : KANJI_SET2 + offset;
}
