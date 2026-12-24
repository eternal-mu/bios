/* SPDX-License-Identifier: MPL-2.0 */
/* qsort, lsearch and bsearch. The callback gets two element addresses (the element first and the key second when searching). The sort swaps
   in place, so it needs no heap, and every element of a sorted array is found. */
#include "kernel.h"

typedef int (*Compare)(const void *, const void *);

static void swap(uint8_t *a, uint8_t *b, size_t width) {
    while (width--) {
        uint8_t t = *a;
        *a++ = *b;
        *b++ = t;
    }
}

static void sift_down(uint8_t *base, size_t at, size_t count, size_t width, Compare compare) {
    for (size_t child; (child = 2 * at + 1) < count; at = child) {
        if (child + 1 < count && compare(base + child * width, base + (child + 1) * width) < 0) child++;
        if (compare(base + at * width, base + child * width) >= 0) return;
        swap(base + at * width, base + child * width, width);
    }
}

static void qsort_(uint8_t *base, size_t count, size_t width, Compare compare) {
    for (size_t i = count / 2; i--;) sift_down(base, i, count, width, compare);
    for (size_t end = count; end > 1;) {
        swap(base, base + --end * width, width);
        sift_down(base, 0, end, width, compare);
    }
}

static void *lsearch_(const void *key, uint8_t *base, size_t count, size_t width, Compare compare) {
    for (; count; count--, base += width)
        if (compare(base, key) == 0) return base;
    return 0;
}

static void *bsearch_(const void *key, uint8_t *base, size_t count, size_t width, Compare compare) {
    size_t low = 0, high = count;
    while (low < high) {
        size_t mid = low + (high - low) / 2;
        int order = compare(base + mid * width, key);
        if (order == 0) return base + mid * width;
        if (order < 0)
            low = mid + 1;
        else
            high = mid;
    }
    return 0;
}

void sort_install(void) {
    setA(0x31, qsort_);
    setA(0x35, lsearch_);
    setA(0x36, bsearch_);
}
