# SPDX-License-Identifier: MPL-2.0
"""How a check stores code. A program that patches the kernel is never half way through the handler it is writing; the runner writes from outside
the processor, so it holds every interrupt off for the store."""
import unittest

from ps1run import cases_patches

I_MASK = 0x1f801074


class Machine:
    """Records what is done to the machine, in order."""
    def __init__(self, mask):
        self.mask, self.events = mask, []

    def read16(self, address):
        assert address == I_MASK
        return self.mask

    def write16(self, address, value):
        assert address == I_MASK
        self.mask = value
        self.events.append(("mask", value))

    def put32(self, address, *words):
        self.events.append(("store", address, words))

    def call(self, table, number, *args):
        self.events.append(("call", table, number))
        return 0


class Ctx:
    def __init__(self, machine):
        self.m = machine


class WriteCode(unittest.TestCase):
    def test_the_store_and_the_flush_happen_with_every_interrupt_masked_and_the_mask_comes_back(self):
        m = Machine(0x000d)
        cases_patches.write_code(Ctx(m), 0x80000500, [1, 2])
        self.assertEqual(m.events, [("mask", 0), ("store", 0x80000500, (1, 2)), ("call", 0xa0, 0x44), ("mask", 0x000d)])


if __name__ == "__main__":
    unittest.main()
