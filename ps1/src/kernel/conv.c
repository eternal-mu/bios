/* SPDX-License-Identifier: MPL-2.0 */
/* Number and character conversion, and rand (psx-spx, "BIOS Number/String/Character Conversion", "BIOS Misc Functions"). */
#include "kernel.h"

int bios_setjmp(JmpBuf *buf);
void bios_longjmp(const JmpBuf *buf, int value);

static int digit_of(int c) {
    if (c >= '0' && c <= '9') return c - '0';
    int lower = c | 0x20;
    if (lower >= 'a' && lower <= 'z') return lower - 'a' + 10;
    return 99;
}

static int todigit(int c) {
    int d = digit_of(c & 0xff);
    return d < 36 ? d : 0x98967f;
}

/* The argument's low byte as a signed value. */
static int toupper_(int c) {
    c = (signed char)c;
    return c >= 'a' && c <= 'z' ? c - 32 : c;
}
static int tolower_(int c) {
    c = (signed char)c;
    return c >= 'A' && c <= 'Z' ? c + 32 : c;
}

static int blank(char c) { return c == ' ' || (c >= 9 && c <= 13); }

/* The digits at *at in `base`, after an overriding 0x, 0b or o prefix; *at is left on the first byte not taken. */
static uint32_t number(const char **at, int base) {
    const char *p = *at;
    if (base < 2 || base > 36) base = 10;
    if (p[0] == '0' && (p[1] | 0x20) == 'x') {
        base = 16;
        p += 2;
    } else if (p[0] == '0' && (p[1] | 0x20) == 'b') {
        base = 2;
        p += 2;
    } else if ((p[0] | 0x20) == 'o') {
        base = 8;
        p += 1;
    }
    uint32_t value = 0;
    for (; digit_of((uint8_t)*p) < base; p++) value = value * (uint32_t)base + (uint32_t)digit_of((uint8_t)*p);
    *at = p;
    return value;
}

static uint32_t convert(const char *src, const char **end, int base, int with_sign) {
    if (!src) return 0;
    while (blank(*src)) src++;
    int negative = with_sign && *src == '-';
    src += negative;
    uint32_t value = number(&src, base);
    if (end) *end = src;
    return negative ? 0u - value : value;
}

static uint32_t strtoul_(const char *src, const char **end, int base) { return convert(src, end, base, 0); }
static uint32_t strtol_(const char *src, const char **end, int base) { return convert(src, end, base, 1); }

static int atoi_(const char *src) {
    if (!src) return 0;
    while (blank(*src)) src++;
    int negative = *src == '-';
    const char *p = src + negative;
    int base = 10;
    if (p[0] == '0' && (p[1] | 0x20) != 'x' && (p[1] | 0x20) != 'b') base = 8;
    uint32_t value = number(&p, base);
    return (int)(negative ? 0u - value : value);
}

static const char *atob_(const char *src, uint32_t *out) {
    const char *end = src;
    uint32_t value = convert(src, &end, 10, 1);
    if (out) *out = value;
    return end;
}

static int abs_(int v) { return v < 0 ? (int)(0u - (uint32_t)v) : v; }

static uint32_t seed;
static void srand_(uint32_t x) { seed = x; }
static int rand_(void) {
    seed = seed * 0x41c64e6du + 0x3039u;
    return (int)(seed >> 16 & 0x7fff);
}

void conv_install(void) {
    seed = 0;
    setA(0x0a, todigit);
    setA(0x0b, kernel_halt); /* atof and strtod use the absent coprocessor 1: documented to lock up */
    setA(0x0c, strtoul_);
    setA(0x0d, strtol_);
    setA(0x0e, abs_);
    setA(0x0f, abs_);
    setA(0x10, atoi_);
    setA(0x11, atoi_);
    setA(0x12, atob_);
    setA(0x13, bios_setjmp);
    setA(0x14, bios_longjmp);
    setA(0x25, toupper_);
    setA(0x26, tolower_);
    setA(0x2f, rand_);
    setA(0x30, srand_);
    setA(0x32, kernel_halt);
}
