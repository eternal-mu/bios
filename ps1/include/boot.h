/* SPDX-License-Identifier: MPL-2.0 */
/* The boot code, which stays in ROM. It keeps no initialised variables: its .data would not be writable. */
#ifndef BOOT_H
#define BOOT_H

#include <stdint.h>

void video_start(int pal, int quiet); /* the display, its ground and the vertical blank element; quiet: nothing to animate */
void video_no_disc(void);    /* once the animation is over: the finished picture and the message */
int video_finished(void);
void video_wait(int frames);
void video_stop(void);
void jingle_tick(uint32_t frame, uint32_t frames); /* the boot jingle, once a frame of the animation (jingle.c) */
void hardware_start(void);   /* SPU, DMA and GTE as a program finds them */
void gte_start(void);
int console_is_pal(void);            /* times the video clock: resets the GPU and counters 1 and 2 */
int clock_is_pal(uint32_t ticks);    /* its decision: CPU clock / 8 ticks in 200 scanlines of the PAL mode */

#endif
