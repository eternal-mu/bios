# SPDX-License-Identifier: MPL-2.0
import importlib.util
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("mcs48_mod", os.path.join(HERE, "..", "mcs48.py"))
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


def machine(code, at=0):
    bus = m.DefaultBus()
    bus.rom[at:at + len(code)] = bytes(code)
    cpu = m.CPU(bus)
    cpu.pc = at
    return cpu, bus


def run(code, n, **kw):
    cpu, bus = machine(code, **kw)
    for _ in range(n):
        cpu.step()
    return cpu, bus


class Arithmetic(unittest.TestCase):
    def test_add_immediate_sets_carry_and_aux_carry(self):
        cpu, _ = run([0x23, 0xFF, 0x03, 0x01], 2)           # MOV A,#FF ; ADD A,#01
        self.assertEqual((cpu.a, cpu.c, cpu.ac), (0, True, True))

    def test_addc_uses_carry(self):
        cpu, _ = run([0x23, 0xFF, 0x03, 0x01, 0x13, 0x00], 3)   # carry set then ADDC A,#0
        self.assertEqual(cpu.a, 1)

    def test_da_after_bcd_add(self):                       # 18 + 89 = 107 in BCD: A=07, carry set
        cpu, _ = run([0x23, 0x18, 0x03, 0x89, 0x57], 3)
        self.assertEqual((cpu.a, cpu.c), (0x07, True))

    def test_subtraction_trick_from_the_guide(self):       # R1 - R2 as cpl, inc, add
        cpu, _ = run([0xB9, 0x09, 0xBA, 0x04, 0xFA, 0x37, 0x17, 0x69], 6)   # R1=9 R2=4: A=R2;cpl;inc;add A,R1
        self.assertEqual(cpu.a, 5)

    def test_rotates_and_swap(self):
        cpu, _ = run([0x23, 0x81, 0xE7, 0x47], 3)           # RL: 03, SWAP: 30
        self.assertEqual(cpu.a, 0x30)
        cpu, _ = run([0x97, 0x23, 0x01, 0x67], 3)           # RRC with C=0: A=00, C=1
        self.assertEqual((cpu.a, cpu.c), (0, True))

    def test_xch_and_xchd(self):
        cpu, _ = run([0xB8, 0x20, 0xB0, 0xAB, 0x23, 0x5C, 0x30], 4)   # R0=20, [20]=AB, A=5C, XCHD A,@R0
        self.assertEqual((cpu.a, cpu.iram[0x20]), (0x5B, 0xAC))


class RegistersAndStack(unittest.TestCase):
    def test_register_banks_are_separate(self):
        cpu, _ = run([0xB8, 0x11, 0xD5, 0xB8, 0x22, 0xC5], 4)    # RB0 R0=11; RB1 R0=22; back to RB0
        self.assertEqual((cpu.iram[0], cpu.iram[24], cpu.reg(0)), (0x11, 0x22, 0x11))

    def test_call_and_ret(self):
        cpu, _ = machine([0x14, 0x10, 0x00] + [0] * 13 + [0x23, 0x77, 0x83])   # CALL 10 ; ... ; 10: MOV A,#77 ; RET
        for _ in range(3):
            cpu.step()
        self.assertEqual((cpu.a, cpu.pc, cpu.sp), (0x77, 2, 0))

    def test_stack_holds_pc_and_psw_nibble(self):
        cpu, _ = machine([0x97, 0xA7, 0x14, 0x10] + [0] * 12 + [0x93])  # CLR C, CPL C (C=1), CALL 10, RETR
        cpu.step(); cpu.step(); cpu.step()
        self.assertEqual((cpu.iram[8], cpu.iram[9] & 0xF0, cpu.sp), (4, 0x80, 1))
        cpu.c = False
        cpu.step()
        self.assertTrue(cpu.c)                              # RETR restored it

    def test_psw_reads_back_with_bit_3_set(self):
        cpu, _ = run([0xC7], 1)
        self.assertEqual(cpu.a, 0x08)


class Jumps(unittest.TestCase):
    def test_djnz_loop(self):
        cpu, _ = machine([0xB8, 0x03, 0x23, 0x00, 0x03, 0x01, 0xE8, 0x04])   # R0=3; A=0; 4: ADD A,#1; DJNZ R0,4
        for _ in range(2 + 3 * 2):
            cpu.step()
        self.assertEqual((cpu.a, cpu.reg(0)), (3, 0))

    def test_conditional_jump_stays_in_the_page_of_its_operand(self):
        # JZ at 0x0FE: the operand byte sits at 0x0FF, in page 0. A jump at 0x0FF has its operand in page 1.
        cpu, _ = machine([0xC6, 0x20], at=0xFF)
        cpu.pc = 0xFF
        cpu.step()
        self.assertEqual(cpu.pc, 0x120)

    def test_jmp_takes_bit_11_from_the_memory_bank(self):
        cpu, _ = machine([0xF5, 0x04, 0x20])               # SEL MB1 ; JMP 020
        cpu.step(); cpu.step()
        self.assertEqual(cpu.pc, 0x820)

    def test_jmpp_and_movp_use_the_current_page(self):
        code = [0] * 0x120
        code[0x100:0x103] = [0x23, 0x05, 0xB3]              # at 0x100: MOV A,#5 ; JMPP @A -> byte at 0x105 gives the low byte
        code[0x105] = 0x40
        cpu, _ = machine(code)
        cpu.pc = 0x100
        cpu.step(); cpu.step()
        self.assertEqual(cpu.pc, 0x140)
        code2 = [0] * 0x200
        code2[0x100:0x103] = [0x23, 0x07, 0xA3]
        code2[0x107] = 0xAB
        cpu, _ = machine(code2)
        cpu.pc = 0x100
        cpu.step(); cpu.step()
        self.assertEqual(cpu.a, 0xAB)

    def test_movp3_reads_page_three(self):
        code = [0x23, 0x10, 0xE3] + [0] * 0x400
        code[0x310] = 0x5A
        cpu, _ = machine(code)
        cpu.step(); cpu.step()
        self.assertEqual(cpu.a, 0x5A)

    def test_jbn_and_flags(self):
        cpu, _ = machine([0x23, 0x20, 0xB2, 0x08])         # A=20: JB5 -> 08
        cpu.step(); cpu.step()
        self.assertEqual(cpu.pc, 0x08)
        cpu, _ = machine([0x95, 0xB6, 0x06])                # CPL F0 ; JF0 -> 06
        cpu.step(); cpu.step()
        self.assertEqual(cpu.pc, 0x06)


class IoAndTimer(unittest.TestCase):
    def test_movx_goes_to_the_bus_and_is_logged_in_order(self):
        cpu, bus = run([0xB8, 0x7F, 0x23, 0x2C, 0x90, 0xC8, 0x23, 0x10, 0x90, 0x80], 6)
        self.assertEqual(bus.log, [("x", 0x7F, 0x2C), ("x", 0x7E, 0x10)])
        self.assertEqual(cpu.a, 0x10)

    def test_port_writes_keep_the_latch(self):
        cpu, bus = run([0x99, 0xF7, 0x89, 0x08, 0x99, 0xFE, 0x09], 4)    # ANL P1,#F7 ; ORL P1,#08 ; ANL P1,#FE ; IN A,P1
        self.assertEqual(bus.log, [("p1", 0xF7), ("p1", 0xFF), ("p1", 0xFE)])
        self.assertEqual(cpu.a, 0xFE)

    def test_outl_p2_and_in(self):
        cpu, bus = run([0x23, 0x5A, 0x3A, 0x0A], 3)
        self.assertEqual((bus.log, cpu.a), ([("p2", 0x5A)], 0x5A))

    def test_timer_overflows_after_32_cycles_per_count_and_sets_the_flag(self):
        cpu, _ = machine([0x23, 0xFF, 0x62, 0x55] + [0x00] * 80)   # A=FF; T=A; STRT T; NOPs
        for _ in range(3):
            cpu.step()
        self.assertFalse(cpu.tf)
        for _ in range(33):
            cpu.step()                                      # 33 NOPs: 33 cycles, past one prescale of 32
        self.assertTrue(cpu.tf)
        self.assertEqual(cpu.t, 0)

    def test_counter_counts_t1_falling_edges(self):
        cpu, _ = machine([0x45] + [0x00] * 8)                # STRT CNT
        cpu.step()
        for lvl in (True, False, True, False, False):
            cpu.t1_pulse(lvl)
        self.assertEqual(cpu.t, 2)

    def test_jtf_clears_the_flag(self):
        cpu, _ = machine([0x16, 0x05])
        cpu.tf = True
        cpu.step()
        self.assertEqual((cpu.pc, cpu.tf), (5, False))


class Interrupts(unittest.TestCase):
    def test_external_interrupt_vectors_to_3_and_retr_returns(self):
        code = [0x05, 0x00, 0x00, 0x23, 0x66, 0x93]          # EN I ; NOP ; (3:) MOV A,#66 ; RETR
        cpu, bus = machine(code)
        cpu.step()                                           # EN I
        bus.int_pin = True
        cpu.step()                                           # takes the interrupt
        self.assertEqual((cpu.pc, cpu.in_irq), (3, True))
        bus.int_pin = False
        cpu.step(); cpu.step()                               # MOV A,#66 ; RETR
        self.assertEqual((cpu.a, cpu.pc, cpu.in_irq), (0x66, 1, False))

    def test_no_nested_interrupt_until_retr(self):
        cpu, bus = machine([0x05, 0x00, 0x00, 0x00, 0x00, 0x93])
        cpu.step()
        bus.int_pin = True
        cpu.step()
        cpu.step()
        self.assertEqual(cpu.pc, 4)                          # still inside the routine, not re-entered

    def test_sel_mb1_is_ignored_in_an_interrupt_and_restored_after(self):
        cpu, bus = machine([0xF5, 0x05, 0x00, 0xF5, 0x93])    # SEL MB1 ; EN I ; ... 3: SEL MB1 ; RETR
        cpu.step(); cpu.step()
        bus.int_pin = True
        cpu.step()
        bus.int_pin = False
        cpu.step()
        self.assertEqual(cpu.mb, 0)                          # SEL MB1 inside the interrupt did nothing
        cpu.step()
        self.assertEqual(cpu.mb, 1)

    def test_timer_interrupt_vectors_to_7(self):
        code = [0x25, 0x23, 0xFF, 0x62, 0x55] + [0x00] * 70
        cpu, _ = machine(code)
        for _ in range(4):
            cpu.step()
        for _ in range(40):
            cpu.step()
            if cpu.in_irq:
                break
        self.assertEqual(cpu.pc, 7)


class Unsupported(unittest.TestCase):
    def test_unknown_opcode_fails_loudly(self):
        cpu, _ = machine([0x01])
        with self.assertRaises(NotImplementedError):
            cpu.step()


if __name__ == "__main__":
    unittest.main()
