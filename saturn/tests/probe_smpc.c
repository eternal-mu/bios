/* SPDX-License-Identifier: MPL-2.0 */
/* A first-read program for test_screen.py: reads the clock and the settings bytes as a program would (INTBACK status) and leaves them at
 * 0x060A0000: done, the year in BCD, the four settings bytes, whether the clock was ever set. Then asks for the BIOS's screen (SYS_EXECDMP). */

#define R8(a) (*(volatile unsigned char *)(a))
#define SMPC_IREG(n) R8(0x20100001 + 2 * (n))
#define SMPC_COMREG R8(0x2010001F)
#define SMPC_OREG(n) R8(0x20100021 + 2 * (n))
#define SMPC_SF R8(0x20100063)
#define RESULT ((volatile unsigned int *)0x260A0000)

void probe_main(void);
void probe_main(void)
{
    unsigned int i, smem = 0;
    while (SMPC_SF & 1) {}
    SMPC_IREG(0) = 0x01;
    SMPC_IREG(1) = 0x00;
    SMPC_IREG(2) = 0xF0;
    SMPC_SF = 1;
    SMPC_COMREG = 0x10;
    while (SMPC_SF & 1) {}
    for (i = 0; i < 4; i++)
        smem = smem << 8 | SMPC_OREG(12 + i);
    RESULT[1] = SMPC_OREG(1) << 8 | SMPC_OREG(2);
    RESULT[2] = smem;
    RESULT[3] = SMPC_OREG(0) >> 7;
    RESULT[0] = 0x600D;
    (*(void (**)(void))0x0600026C)();
}
