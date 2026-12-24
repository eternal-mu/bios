/* SPDX-License-Identifier: MPL-2.0 */
/* The file layer (psx-spx, "BIOS File Functions", "BIOS Control Blocks"): file and device control blocks and what a device provides. A
   device is added with B(47h); the pads and memory card code adds "bu" this way. */
#ifndef FILES_H
#define FILES_H

#include <stdint.h>

struct Dcb;
typedef struct {
    uint32_t mode; /* 0: free */
    uint32_t port; /* the number after the device name, read as hexadecimal */
    void *buffer;
    uint32_t length, position, device_flags, error;
    struct Dcb *device;
    uint32_t size, lba, number;
} Fcb;

/* Each returns as the call it serves does; a failure also sets fcb->error. A missing function makes the call fail. */
typedef struct Dcb {
    const char *name;
    uint32_t flags, sector_size;
    const char *description;
    void (*init)(void);
    int (*open)(Fcb *, const char *path, uint32_t mode); /* 0: opened */
    int (*in_out)(Fcb *, int command, int length);
    int (*close)(Fcb *); /* 0: closed */
    int (*ioctl)(Fcb *, int command, int argument);
    int (*read)(Fcb *, void *to, int length);
    int (*write)(Fcb *, const void *from, int length);
    int (*erase)(Fcb *, const char *path); /* 0: done; also undelete, format, rename, cd, testdevice */
    int (*undelete)(Fcb *, const char *path);
    void *(*firstfile)(Fcb *, const char *pattern, void *entry);
    void *(*nextfile)(Fcb *, void *entry);
    int (*format)(Fcb *);
    int (*cd)(Fcb *, const char *path);
    int (*rename)(Fcb *, const char *from, Fcb *, const char *to);
    void (*remove)(void);
    int (*testdevice)(Fcb *, const char *path);
} Dcb;

typedef struct {
    char name[20];
    uint32_t attribute, size, next, lba, reserved;
} DirEntry;

#define ERR_NOT_FOUND 0x02
#define ERR_BAD_HANDLE 0x09
#define ERR_IO 0x10
#define ERR_EXISTS 0x11
#define ERR_OTHER_DEVICE 0x12
#define ERR_UNKNOWN_DEVICE 0x13
#define ERR_ALIGNMENT 0x16
#define ERR_NO_HANDLE 0x18
#define ERR_FULL 0x1c

extern const Dcb cdrom_device;

#endif
