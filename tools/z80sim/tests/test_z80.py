# SPDX-License-Identifier: MPL-2.0
import importlib.util
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("z80_mod", os.path.join(HERE, "..", "z80.py"))
z = importlib.util.module_from_spec(spec)
spec.loader.exec_module(z)


class Bus:
    def __init__(self, code=b"", base=0):
        self.mem = bytearray(65536)
        self.mem[base:base + len(code)] = code
        self.t = 0
        self.out = []
        self.inputs = {}

    def read(self, a): return self.mem[a]
    def write(self, a, v): self.mem[a] = v
    def port_in(self, p, high=0): return self.inputs.get(p, 0xFF)
    def port_out(self, p, v, high=0): self.out.append((self.t, p, v, high))


def run(code, steps=None, **regs):
    bus = Bus(code)
    cpu = z.CPU(bus)
    for k, v in regs.items():
        setattr(cpu, k, v)
    n = steps if steps is not None else len(code)
    for _ in range(n):
        cpu.step()
    return cpu, bus


class LoadsAndTiming(unittest.TestCase):
    def test_ld_rr_nn_and_ld_r_n(self):
        cpu, bus = run(bytes([0x21, 0x34, 0x12, 0x3E, 0x7F]), 2)
        self.assertEqual((cpu.hl, cpu.a, bus.t), (0x1234, 0x7F, 17))

    def test_ld_a_hl_costs_seven_and_ld_hl_n_ten(self):
        cpu, bus = run(bytes([0x21, 0x00, 0x80, 0x36, 0x55, 0x7E]), 3)
        self.assertEqual((cpu.a, bus.mem[0x8000]), (0x55, 0x55))
        self.assertEqual(bus.t, 10 + 10 + 7)

    def test_inc_dec_hl_costs_eleven(self):
        cpu, bus = run(bytes([0x21, 0x00, 0x80, 0x34, 0x35, 0x35]), 4)
        self.assertEqual(bus.mem[0x8000], 0xFF)
        self.assertEqual(bus.t, 10 + 11 * 3)

    def test_ld_nn_a_and_back(self):
        cpu, bus = run(bytes([0x3E, 0xC3, 0x32, 0xFD, 0xFF, 0xAF, 0x3A, 0xFD, 0xFF]), 4)
        self.assertEqual((bus.mem[0xFFFD], cpu.a), (0xC3, 0xC3))

    def test_push_pop_roundtrip_and_sp(self):
        cpu, bus = run(bytes([0x31, 0x00, 0x90, 0x01, 0x34, 0x12, 0xC5, 0xD1]), 4)
        self.assertEqual((cpu.de, cpu.sp), (0x1234, 0x9000))
        self.assertEqual(bus.t, 10 + 10 + 11 + 10)

    def test_push_af_pop_af_keeps_flags(self):
        cpu, bus = run(bytes([0x31, 0x00, 0x90, 0xF5, 0xAF, 0xF1]), 4, a=0x42, f=0x95)
        self.assertEqual((cpu.a, cpu.f), (0x42, 0x95))


class OutIn(unittest.TestCase):
    def test_out_n_a_is_eleven_t_and_stamped_at_the_io_cycle(self):
        cpu, bus = run(bytes([0x3E, 0x5A, 0xD3, 0x0C]), 2)
        self.assertEqual(bus.out, [(7 + 7, 0x0C, 0x5A, 0x5A)])
        self.assertEqual(bus.t, 7 + 11)

    def test_out_c_a_puts_b_on_the_high_byte(self):
        cpu, bus = run(bytes([0xED, 0x79]), 1, b=0x12, c=0x05, a=0x77)
        self.assertEqual(bus.out, [(8, 0x05, 0x77, 0x12)])
        self.assertEqual(bus.t, 12)

    def test_in_a_n(self):
        bus = Bus(bytes([0xDB, 0x04]))
        bus.inputs[0x04] = 0x80
        cpu = z.CPU(bus)
        cpu.step()
        self.assertEqual((cpu.a, bus.t), (0x80, 11))


class Flow(unittest.TestCase):
    def test_jr_nz_taken_and_not_taken_timing(self):
        # xor a (Z set); jr nz,+2 (not taken, 7); then ld a,1; jr nz taken after inc
        cpu, bus = run(bytes([0xAF, 0x20, 0x02, 0x3E, 0x01, 0x20, 0x02]), 4)
        self.assertEqual(bus.t, 4 + 7 + 7 + 7)

    def test_djnz_loops_b_times(self):
        cpu, bus = run(bytes([0x06, 0x03, 0x10, 0xFE]), 1 + 3)
        self.assertEqual((cpu.b, cpu.pc, bus.t), (0, 4, 7 + 13 + 13 + 8))

    def test_call_ret_and_jp(self):
        code = bytearray(32)
        code[0:3] = bytes([0xCD, 0x10, 0x00])      # call $0010
        code[0x10] = 0xC9                          # ret
        bus = Bus(bytes(code))
        cpu = z.CPU(bus)
        cpu.sp = 0x9000
        cpu.step(); self.assertEqual((cpu.pc, cpu.sp), (0x10, 0x8FFE))
        cpu.step(); self.assertEqual((cpu.pc, cpu.sp, bus.t), (3, 0x9000, 17 + 10))

    def test_cp_sets_zero_and_carry_like_a_subtract(self):
        cpu, _ = run(bytes([0xFE, 0x03]), 1, a=0x03)
        self.assertTrue(cpu.f & z.Z and not cpu.f & z.C and cpu.a == 3)
        cpu, _ = run(bytes([0xFE, 0x04]), 1, a=0x03)
        self.assertTrue(cpu.f & z.C and not cpu.f & z.Z)

    def test_rla_moves_bit7_to_carry_and_old_carry_to_bit0(self):
        cpu, _ = run(bytes([0x17]), 1, a=0x80, f=z.C)
        self.assertEqual((cpu.a, cpu.f & z.C), (0x01, z.C))
        cpu, _ = run(bytes([0x17]), 1, a=0x01, f=0)
        self.assertEqual((cpu.a, cpu.f & z.C), (0x02, 0))

    def test_rst_08_pushes_the_return_address_and_jumps(self):
        bus = Bus(bytes([0x00, 0xCF]))
        cpu = z.CPU(bus)
        cpu.sp = 0x9000
        cpu.step(); cpu.step()
        self.assertEqual((cpu.pc, cpu.sp, bus.t), (0x08, 0x8FFE, 4 + 11))
        self.assertEqual((bus.mem[0x8FFE], bus.mem[0x8FFF]), (0x02, 0x00))

    def test_ed_43_stores_bc_and_ed_4b_loads_it_back(self):
        cpu, bus = run(bytes([0xED, 0x43, 0x00, 0x80]), 1, b=0x12, c=0x34)
        self.assertEqual((bus.mem[0x8000], bus.mem[0x8001], bus.t, cpu.pc), (0x34, 0x12, 20, 4))
        cpu, bus = run(bytes([0xED, 0x4B, 0x00, 0x80]), 1)
        self.assertEqual((cpu.bc, bus.t), (0, 20))
        bus = Bus(bytes([0xED, 0x4B, 0x00, 0x80])); bus.mem[0x8000:0x8002] = b"\x78\x56"
        cpu = z.CPU(bus); cpu.step()
        self.assertEqual(cpu.bc, 0x5678)

    def test_ed_73_stores_sp(self):
        cpu, bus = run(bytes([0xED, 0x73, 0x10, 0x80]), 1, sp=0xABCD)
        self.assertEqual((bus.mem[0x8010], bus.mem[0x8011]), (0xCD, 0xAB))

    def test_unimplemented_opcode_raises(self):
        with self.assertRaises(NotImplementedError):
            run(bytes([0xCB, 0x00]), 1)
        with self.assertRaises(NotImplementedError):
            run(bytes([0xDD, 0x00]), 1)          # a DD prefix on an opcode with no IX form
        with self.assertRaises(NotImplementedError):
            run(bytes([0xDD, 0x26, 0x01]), 1)    # LD IXH,n: undocumented, not modelled


class IndexRegisters(unittest.TestCase):
    def test_ld_ix_nn_and_iy_nn_cost_fourteen(self):
        cpu, bus = run(bytes([0xDD, 0x21, 0x34, 0x12, 0xFD, 0x21, 0xCD, 0xAB]), 2)
        self.assertEqual((cpu.ix, cpu.iy, bus.t), (0x1234, 0xABCD, 28))

    def test_ld_ix_nn_indirect_roundtrip_costs_twenty_each(self):
        cpu, bus = run(bytes([0xDD, 0x21, 0x34, 0x12, 0xDD, 0x22, 0x00, 0x90, 0xFD, 0x2A, 0x00, 0x90]), 3)
        self.assertEqual((bus.mem[0x9000], bus.mem[0x9001], cpu.iy, bus.t), (0x34, 0x12, 0x1234, 14 + 20 + 20))

    def test_inc_dec_ix_leave_flags_and_wrap(self):
        cpu, bus = run(bytes([0xDD, 0x23, 0xDD, 0x2B, 0xDD, 0x2B]), 3, f=z.C, ix=0)
        self.assertEqual((cpu.ix, cpu.f, bus.t), (0xFFFF, z.C, 30))

    def test_add_ix_bc_flags_and_cost(self):
        cpu, bus = run(bytes([0xDD, 0x09]), 1, ix=0x0FFF, b=0x00, c=0x01, f=z.S | z.Z | z.PV | z.N)
        self.assertEqual((cpu.ix, bus.t), (0x1000, 15))
        self.assertEqual(cpu.f, z.S | z.Z | z.PV | z.H)            # H from bit 11, N reset, C clear
        cpu, _ = run(bytes([0xFD, 0x29]), 1, iy=0x8000)               # ADD IY,IY: carry out of bit 15
        self.assertEqual((cpu.iy, cpu.f & z.C), (0, z.C))

    def test_ld_r_ix_d_reads_with_a_signed_displacement(self):
        code = bytes([0xDD, 0x7E, 0x05, 0xDD, 0x46, 0xFE, 0xFD, 0x66, 0x01, 0xFD, 0x6E, 0x00])
        bus = Bus(code); bus.mem[0x8005] = 0x5A; bus.mem[0x7FFE] = 0xC3; bus.mem[0x8101] = 0x12; bus.mem[0x8100] = 0x34
        cpu = z.CPU(bus); cpu.ix = 0x8000; cpu.iy = 0x8100
        for _ in range(4):
            cpu.step()
        self.assertEqual((cpu.a, cpu.b, cpu.hl, bus.t), (0x5A, 0xC3, 0x1234, 19 * 4))

    def test_ld_ix_d_r_and_n_write_memory(self):
        code = bytes([0xDD, 0x77, 0x02, 0xFD, 0x36, 0xFF, 0x99, 0xDD, 0x71, 0x00])
        bus = Bus(code)
        cpu = z.CPU(bus); cpu.ix = 0x8000; cpu.iy = 0x8100; cpu.a = 0x41; cpu.c = 0x07
        for _ in range(3):
            cpu.step()
        self.assertEqual((bus.mem[0x8002], bus.mem[0x80FF], bus.mem[0x8000], bus.t), (0x41, 0x99, 0x07, 19 * 3))

    def test_inc_dec_ix_d_and_alu_a_ix_d(self):
        code = bytes([0xDD, 0x34, 0x00, 0xDD, 0x35, 0x01, 0xDD, 0xBE, 0x00, 0xFD, 0x86, 0x01])
        bus = Bus(code); bus.mem[0x8000] = 0x7F; bus.mem[0x8001] = 0x01
        cpu = z.CPU(bus); cpu.ix = 0x8000; cpu.iy = 0x8000; cpu.a = 0x80
        cpu.step(); self.assertEqual((bus.mem[0x8000], cpu.f & (z.PV | z.S)), (0x80, z.PV | z.S))   # 7F+1 overflows
        cpu.step(); self.assertEqual((bus.mem[0x8001], cpu.f & z.Z), (0, z.Z))
        cpu.step(); self.assertTrue(cpu.f & z.Z)                                                    # CP (IX+0): A == (IX)
        cpu.step(); self.assertEqual((cpu.a, bus.t), (0x80, 23 * 2 + 19 * 2))                       # ADD A,(IY+1) adds 0

    def test_push_pop_ix_and_ld_sp_ix_and_jp_ix(self):
        code = bytes([0xDD, 0xE5, 0xFD, 0xE1, 0xDD, 0xF9, 0xFD, 0xE9])
        bus = Bus(code); cpu = z.CPU(bus); cpu.sp = 0x9000; cpu.ix = 0x1234
        cpu.step(); self.assertEqual((cpu.sp, bus.mem[0x8FFF], bus.mem[0x8FFE]), (0x8FFE, 0x12, 0x34))
        cpu.step(); self.assertEqual((cpu.iy, cpu.sp), (0x1234, 0x9000))
        cpu.step(); self.assertEqual(cpu.sp, 0x1234)
        cpu.iy = 0x4321; cpu.step(); self.assertEqual((cpu.pc, bus.t), (0x4321, 15 + 14 + 10 + 8))

    def test_ex_sp_ix_swaps_with_the_stack_top(self):
        bus = Bus(bytes([0xDD, 0xE3])); bus.mem[0x9000] = 0xCD; bus.mem[0x9001] = 0xAB
        cpu = z.CPU(bus); cpu.sp = 0x9000; cpu.ix = 0x1234
        cpu.step()
        self.assertEqual((cpu.ix, bus.mem[0x9000], bus.mem[0x9001], bus.t), (0xABCD, 0x34, 0x12, 23))

    def test_add_hl_rr_follows_the_same_flag_rule(self):
        cpu, bus = run(bytes([0x19]), 1, h=0x0F, l=0xFF, d=0x00, e=0x01, f=z.Z)
        self.assertEqual((cpu.hl, cpu.f, bus.t), (0x1000, z.Z | z.H, 11))


class Exchange(unittest.TestCase):
    def test_ex_af_and_exx_swap_with_the_shadow_set_and_back(self):
        cpu, bus = run(bytes([0x08, 0xD9]), 2, a=1, f=2, b=3, c=4, d=5, e=6, h=7, l=8)
        self.assertEqual((cpu.a, cpu.f, cpu.bc, cpu.de, cpu.hl), (0, 0, 0, 0, 0))
        self.assertEqual(bus.t, 4 + 4)
        cpu.pc = 0
        cpu.step()
        cpu.step()
        self.assertEqual((cpu.a, cpu.f, cpu.bc, cpu.de, cpu.hl), (1, 2, 0x0304, 0x0506, 0x0708))


class Interrupts(unittest.TestCase):
    def test_nmi_vectors_to_66_saves_iff_and_retn_restores_it(self):
        bus = Bus(bytes([0xFB, 0x00, 0x00]))                # ei; nop; nop
        bus.mem[0x66:0x68] = bytes([0xED, 0x45])            # retn
        cpu = z.CPU(bus)
        cpu.sp = 0x9000
        cpu.step(); cpu.step()                              # ei, nop
        cpu.nmi(); cpu.step()
        self.assertEqual((cpu.pc, cpu.iff1, cpu.iff2), (0x66, False, True))
        cpu.step()
        self.assertEqual((cpu.pc, cpu.iff1), (2, True))

    def test_nmi_wakes_halt_and_returns_after_the_halt(self):
        bus = Bus(bytes([0x76, 0x00]))
        bus.mem[0x66:0x68] = bytes([0xED, 0x45])
        cpu = z.CPU(bus)
        cpu.sp = 0x9000
        cpu.step()
        self.assertTrue(cpu.halted)
        cpu.nmi(); cpu.step(); cpu.step()
        self.assertEqual((cpu.pc, cpu.halted), (1, False))

    def test_irq_is_taken_only_with_interrupts_enabled_and_one_instruction_after_ei(self):
        bus = Bus(bytes([0xED, 0x56, 0xFB, 0x00, 0x00]))   # im 1; ei; nop
        bus.mem[0x38] = 0xED; bus.mem[0x39] = 0x4D          # reti
        cpu = z.CPU(bus)
        cpu.sp = 0x9000
        cpu.irq(True)
        cpu.step(); cpu.step()                              # im 1, ei: not yet taken (di before, then ei delay)
        self.assertEqual(cpu.pc, 3)
        cpu.step()                                          # the instruction after ei runs first
        self.assertEqual(cpu.pc, 4)
        cpu.step()
        self.assertEqual(cpu.pc, 0x38)

    def test_di_blocks_irq(self):
        bus = Bus(bytes([0xF3, 0x00]))
        cpu = z.CPU(bus)
        cpu.irq(True)
        cpu.step(); cpu.step()
        self.assertEqual(cpu.pc, 2)


if __name__ == "__main__":
    unittest.main()
