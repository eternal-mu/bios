/* SPDX-License-Identifier: MPL-2.0 */
/* The boot code, which stays in ROM. It keeps no initialised variables: its .data would not be writable. */
#ifndef BOOT_H
#define BOOT_H

void video_start(int pal, int quiet); /* the display, its ground and the vertical blank element; quiet: nothing to animate */
void video_no_disc(void);    /* once the animation is over: the finished picture and the message */
int video_finished(void);
void video_wait(int frames);
void video_stop(void);
void hardware_start(void);   /* SPU, DMA and GTE as a program finds them */
void gte_start(void);

#endif
