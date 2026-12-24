/* SPDX-License-Identifier: MPL-2.0 */
/* From reset to the disc's program. Everything here runs from ROM; the kernel is copied to RAM first. */
#include "../../include/boot.h"
#include "../../include/cd.h"
#include "../../include/kernel.h"

extern uint32_t __resident_load[], __resident_start[], __resident_end[];
extern char __boot_stack[];
extern uint32_t config_record[3]; /* thread count, event count, stack top, as they stand */

extern void io_install(void) __attribute__((weak)); /* the pads and memory card code */

#define STATUS_LID 0x10
#define BOOT_EVENTS 16
#define BOOT_THREADS 4
#define BOOT_STACK 0x801fff00u
#define NO_STACK 0x801ffe00u /* the program's stack for a STACK of 0 */
#define AT_HANDOFF_STATUS 0x40000000u /* interrupts off, coprocessor 2 usable */

static void clear(uint32_t from, uint32_t to) {
    for (volatile uint32_t *p = (uint32_t *)from; p < (uint32_t *)to; p++) *p = 0;
}

/* RAM but for the stack this runs on, then the kernel's code and data into place. */
static void load_kernel(void) {
    uint32_t top = (uint32_t)__boot_stack + 0x10;
    clear(0x80000000u, top - 0x1000);
    clear(top, 0x80200000u);
    const uint32_t *from = __resident_load;
    for (uint32_t *to = __resident_start; to < __resident_end; to++, from++) *to = *from;
}

static void start_kernel(void) {
    LOW32(0x60) = 2; /* megabytes */
    LOW32(0x68) = 0xff;
    kernel_tables_init();
    events_install();
    threads_install();
    heap_install();
    libc_install();
    conv_install();
    sort_install();
    printf_install();
    timers_install();
    gpu_install();
    misc_install();
    kernel_control_init(BOOT_EVENTS, BOOT_THREADS, BOOT_STACK);
    exceptions_install();
    files_install();
    cdfs_install();
    exe_install();
    kernel_c_table[0x1c](); /* AdjustA0Table */
    if (io_install) io_install();
}

static uint32_t text[2048 / 4];
static BootConfig config;
static ExeHeader program;

/* One attempt at the disc: its SYSTEM.CNF read (at power on only) and its program loaded. */
static int read_disc(int warm) {
    IsoEntry root;
    cd_forget();
    if (!iso_root(cd_sector, &root)) return 0;
    if (!warm) {
        int got = file_read_all("cdrom:SYSTEM.CNF;1", text, sizeof text);
        cnf_parse((const char *)text, got < 0 ? 0 : (uint32_t)got, &config);
    }
    return exe_load(config.boot, &program, 1);
}

static void wait_for_disc(int warm) {
    int reinitialise = 1, told = 0;
    for (;;) {
        int status = cd_status();
        if (status >= 0 && status & STATUS_LID) status = cd_status(); /* the flag stays up for one reading after the lid closes */
        if (status < 0 || status & STATUS_LID) {
            reinitialise = 1;
        } else {
            if (reinitialise) cd_init();
            reinitialise = 0;
            if (read_disc(warm)) return;
        }
        if (!told) video_no_disc();
        told = 1;
        video_wait(20);
    }
}

/* The boot itself. At power on the reliaBIOS picture plays while the drive starts; a warm boot shows none and keeps the settings it has. */
static void boot(const BootConfig *kept) {
    int warm = kept != 0;
    load_kernel(); /* clears the RAM `config` is in */
    if (warm) config = *kept;
    FlushCache();
    start_kernel();
    hardware_start();
    cd_reset();
    video_start(cd_region_is_pal() || console_is_pal(), warm); /* the drive starts up behind the animation */
    wait_for_disc(warm);
    while (!video_finished()) {}
    video_stop();

    char *arguments = (char *)0x80000180u; /* 128 bytes: a longer line has no NUL */
    int n = 0;
    for (; n < 128 && config.args[n]; n++) arguments[n] = config.args[n];
    if (n < 128) arguments[n] = 0;
    ((void (*)(uint32_t, uint32_t, uint32_t))A_TABLE[0x9c])(config.event, config.tcb, config.stack); /* SetConf */

    cop0_set_status(AT_HANDOFF_STATUS);
    I_MASK = 1u << IRQ_CDROM | 1u << IRQ_DMA;
    program.stack_base = config_record[2] ? config_record[2] : NO_STACK;
    program.stack_offset = 0;
    exe_booted(config.boot, program.stack_base);
    exe_exec(&program, 1, 0);
    ((void (*)(uint32_t, uint32_t))A_TABLE[0xa1])('B', 0x38c); /* SystemError: through the table, so a program's own is called */
    kernel_halt();
}

void boot_main(void) { boot(0); }

/* A(A0h) _boot (psx-spx, "A(A0h) - _boot()"): the kernel afresh and the program from the disc again, with no picture and no second reading of
   SYSTEM.CNF. What is kept waits on the boot stack, which clearing RAM leaves alone. */
void boot_warm(void) {
    BootConfig kept = config;
    kept.tcb = config_record[0];
    kept.event = config_record[1];
    kept.stack = config_record[2];
    boot(&kept);
}
