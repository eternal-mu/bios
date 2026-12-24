/* SPDX-License-Identifier: MPL-2.0 */
/* PS-EXE programs (psx-spx, "BIOS File Execute and Flush Cache", "CDROM File Formats"). */
#include "../../include/cd.h"
#include "../../include/kernel.h"

typedef int (*Open)(const char *, uint32_t);
typedef int (*Read)(int, void *, int);
typedef int (*Seek)(int, int, int);
typedef int (*Close)(int);

/* Through the B table, so a device a program added serves programs too. */
static int file_open(const char *path) { return ((Open)kernel_b_table[0x32])(path, 1); }
static int file_read(int fd, void *to, uint32_t length) { return ((Read)kernel_b_table[0x34])(fd, to, (int)length); }
static void file_close(int fd) { ((Close)kernel_b_table[0x36])(fd); }

static uint32_t sector[2048 / 4];

/* Up to `limit` bytes (whole sectors) of a file: how many, or -1. */
int file_read_all(const char *path, void *destination, uint32_t limit) {
    int fd = file_open(path);
    if (fd < 0) return -1;
    int got = file_read(fd, destination, limit);
    file_close(fd);
    return got;
}

#define USER_RAM 0x00010000u
#define RAM_END 0x00200000u

/* Whether a body may go there. A header that is no program's can name anything, the kernel included. */
static int in_user_ram(uint32_t dest, uint32_t size) {
    uint32_t at = dest & 0x1fffffffu;
    return !(at & 3) && at >= USER_RAM && at < RAM_END && size <= RAM_END - at;
}

/* The header, and the body when asked for. `program` wants the file to be a program; without it any file as long as a header loads, and
   only a body that lands in the program's own RAM is read. */
static int load(const char *path, ExeHeader *header, int body, int program) {
    int fd = file_open(path), good = 0;
    if (fd < 0) return 0;
    if (file_read(fd, sector, 2048) == 2048) {
        int is_program = !memcmp_exact(sector, "PS-X EXE", 8);
        if (is_program || !program) {
            memcpy(header, &sector[4], 0x3c);
            int wanted = body && header->size && (is_program || in_user_ram(header->dest, header->size));
            int got = wanted ? file_read(fd, (void *)header->dest, (header->size + 2047) & ~2047u) : 0;
            /* a read gives back no more than the file's own length, though it fills whole sectors */
            good = !is_program || (got >= 0 && (!wanted || (((uint32_t)got + 2047) & ~2047u) >= header->size));
        }
    }
    file_close(fd);
    if (good && body) FlushCache();
    return good;
}

int exe_load(const char *path, ExeHeader *header, int body) { return load(path, header, body, 1); }

static int LoadTest(const char *path, ExeHeader *header) { return load(path, header, 0, 0); }
static int Load(const char *path, ExeHeader *header) { return load(path, header, 1, 0); }

/* The boot file's name and the stack of the program running now: LoadExec comes back to both. */
static char boot_path[128];
static uint32_t stack_now[2];

void exe_booted(const char *path, uint32_t stack) {
    for (uint32_t i = 0; i < sizeof boot_path - 1 && path[i]; i++) boot_path[i] = path[i];
    stack_now[0] = stack;
    stack_now[1] = 0;
}

static void run(const char *path, uint32_t stack_base, uint32_t stack_offset) {
    static ExeHeader header;
    ExitCriticalSection();
    if (!exe_load(path, &header, 1)) return;
    header.stack_base = stack_now[0] = stack_base;
    header.stack_offset = stack_now[1] = stack_offset;
    exe_exec(&header, 1, 0);
}

/* The file, then the boot file again on the stack that was in use; past that there is nowhere to go (psx-spx, "A(51h)"). */
static void LoadExec(const char *path, uint32_t stack_base, uint32_t stack_offset) {
    uint32_t base = stack_now[0], offset = stack_now[1];
    run(path, stack_base, stack_offset);
    run(boot_path, base, offset);
    kernel_halt();
}

void exe_install(void) {
    setA(0x41, LoadTest);
    setA(0x42, Load);
    setA(0x43, exe_exec);
    setA(0x51, LoadExec);
}
