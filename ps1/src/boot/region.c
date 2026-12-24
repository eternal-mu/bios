/* SPDX-License-Identifier: MPL-2.0 */
/* The console's region from its video clock, for a drive that does not name Europe: with no disc, or with a drive that answers no region test.
   A console keeps its own region's video clock in either video mode (psx-spx, "GPU Timings"), so a scanline timed against the CPU tells which.
   In the PAL mode 200 lines of 3406 video cycles are 53710 ticks of CPU clock / 8 at 53.693175 MHz (NTSC) and 54204 at 53.203425 MHz (PAL). */
#include "../../include/boot.h"

/* Anywhere between the two figures tells a console's region. Nearer the lower one, for a machine that times the PAL line a little short. */
#define PAL_OVER 53880u
#define PAL_UP_TO 54451u /* half their distance above the PAL figure: a higher count is neither's */

int clock_is_pal(uint32_t ticks) { return ticks > PAL_OVER && ticks <= PAL_UP_TO; }
