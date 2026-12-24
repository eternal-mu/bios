/* SPDX-License-Identifier: MPL-2.0 */
/* The program's heap (A0h:33h-39h) and the kernel memory at E000h (B0h:00h/01h). Each block has one header word before it: its size in bytes,
   with bit 0 set while it is free (psx-spx: free sets bit 0 of [buf-4]). Neighbouring free blocks are joined while searching. */
#include "kernel.h"

static Heap user_heap;
static Heap kernel_heap;

/* Blocks lie from start to top, the word at top is HEAP_END once there is a block, and no block reaches past end. */
#define HEAP_END 0xfffffffeu

void heap_init(Heap *heap, uint32_t addr, uint32_t size) {
    uint32_t start = (addr + 3) & ~3u, end = (addr + size) & ~3u;
    if (size < 8 || end <= start) {
        heap->start = heap->end = heap->top = 0;
        return;
    }
    heap->start = heap->top = start;
    heap->end = end;
    *(uint32_t *)start = 0;
}

/* The block at `at` takes `want` bytes of the `have` it has: what is over becomes a free block. */
static void split(uint32_t at, uint32_t have, uint32_t want) {
    if (have - want >= 8) {
        *(uint32_t *)(at + 4 + want) = (have - want - 4) | 1;
        have = want;
    }
    *(uint32_t *)at = have;
}

/* A new end of the blocks, `want` bytes of space after the header at `at`. */
static void *extend(Heap *heap, uint32_t at, uint32_t want) {
    if (heap->end - at < 4 || want > heap->end - at - 4) return 0;
    heap->top = at + 4 + want;
    *(uint32_t *)at = want;
    *(uint32_t *)heap->top = HEAP_END;
    return (void *)(at + 4);
}

/* The lowest free space that is large enough; freed neighbours are joined on the way. */
void *heap_alloc(Heap *heap, uint32_t size) {
    uint32_t want = (size + 3) & ~3u;
    if (want < size) return 0;
    if (!want) want = 4;
    for (uint32_t at = heap->start; at < heap->top;) {
        uint32_t header = *(uint32_t *)at, have = header & ~3u;
        if (header & 1) {
            uint32_t next = at + 4 + have;
            for (; next < heap->top && (*(uint32_t *)next & 1); next = at + 4 + have)
                have += 4 + (*(uint32_t *)next & ~3u);
            if (have >= want) {
                split(at, have, want);
                return (void *)(at + 4);
            }
            if (next >= heap->top) return extend(heap, at, want); /* free up to the end: the space after it counts too */
            *(uint32_t *)at = have | 1;
        }
        at += 4 + have;
    }
    return extend(heap, heap->top, want);
}

void heap_free(void *block) { ((uint32_t *)block)[-1] |= 1; }

static void InitHeap(uint32_t addr, uint32_t size) { heap_init(&user_heap, addr, size); }
static void *malloc_(uint32_t size) { return heap_alloc(&user_heap, size); }
static void free_(void *block) {
    if (block) heap_free(block);
}
static void *calloc_(uint32_t x, uint32_t y) {
    if (y && x > 0xffffffffu / y) return 0;
    void *p = malloc_(x * y);
    if (p) memset(p, 0, x * y);
    return p;
}
/* Smaller keeps the address; larger moves to a new block. */
static void *realloc_(void *old, uint32_t size) {
    if (!old) return malloc_(size);
    if (!size) {
        free_(old);
        return 0;
    }
    uint32_t had = ((uint32_t *)old)[-1] & ~3u, want = (size + 3) & ~3u;
    if (want >= size && want <= had) {
        split((uint32_t)old - 4, had, want);
        return old;
    }
    void *p = malloc_(size);
    if (!p) return 0;
    memcpy(p, old, had);
    free_(old);
    return p;
}

void *kmalloc(uint32_t size) { return heap_alloc(&kernel_heap, size); }
/* The end mark goes inside the region given: what follows E000h-FFFFh is the program's. */
void SysInitMemory(uint32_t addr, uint32_t size) { heap_init(&kernel_heap, addr, size < 4 ? 0 : size - 4); }

/* B(00h) answers in the uncached A000xxxxh view, -1 when nothing fits. */
static uint32_t alloc_kernel_memory(uint32_t size) {
    void *p = kmalloc(size);
    return p ? ((uint32_t)p & 0x1fffffffu) | 0xa0000000u : 0xffffffffu;
}

void heap_install(void) {
    heap_init(&user_heap, 0, 0); /* no heap until the program calls InitHeap */
    setA(0x33, malloc_);
    setA(0x34, free_);
    setA(0x37, calloc_);
    setA(0x38, realloc_);
    setA(0x39, InitHeap);
    setB(0x00, alloc_kernel_memory);
    setB(0x01, free_);
    setC(0x08, SysInitMemory);
}
