/* SPDX-License-Identifier: MPL-2.0 */
/* For test_return.py: counts its starts in the power-on clear memory, which only power-on clears, and calls the BIOS's screen each time, as a
 * program does when the player holds the soft-reset buttons. */
typedef unsigned int u32;
#define R32(a) (*(volatile u32 *)(a))

void probe_main(void)
{
    R32(0x26000210) = R32(0x26000210) + 1;
    ((void (*)(void))R32(0x0600026C))();
}
