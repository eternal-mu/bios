/* SPDX-License-Identifier: MPL-2.0 */
/* The free real-shaped cart: cl65 -t lynx puts its own signed minimal bootloader (one encrypted frame of one block)
   in front of this program, which the bootloader then reads from the cart with RCART0 and no new address. */
int main(void)
{
    volatile unsigned sum = 0;
    unsigned i;
    for (i = 0; i < 100; ++i) {
        sum += i;
    }
    return 0;
}
