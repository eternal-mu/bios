/* SPDX-License-Identifier: MPL-2.0 */
/* String and memory calls (psx-spx, "BIOS String Functions", "BIOS Memory Fill/Copy/Compare"), with the documented bugs and what programs
   depend on beyond them. */
#include "kernel.h"

size_t strlen(const char *s) {
    size_t n = 0;
    if (s)
        while (s[n]) n++;
    return n;
}

void *memcpy(void *dst, const void *src, size_t n) {
    if (!dst || n > 0x7fffffffu) return dst;
    uint8_t *d = dst;
    const uint8_t *s = src;
    while (n--) *d++ = *s++;
    return dst;
}

void *memset(void *dst, int c, size_t n) {
    if (!dst) return dst;
    if (!n || n > 0x7fffffffu) return 0;
    uint8_t *d = dst;
    while (n--) *d++ = (uint8_t)c;
    return dst;
}

static void *memmove_(void *dst, const void *src, size_t n) {
    uint8_t *d = dst;
    const uint8_t *s = src;
    if (!d || n > 0x7fffffffu) return dst;
    if (s < d && d < s + n) { /* from the end down, the byte at offset n included */
        for (size_t i = n + 1; i--;) d[i] = s[i];
        return dst;
    }
    return memcpy(dst, src, n);
}

static int memcmp_bugged(const uint8_t *a, const uint8_t *b, size_t n) {
    if (!a || !b || n > 0x7fffffffu) return 0;
    for (size_t i = 0; i < n; i++)
        if (a[i] != b[i]) return a[i + 1] - b[i + 1]; /* the bytes after the mismatch, as documented */
    return 0;
}

int memcmp_exact(const void *a, const void *b, size_t n) {
    const uint8_t *x = a, *y = b;
    for (size_t i = 0; i < n; i++)
        if (x[i] != y[i]) return x[i] - y[i];
    return 0;
}

static void *memchr_(const uint8_t *s, int c, size_t n) {
    if (!s || n > 0x7fffffffu) return 0;
    for (; n; n--, s++)
        if (*s == (uint8_t)c) return (void *)s;
    return 0;
}

static void *bcopy_(const void *src, void *dst, size_t n) {
    if (src) memcpy(dst, src, n);
    return (void *)src;
}
static void *bzero_(void *dst, size_t n) { return memset(dst, 0, n); }

static char *strcat_(char *dst, const char *src) {
    if (!dst || !src) return 0;
    char *d = dst + strlen(dst);
    while ((*d++ = *src++)) {}
    return dst;
}

static char *strncat_(char *dst, const char *src, int max) {
    if (!dst || !src) return 0;
    char *d = dst + strlen(dst);
    for (; max > 0 && *src; max--) *d++ = *src++;
    *d = 0;
    return dst;
}

static int null_order(const char *a, const char *b) { return !a && !b ? 0 : !a ? -1 : 1; }

static int strncmp_(const char *a, const char *b, size_t max) {
    if (!a || !b) return null_order(a, b);
    for (; max; max--, a++, b++) {
        if (*a != *b) return (signed char)*a - (signed char)*b;
        if (!*a) break;
    }
    return 0;
}
static int strcmp_(const char *a, const char *b) { return strncmp_(a, b, 0xffffffffu); }

static char *strcpy_(char *dst, const char *src) {
    if (!dst || !src) return 0;
    char *d = dst;
    while ((*d++ = *src++)) {}
    return dst;
}

static char *strncpy_(char *dst, const char *src, size_t n) {
    if (!dst || !src) return 0;
    size_t i = 0;
    for (; i < n && src[i]; i++) dst[i] = src[i];
    for (; i < n; i++) dst[i] = 0;
    return dst;
}

static char *strchr_(const char *s, int c) {
    if (!s) return 0;
    do {
        if (*s == (char)c) return (char *)s;
    } while (*s++);
    return 0;
}

static char *strrchr_(const char *s, int c) {
    char *found = 0;
    if (!s) return 0;
    do {
        if (*s == (char)c) found = (char *)s;
    } while (*s++);
    return found;
}

static int listed(const char *list, char c) {
    for (; *list; list++)
        if (*list == c) return 1;
    return 0;
}

static char *strpbrk_(const char *s, const char *list) {
    if (!s || !list) return 0;
    for (const char *p = s; *p; p++)
        if (listed(list, *p)) return (char *)p;
    return *s ? (char *)s : 0;
}

static size_t strspn_(const char *s, const char *list) {
    size_t n = 0;
    if (s && list)
        while (s[n] && listed(list, s[n])) n++;
    return n;
}

static size_t strcspn_(const char *s, const char *list) {
    size_t n = 0;
    if (s && list)
        while (s[n] && !listed(list, s[n])) n++;
    return n;
}

/* strtok: the first call copies into the kernel's buffer. Each call that gives a token settles, with its own list, where
   the next one starts; that place is all that is kept. */
static char token_buffer[0x100];
static int token_next;

static int one_character(const char *list) {
    for (const char *p = list; *p; p++)
        if (*p != list[0]) return 0;
    return list[0] != 0;
}

static char *token_at(int at, const char *list) {
    int end = at;
    while (token_buffer[end] && !listed(list, token_buffer[end])) end++;
    int next = end + 1;
    if (token_buffer[end] && one_character(list)) { /* its run, then one more byte whatever it is: all of them become NUL */
        while (next < (int)sizeof token_buffer && token_buffer[next] == list[0]) token_buffer[next++] = 0;
        if (next < (int)sizeof token_buffer) token_buffer[next] = 0;
        next++;
    }
    token_buffer[end] = 0;
    token_next = next;
    return token_buffer + at;
}

static char *strtok_(const char *src, const char *list) {
    if (!list) return 0;
    if (src) {
        int n = 0;
        for (; n < (int)sizeof token_buffer - 1 && src[n]; n++) token_buffer[n] = src[n];
        token_buffer[n] = 0;
        if (n) return token_at(0, list);
        token_next = -1; /* an empty string leaves no place */
        return 0;
    }
    if (token_next < 0 || token_next >= (int)sizeof token_buffer || !token_buffer[token_next]) return 0; /* and nothing moves */
    return token_at(token_next, list);
}

/* A partial match that fails goes on after the character that broke it; a one-character needle that occurs gives the string's start. */
static char *strstr_(const char *s, const char *needle) {
    if (!s || !needle || !*s || !*needle) return 0;
    if (!needle[1]) return strchr_(s, needle[0]) ? (char *)s : 0;
    for (size_t at = 0; s[at];) {
        size_t k = 0;
        while (needle[k] && s[at + k] == needle[k]) k++;
        if (!needle[k]) return (char *)s + at;
        if (!s[at + k]) break;
        at += k + 1;
    }
    return 0;
}

void libc_install(void) {
    token_next = -1;
    setA(0x15, strcat_);
    setA(0x16, strncat_);
    setA(0x17, strcmp_);
    setA(0x18, strncmp_);
    setA(0x19, strcpy_);
    setA(0x1a, strncpy_);
    setA(0x1b, strlen);
    setA(0x1c, strchr_);
    setA(0x1d, strrchr_);
    setA(0x1e, strchr_);
    setA(0x1f, strrchr_);
    setA(0x20, strpbrk_);
    setA(0x21, strspn_);
    setA(0x22, strcspn_);
    setA(0x23, strtok_);
    setA(0x24, strstr_);
    setA(0x27, bcopy_);
    setA(0x28, bzero_);
    setA(0x29, memcmp_bugged);
    setA(0x2a, memcpy);
    setA(0x2b, memset);
    setA(0x2c, memmove_);
    setA(0x2d, memcmp_bugged);
    setA(0x2e, memchr_);
}
