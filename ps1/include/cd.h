/* SPDX-License-Identifier: MPL-2.0 */
/* The CD and boot code's interface. The first half is plain C with no hardware in it, so ps1/test_*.py also compiles it on the host. */
#ifndef CD_H
#define CD_H

#include <stdint.h>

/* ---- SYSTEM.CNF (psx-spx, "BIOS File Execute") ---- */
typedef struct {
    char boot[128]; /* the BOOT line's file name */
    char args[129]; /* what follows it, left at 180h: up to 128 bytes and a NUL */
    uint32_t tcb, event, stack;
} BootConfig;
void cnf_parse(const char *text, uint32_t length, BootConfig *out);

/* ---- ISO 9660 (psx-spx, "CDROM Volume Descriptors", "CDROM File and Directory Descriptors") ---- */
typedef struct {
    uint32_t lba, size;
    uint32_t directory;
    char name[32];
} IsoEntry;
typedef const uint8_t *(*SectorReader)(uint32_t lba); /* 2048 bytes, good until the next call; 0 on error */
int iso_root(SectorReader read, IsoEntry *out);
int iso_next(SectorReader read, const IsoEntry *directory, uint32_t *cursor, IsoEntry *out);
int iso_match(const char *pattern, const char *name);
int iso_find(SectorReader read, const IsoEntry *from, const char *path, IsoEntry *out);

/* ---- the drive ---- */
void cd_reset(void);
void cd_init(void);
int cd_command(uint8_t command, const uint8_t *params, int count, uint8_t *response);
int cd_read(uint32_t lba, uint32_t count, void *destination, uint8_t mode);
int cd_region_is_pal(void);
int cd_status(void);
const uint8_t *cd_sector(uint32_t lba);
void cd_forget(void); /* the disc may have changed */
extern uint8_t cd_error[2];

/* The events the drive's functions deliver (psx-spx, "BIOS Event Summary"). */
#define CD_CLASS 0xf0000003u
#define CD_COMPLETE 0x20u
#define CD_FAILED 0x8000u

/* Requests the program does not wait for. Each returns 0, having done nothing, while one is still under way; else 1, and the event
   follows. cd_service takes what the drive has to say, from the interrupt handler or from a call that has to wait. */
int cd_begin_seek(const uint8_t msf[3]);
void cd_ask(uint8_t command, const uint8_t *params, int count);
int cd_begin_read(uint32_t lba, uint32_t count, void *destination, uint8_t mode);
int cd_busy(void);
void cd_service(void);

/* ---- files and programs ---- */
typedef struct {
    uint32_t pc, gp, dest, size;
    uint32_t data_start, data_size, fill_start, fill_size;
    uint32_t stack_base, stack_offset;
    uint32_t saved[5]; /* s0, gp, fp, sp, ra while the program runs */
} ExeHeader;
void files_install(void);
void cdfs_install(void);
void exe_install(void);
int exe_load(const char *path, ExeHeader *header, int body);
void exe_booted(const char *path, uint32_t stack); /* what LoadExec comes back to */
int exe_exec(ExeHeader *header, uint32_t a0, uint32_t a1);
int file_read_all(const char *path, void *destination, uint32_t limit);

#endif
