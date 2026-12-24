# SPDX-License-Identifier: MPL-2.0
"""What a check sets up itself, because an image's state at hand-off is its own: a reset GPU before drawing (in 480 line interlaced mode fills skip
lines) and interrupts on before a disc file is opened."""
import random
import unittest

from ps1run import cases_system


class Machine:
    """Records the GPU control writes and the BIOS calls, in order."""
    def __init__(self):
        self.events = []
        self.next = 0x80100000

    def interrupts_on(self):
        self.events.append(("interrupts on",))

    def cstr(self, text):
        return self.alloc(64)

    def reset_scratch(self):
        pass

    def write32(self, address, value):
        self.events.append(("write", address, value))

    def call(self, table, number, *args):
        self.events.append(("call", number))
        return 0

    def ops(self, ops):
        return [0] * len(ops)

    def alloc(self, size):
        self.next += size
        return self.next - size

    def put32(self, address, *values):
        pass

    def run(self, frames=1):
        pass


class Context:
    def __init__(self):
        self.m = Machine()
        self.rng = random.Random(1)

    def expect(self, *args):
        pass


class GpuReset(unittest.TestCase):
    def test_every_drawing_check_resets_the_gpu_before_its_first_call(self):
        wanted = {"A0:49 GPU_cw", "A0:4A GPU_cwp", "A0:4B send_gpu_linked_list"}
        cases = [case for case in cases_system.CASES if case.name in wanted]
        self.assertEqual({case.name for case in cases}, wanted)
        for case in cases:
            c = Context()
            case.fn(c)
            first_call = next(i for i, e in enumerate(c.m.events) if e[0] == "call")
            self.assertIn(("write", cases_system.GP1, 0), c.m.events[:first_call], case.name)


class DiscAfterwards(unittest.TestCase):
    def test_interrupts_are_on_before_the_file_is_opened(self):
        case = next(case for case in cases_system.CASES if case.name == "A0:96 AddCDROMDevice")
        c = Context()
        case.fn(c)
        opened = c.m.events.index(("call", 0x00))
        self.assertIn(("interrupts on",), c.m.events[:opened])


if __name__ == "__main__":
    unittest.main()
