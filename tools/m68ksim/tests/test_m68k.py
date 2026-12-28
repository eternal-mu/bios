# SPDX-License-Identifier: MPL-2.0
"""The simulator on small assembled routines with known answers. Skipped without the m68k binutils."""
import unittest

from m68ksim import asm, m68k


def run(body: str, **regs):
    code, _ = asm.assemble("        .text\n%s\n        rts\n" % body, 0x1000)
    cpu = m68k.CPU()
    cpu.load(0x1000, code)
    cpu.a[7] = 0x8000
    for name, value in regs.items():
        getattr(cpu, name[0])[int(name[1])] = value
    cpu.call(0x1000)
    return cpu


@unittest.skipUnless(asm.available(), "no m68k binutils")
class SimulatorTest(unittest.TestCase):
    def test_moves_keep_the_rest_of_a_register_and_set_flags(self):
        cpu = run("move.b #0x80, d0\n movea.w #0x8000, a0\n moveq #-1, d1", d0=0x11223344)
        self.assertEqual((cpu.d[0], cpu.a[0], cpu.d[1], cpu.n), (0x11223380, 0xFFFF8000, 0xFFFFFFFF, 1))

    def test_loops_memory_and_addressing_modes(self):
        cpu = run("""lea 0x2000, a0
 moveq #9, d1
1: move.w d1, (a0)+
 dbf d1, 1b
 lea 0x2000, a0
 moveq #0, d0
 moveq #9, d1
2: add.w (a0)+, d0
 dbf d1, 2b
 moveq #4, d2
 move.w -4(a0), d3
 move.w -20(a0,d2.w), d4
 move.b table(pc,d2.w), d5
 bra 3f
table: .byte 1,2,3,4,5,6
3:""")
        self.assertEqual((cpu.d[0], cpu.d[3], cpu.d[4], cpu.d[5]), (45, 1, 7, 5))

    def test_arithmetic_flags(self):
        cpu = run("move.w #0x7FFF, d0\n addq.w #1, d0\n scs d1\n svs d2\n cmpi.w #1, d0\n slt d3\n shi d4")
        self.assertEqual((cpu.d[0] & 0xFFFF, cpu.d[1] & 0xFF, cpu.d[2] & 0xFF, cpu.d[3] & 0xFF, cpu.d[4] & 0xFF),
                         (0x8000, 0, 0xFF, 0xFF, 0xFF))

    def test_shifts_rotates_and_bits(self):
        cpu = run("""move.w #0x8001, d0
 rol.w #1, d0
 move.w #0x8000, d1
 asr.w #3, d1
 move.l #1, d2
 moveq #20, d3
 lsl.l d3, d2
 bset #31, d4
 btst #0, d0
 sne d5
 move.b #1, d6
 lsr.b #1, d6
 roxl.b #1, d6""")
        self.assertEqual((cpu.d[0], cpu.d[1], cpu.d[2], cpu.d[4], cpu.d[5] & 0xFF, cpu.d[6]),
                         (3, 0xF000, 1 << 20, 0x80000000, 0xFF, 1))

    def test_calls_stack_and_movem(self):
        cpu = run("""movem.l d0-d1/a0, -(sp)
 moveq #0, d0
 moveq #0, d1
 suba.l a0, a0
 bsr.s 1f
 movem.l (sp)+, d0-d1/a0
 bra.s 2f
1: pea 7
 move.l (sp)+, d7
 rts
2:""", d0=1, d1=2, a0=3)
        self.assertEqual((cpu.d[0], cpu.d[1], cpu.a[0], cpu.d[7], cpu.a[7]), (1, 2, 3, 7, 0x8000))

    def test_multiply_divide_swap_ext_exg_compare_memory(self):
        cpu = run("""move.w #300, d0
 mulu #300, d0
 move.l d0, d1
 divu #7, d1
 move.b #0x80, d2
 ext.w d2
 move.l #0x12345678, d3
 swap d3
 exg d3, a1
 lea 2f(pc), a2
 lea 2f(pc), a3
 cmpm.b (a2)+, (a3)+
 seq d4
 bra.s 3f
2: .ascii "ab"
3:""")
        self.assertEqual((cpu.d[0], cpu.d[1], cpu.d[2] & 0xFFFF, cpu.a[1], cpu.d[4] & 0xFF),
                         (90000, (90000 % 7) << 16 | 90000 // 7, 0xFF80, 0x56781234, 0xFF))

    def test_an_unknown_opcode_raises(self):
        cpu = m68k.CPU()
        cpu.load(0x1000, b"\x4e\x72")           # STOP
        cpu.a[7] = 0x8000
        with self.assertRaises(m68k.Unknown):
            cpu.call(0x1000)


if __name__ == "__main__":
    unittest.main()
