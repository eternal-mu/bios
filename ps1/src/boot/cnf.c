/* SPDX-License-Identifier: MPL-2.0 */
/* SYSTEM.CNF (psx-spx, "BIOS File Execute"): "KEY = value" lines, the key at the line's start; TCB, EVENT and STACK are hexadecimal and the first of
   each counts. One byte after the BOOT file name is dropped and the rest up to the line feed is the command line. */
#include "../../include/cd.h"

static int space(char c) { return c == ' ' || c == '\t'; }
static int line_end(char c) { return c == '\r' || c == '\n' || c == 0; }

static const char *skip_spaces(const char *p, const char *end) {
    while (p < end && space(*p)) p++;
    return p;
}

/* The word `key` and its '=': the value's start, or 0. */
static const char *value_of(const char *p, const char *end, const char *key) {
    for (; *key; key++, p++)
        if (p >= end || *p != *key) return 0;
    p = skip_spaces(p, end);
    return p < end && *p == '=' ? skip_spaces(p + 1, end) : 0;
}

static uint32_t hexadecimal(const char *p, const char *end) {
    uint32_t value = 0;
    for (; p < end; p++) {
        int c = *p, digit = c >= '0' && c <= '9' ? c - '0' : (c | 0x20) >= 'a' && (c | 0x20) <= 'f' ? (c | 0x20) - 'a' + 10 : -1;
        if (digit < 0) break;
        value = value << 4 | (uint32_t)digit;
    }
    return value;
}

/* The BOOT line: the file name, then the command line. A line that ends CR alone names nothing. */
static void boot_line(const char *p, const char *end, BootConfig *out) {
    uint32_t n = 0;
    for (; p < end && !line_end(*p) && !space(*p); p++)
        if (n < sizeof out->boot - 1) out->boot[n++] = *p;
    out->boot[n] = 0;
    if (p < end && (space(*p) || *p == '\r')) p++;
    for (n = 0; p < end && *p && *p != '\n'; p++)
        if (n < sizeof out->args - 1) out->args[n++] = *p;
    out->args[n] = 0;
}

static int bare_return(const char *p, const char *end) {
    for (; p < end && *p && *p != '\n'; p++)
        if (*p == '\r' && (p + 1 >= end || p[1] != '\n')) return 1;
    return 0;
}

void cnf_parse(const char *text, uint32_t length, BootConfig *out) {
    static const char standard[] = "cdrom:PSX.EXE;1";
    const char *p = text, *end = text + length;
    uint32_t i = 0, seen = 0;
    do out->boot[i] = standard[i];
    while (standard[i++]);
    out->args[0] = 0;
    out->tcb = 4;
    out->event = 0x10;
    out->stack = 0x801fff00u;
    while (p < end && *p) {
        const char *value; /* a key starts its line: a space or a tab in front hides it */
        if ((value = value_of(p, end, "BOOT"))) {
            boot_line(value, end, out);
            if (bare_return(value, end)) out->boot[0] = 0;
        } else if ((value = value_of(p, end, "TCB")) && !(seen & 1)) {
            out->tcb = hexadecimal(value, end);
            seen |= 1;
        } else if ((value = value_of(p, end, "EVENT")) && !(seen & 2)) {
            out->event = hexadecimal(value, end);
            seen |= 2;
        } else if ((value = value_of(p, end, "STACK")) && !(seen & 4)) {
            out->stack = hexadecimal(value, end);
            seen |= 4;
        }
        while (p < end && *p && *p != '\n') p++;
        if (p < end && *p == '\n') p++;
    }
}
