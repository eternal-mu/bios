/* SPDX-License-Identifier: MPL-2.0 */
/* The file calls over the device table. */
#include "../../include/cd.h"
#include "../../include/files.h"
#include "../../include/kernel.h"

#define FILES 16
#define DEVICES 10

static Fcb files[FILES];
static Dcb devices[DEVICES];
static Fcb search; /* firstfile/nextfile keep their own block, so open files are not disturbed */
static int last_error;

static int fail(int error) {
    last_error = error;
    return -1;
}

static int same_name(const char *device, const char *name, size_t length) {
    return device && strlen(device) == length && !memcmp_exact(device, name, length);
}

static Dcb *device_called(const char *name, size_t length) {
    for (int i = 0; i < DEVICES; i++)
        if (same_name(devices[i].name, name, length)) return &devices[i];
    return 0;
}

static int hex_digit(char c) { return c >= '0' && c <= '9' ? c - '0' : (c | 0x20) >= 'a' && (c | 0x20) <= 'f' ? (c | 0x20) - 'a' + 10 : -1; }

/* "name[port]:path": the device, the port into fcb, the rest returned. The port is the run of hex digits that ends what is before the colon. */
static const char *bind(Fcb *fcb, const char *path) {
    size_t colon = 0, n;
    if (!path) return 0;
    while (path[colon] && path[colon] != ':') colon++;
    for (n = colon; n && hex_digit(path[n - 1]) >= 0; n--) {}
    Dcb *device = device_called(path, n);
    if (!device || !path[colon]) return 0;
    uint32_t port = 0;
    for (; n < colon; n++) port = port << 4 | (uint32_t)hex_digit(path[n]);
    fcb->device = device;
    fcb->port = port;
    return path + colon + 1;
}

static void prepare(Fcb *fcb, uint32_t mode) {
    memset(fcb, 0, sizeof *fcb);
    fcb->mode = mode ? mode : 1; /* 0 marks a free block */
    fcb->number = (uint32_t)(fcb - files);
}

static Fcb *held(int fd) {
    if (fd >= 0 && fd < FILES && files[fd].mode) return &files[fd];
    last_error = ERR_BAD_HANDLE;
    return 0;
}

static int open_at(int fd, const char *path, uint32_t mode) {
    Fcb *fcb = &files[fd];
    prepare(fcb, mode);
    const char *rest = bind(fcb, path);
    int error = !rest ? ERR_UNKNOWN_DEVICE : !fcb->device->open ? ERR_BAD_HANDLE : 0;
    if (!error && fcb->device->open(fcb, rest, mode)) error = fcb->error;
    if (!error) {
        fcb->mode = mode; /* the in-use flags are the mode as given: with 0 the block is not held */
        return fd;
    }
    fcb->mode = 0;
    return fail(error);
}

static int open_(const char *path, uint32_t mode) {
    for (int fd = 2; fd < FILES; fd++)
        if (!files[fd].mode) return open_at(fd, path, mode);
    return fail(ERR_NO_HANDLE);
}

static int lseek_(int fd, int offset, int from) {
    Fcb *f = held(fd);
    if (!f) return -1;
    if (from < 0 || from > 2) return fail(f->error = ERR_ALIGNMENT);
    if (from != 2) f->position = (from ? f->position : 0) + (uint32_t)offset; /* 2 only reports */
    return (int)f->position;
}

static int transferred(Fcb *f, int got) {
    if (got < 0) last_error = (int)f->error;
    return got;
}

/* A character device moves its bytes through in_out, which finds them in the file block. */
static int through(Fcb *f, void *at, int length, int command) {
    if (!f->device->in_out) return fail(f->error = ERR_BAD_HANDLE);
    f->buffer = at;
    f->length = (uint32_t)length;
    return transferred(f, f->device->in_out(f, command, length));
}

static int read_(int fd, void *to, int length) {
    Fcb *f = held(fd);
    if (!f) return -1;
    if (f->device->flags & 1) return through(f, to, length, 1);
    if (!f->device->read) return fail(f->error = ERR_BAD_HANDLE);
    return transferred(f, f->device->read(f, to, length));
}

static int write_(int fd, const void *from, int length) {
    Fcb *f = held(fd);
    if (!f) return -1;
    if (f->device->flags & 1) return through(f, (void *)from, length, 2);
    if (!f->device->write) return fail(f->error = ERR_BAD_HANDLE);
    return transferred(f, f->device->write(f, from, length));
}

static int close_(int fd) {
    Fcb *f = held(fd);
    if (!f) return -1;
    int refused = f->device->close && f->device->close(f);
    f->mode = 0; /* free either way */
    return refused ? fail((int)f->error) : fd;
}

static int ioctl_(int fd, int command, int argument) {
    Fcb *f = held(fd);
    if (!f) return -1;
    if (!f->device->ioctl) return fail(f->error = ERR_ALIGNMENT);
    int got = f->device->ioctl(f, command, argument);
    if (got == -1) return transferred(f, got), 0;
    return got == 0 || got == 5 ? 1 : got;
}

static int isatty_(int fd) {
    Fcb *f = held(fd);
    return f ? (int)(f->device->flags >> 1 & 1) : 0;
}

static int getc_(int fd) {
    signed char c;
    return read_(fd, &c, 1) == 1 ? c : -1; /* sign-extended, as documented */
}

static int putc_(int c, int fd) {
    char byte = (char)c;
    return write_(fd, &byte, 1) == 1 ? 1 : -1;
}

static int get_errno(void) { return last_error; }
static int get_error(int fd) {
    Fcb *f = held(fd);
    return f ? (int)f->error : -1;
}

/* The calls that name a device or a file without a handle. */
#define NAMED(fcb, path, rest, function, otherwise)                                      \
    Fcb fcb = {0};                                                                       \
    fcb.mode = 1;                                                                        \
    const char *rest = bind(&fcb, path);                                                 \
    if (!rest || !fcb.device->function) {                                                \
        last_error = rest ? ERR_BAD_HANDLE : ERR_UNKNOWN_DEVICE;                         \
        return otherwise;                                                                \
    }

static int named_result(Fcb *f, int ok) {
    if (!ok) last_error = (int)f->error;
    return ok;
}

static int cd_(const char *path) {
    NAMED(f, path, rest, cd, 0)
    return named_result(&f, !f.device->cd(&f, rest)); /* the disc's own answers nonzero: B0:40 gives 0 for it, moved or not */
}

static int format_(const char *path) {
    NAMED(f, path, rest, format, 0)
    return named_result(&f, !f.device->format(&f));
}

static int erase_(const char *path) {
    NAMED(f, path, rest, erase, 0)
    return named_result(&f, !f.device->erase(&f, rest));
}

static int undelete_(const char *path) {
    NAMED(f, path, rest, undelete, 0)
    return named_result(&f, !f.device->undelete(&f, rest));
}

static int rename_(const char *from, const char *to) {
    NAMED(f, from, rest, rename, 0)
    Fcb g = {0};
    g.mode = 1;
    const char *new_rest = bind(&g, to);
    if (!new_rest || g.device != f.device) {
        last_error = 0x12;
        return 0;
    }
    return named_result(&f, !f.device->rename(&f, rest, &g, new_rest));
}

/* The device's letters are enough: no colon needed. */
static int testdevice_(const char *path) {
    size_t n = 0;
    if (!path) return 0;
    while ((path[n] | 0x20) >= 'a' && (path[n] | 0x20) <= 'z') n++;
    Fcb f = {0};
    f.mode = 1;
    f.device = device_called(path, n);
    return f.device && f.device->testdevice && !f.device->testdevice(&f, path + n);
}

static void *firstfile_(const char *pattern, void *entry) {
    prepare(&search, 1);
    const char *rest = bind(&search, pattern);
    if (!rest || !search.device->firstfile) return 0;
    return search.device->firstfile(&search, rest, entry);
}

static void *nextfile_(void *entry) {
    if (!search.device || !search.device->nextfile) return 0;
    return search.device->nextfile(&search, entry);
}

static int add_device(const Dcb *device) {
    for (int i = 0; i < DEVICES; i++) {
        if (devices[i].name) continue;
        devices[i] = *device;
        if (devices[i].init) devices[i].init();
        return 1;
    }
    return 0;
}

static int del_device(const char *name) {
    Dcb *device = name ? device_called(name, strlen(name)) : 0;
    if (!device) return 0;
    if (device->remove) device->remove();
    memset(device, 0, sizeof *device);
    return 1;
}

/* ---- the dummy terminal (psx-spx, "BIOS TTY Console"): takes everything, gives nothing ---- */
static int tty_open(Fcb *f, const char *path, uint32_t mode) {
    (void)f;
    (void)path;
    (void)mode;
    return 0;
}
static int tty_in_out(Fcb *f, int command, int length) {
    (void)f;
    return command == 2 ? length : 0;
}
static int tty_test(Fcb *f, const char *path) {
    (void)f;
    (void)path;
    return 0;
}
static const Dcb tty_device = {.name = "tty", .flags = 1, .sector_size = 1, .description = "dummy terminal", .open = tty_open,
                               .in_out = tty_in_out, .testdevice = tty_test};

static void open_standard(void) {
    open_at(0, "tty00:", 1);
    open_at(1, "tty00:", 2);
}

static void flush_standard(void) { open_standard(); }
static void redirect(int flag) {
    (void)flag;
    open_standard();
}

static void install_devices(int flag) {
    (void)flag;
    memset(files, 0, sizeof files);
    memset(devices, 0, sizeof devices);
    search.device = 0;
    LOW32(0x140) = (uint32_t)files;
    LOW32(0x144) = sizeof files;
    LOW32(0x150) = (uint32_t)devices;
    LOW32(0x154) = sizeof devices;
    add_device(&tty_device);
    add_device(&cdrom_device);
    open_standard();
}

/* The memory card code's: its device goes back in with the others. */
extern void card_add_device(void) __attribute__((weak));

static void devices_again(int flag) {
    install_devices(flag);
    if (card_add_device) card_add_device();
}

static int add_cdrom(void) {
    if (!device_called("cdrom", 5)) add_device(&cdrom_device);
    return 1;
}
static int add_card(void) {
    if (card_add_device && !device_called("bu", 2)) card_add_device();
    return 1;
}
static int add_nothing(void) { return 1; }
static void print_devices(void) {}

void files_install(void) {
    devices_again(0);
    setB(0x32, open_);
    setB(0x33, lseek_);
    setB(0x34, read_);
    setB(0x35, write_);
    setB(0x36, close_);
    setB(0x37, ioctl_);
    setB(0x39, isatty_);
    setB(0x3a, getc_);
    setB(0x3b, putc_);
    setB(0x40, cd_);
    setB(0x41, format_);
    setB(0x42, firstfile_);
    setB(0x43, nextfile_);
    setB(0x44, rename_);
    setB(0x45, erase_);
    setB(0x46, undelete_);
    setB(0x47, add_device);
    setB(0x48, del_device);
    setB(0x49, print_devices);
    setB(0x54, get_errno);
    setB(0x55, get_error);
    setB(0x59, testdevice_);
    setC(0x12, devices_again);
    setC(0x13, flush_standard);
    setC(0x1b, redirect);
    setA(0x5c, tty_open); /* the A(5Bh)-(6Eh) entries psx-spx names as the devices' own functions */
    setA(0x5d, tty_in_out);
    setA(0x5f, cdrom_device.open);
    setA(0x60, cdrom_device.read);
    setA(0x62, cdrom_device.firstfile);
    setA(0x63, cdrom_device.nextfile);
    setA(0x64, cdrom_device.cd);
    setA(0x96, add_cdrom);
    setA(0x97, add_card);
    setA(0x98, add_nothing);
    setA(0x99, add_nothing);
}
