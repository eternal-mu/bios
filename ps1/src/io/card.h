/* SPDX-License-Identifier: MPL-2.0 */
/* Between the card's sector work (card.c) and the "bu" device (budev.c). Ports: 00h-03h slot 1, 10h-13h slot 2. */
#ifndef CARD_H
#define CARD_H

#include "../../include/files.h"
#include "../../include/io.h"

#define SLOT(port) ((int)((port) >> 4 & 1))

extern BuCard card_directory[2];
extern uint32_t card_generation[2]; /* counts the card changes a slot has seen: an open file holds the one it was opened under */

int card_refresh(int port); /* the directory is the card's, read if need be: 0 or a file error number */
int card_refresh_formatting(int port); /* the same, for open and firstfile: _card_auto formats an unformatted card */
int card_format(int port);
int card_transfer(int port, uint32_t sector, uint8_t *data, int writing, int allow_new); /* a CARD_ code */
Media card_media(int port);
int card_busy(int slot);
void card_drain(int slot); /* finishes what the slot has going */
void card_sector_event(int port, int result); /* F0000011h for a sector a call has moved */
void card_done_event(int port);               /* F4000001h,4 */
void card_queue_file(Fcb *file, void *buffer, uint32_t sectors, int writing);
void card_auto_reset(void);

#endif
