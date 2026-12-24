/* SPDX-License-Identifier: MPL-2.0 */
/* The pads and memory card interface (psx-spx, "Controllers and Memory Cards", "BIOS Memory Card Functions"). wire.c and bu.c have
   no hardware in them, so ps1/test_*.py also compiles them on the host. */
#ifndef IO_H
#define IO_H

#include <stddef.h>
#include <stdint.h>

/* ---- the serial port, as the protocols see it ---- */
typedef struct {
    void (*select)(void *ctx, int slot);
    int (*xfer)(void *ctx, uint8_t out, int wait_ack); /* the byte that came back; -1: an awaited acknowledge never came */
    void (*deselect)(void *ctx);
    void *ctx;
} Wire;

#define PAD_BYTES 0x22
/* What a byte of the output buffer passes on its way to the pad; `on` is all ones while output is on for this poll, else 0. */
typedef uint8_t (*PadFilter)(uint32_t byte, uint32_t on);
/* One poll into a program's buffer: status (00h or FFh), ID, then what the ID says follows. A failed poll writes the status only. output:
   SetPadOutput's buffer for this port or 0; filter: for the first and the second byte of each halfword. */
void wire_pad(const Wire *wire, int slot, uint8_t *buffer, const uint8_t *output, const PadFilter filter[2]);
uint32_t pad_buttons(const uint8_t *buffer); /* PAD_dr's halfword for one pad */

#define CARD_OK 0
#define CARD_ABSENT 1 /* nothing answers */
#define CARD_NEW 2    /* changed since its last write and the caller did not allow that: nothing was sent past the flag */
#define CARD_FAILED 3 /* wrong answer, checksum or end byte */
#define CARD_SECTOR 128

/* port: 00h-03h slot 1, 10h-13h slot 2. was_new: set to whether the card's "changed" flag was up. */
int wire_card_probe(const Wire *wire, int port, int *was_new);
int wire_card_read(const Wire *wire, int port, uint32_t sector, uint8_t *to, int allow_new, int *was_new);
int wire_card_write(const Wire *wire, int port, uint32_t sector, const uint8_t *from, int allow_new, int *was_new);

/* ---- files on a card (psx-spx, "Memory Card Data Format") ---- */
#define BU_FILES 15
#define BU_NAME 20
#define BU_FRAMES 36 /* header, directory, broken sector list: what a load reads */
#define BU_UNFORMATTED 0x100 /* otherwise a bu_ function returns 0 or a file error number */

typedef struct {
    uint32_t (*read)(void *ctx, uint32_t sector, uint8_t *to); /* CARD_ codes */
    uint32_t (*write)(void *ctx, uint32_t sector, const uint8_t *from);
    void *ctx;
} Media;

typedef struct {
    uint32_t state, size;
    uint16_t next;
    char name[BU_NAME + 1];
    uint8_t half; /* XOR of the first half of the frame as the card holds it */
} BuEntry;

typedef struct {
    int loaded;       /* the copy below is what the card holds */
    uint32_t damaged; /* bit n: entry n's frame has a bad checksum: neither a file nor free */
    BuEntry entry[BU_FILES];
    uint32_t broken[20];
} BuCard;

/* Entry n is the directory frame n + 1 and the block n + 1. */
int bu_take(BuCard *card, uint32_t frame_number, const uint8_t *frame); /* one frame of a load, 0 to BU_FRAMES - 1 in order */
int bu_load(BuCard *card, const Media *media);
int bu_format(BuCard *card, const Media *media);
int bu_match(const char *pattern, const char *name, int star);
int bu_next(const BuCard *card, const char *pattern, int deleted, int *cursor); /* an entry, or -1 */
int bu_find(const BuCard *card, const char *name, int deleted);
int bu_create(BuCard *card, const Media *media, const char *name, uint32_t blocks, int *entry);
int bu_erase(BuCard *card, const Media *media, const char *name);
int bu_undelete(BuCard *card, const Media *media, const char *name);
int bu_rename(BuCard *card, const Media *media, const char *from, const char *to);
int32_t bu_sector(const BuCard *card, int entry, uint32_t n); /* the card sector of a file's n-th sector, or -1 */

/* ---- the machine side ---- */
extern const Wire sio_wire;
void card_vblank(void);
void pad_card_start(void);
void pad_card_stop(void);
void pad_set_enabled(int enabled);
void patch_acknowledge(void);  /* patch.s: clears the vertical blank in I_STAT if ChangeClearPAD's flag says so */
uint8_t patch_filter_first(uint32_t byte, uint32_t on);
uint8_t patch_filter_second(uint32_t byte, uint32_t on);
int ChangeClearPAD(int flag); /* src/kernel/patch.s: in RAM, at the address programs call P */
void card_install(void);
void bu_install(void);

#endif
