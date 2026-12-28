# SPDX-License-Identifier: MPL-2.0
"""What a program can observe of the disk calls, on the built image (drivesim.py): the register writes with their cycles, and the state at the return."""
import functools
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(os.path.dirname(HERE), "testcarts", "fds")]
import cases  # noqa: E402
import drivesim  # noqa: E402
import fdsdisk as d  # noqa: E402

LOAD, APPEND, WRITE, INFO, CHECK, ADJUST, SET1, SET = 0xE1F8, 0xE237, 0xE239, 0xE32A, 0xE2B7, 0xE2BB, 0xE301, 0xE305
FILES = [d.File(5, "KEEP1", 0x7400, bytes(range(16))), d.File(6, "KEEP2", 0x7440, bytes(16))]
AT_ID, AT_LIST, AT_HEADER, AT_SOURCE, AT_INFO = 0x7000, 0x7010, 0x7020, 0x7100, 0x7C00
NEW = bytes(range(1, 21))
S_CALLER = 0xF0
IMAGE = b""


def setUpModule():
    global IMAGE
    IMAGE = drivesim.build_image()


def blocks():
    out = [d.info_block(3), d.file_amount_block(len(FILES))]
    for i, f in enumerate(FILES):
        b = d.file_blocks(f, i)
        out += [b[:16], b[16:]]
    return out


def machine(source_type=0):
    m = drivesim.Machine(IMAGE, blocks())
    for at, data in ((AT_ID, cases.ID_BOOT), (AT_LIST, cases.file_list([5, 6])), (AT_SOURCE, NEW),
                     (AT_HEADER, cases.file_header(0x40, "NEW", 0x0500, len(NEW), d.PRG, AT_SOURCE, source_type))):
        for i, b in enumerate(data):
            m.write(at + i, b)
    m.s = S_CALLER
    return m


def le(at):
    return bytes([at & 0xFF, at >> 8])


def run(target, a=0, m=None):
    """One of the eight calls with the inline pointers it takes."""
    m = m or machine()
    inline = {LOAD: le(AT_ID) + le(AT_LIST), APPEND: le(AT_ID) + le(AT_HEADER), WRITE: le(AT_ID) + le(AT_HEADER), INFO: le(AT_INFO)}.get(target, le(AT_ID))
    return m.call(target, inline, a)


def gates(call):
    """(cycle of the gate going up in write mode, the $4024 writes before it and after it)."""
    out, ctl = [], 0
    data = [(c, v) for c, at, v in call.log if at == 0x4024]
    for c, v in call.control:
        if v & 0x40 and not ctl & 0x40 and not v & 0x04:
            out.append((c, [x for x in data if x[0] < c], [x for x in data if x[0] > c]))
        ctl = v
    return out


class GateTest(unittest.TestCase):
    """The gap byte goes to `$4024` before the gate, and nothing follows it until the first byte time, which takes the start mark."""

    def test_nothing_reaches_the_data_register_between_the_gate_and_the_first_byte(self):
        for target, a in ((APPEND, 0), (WRITE, 2), (SET, 1)):
            call = run(target, a)
            self.assertEqual(call.a, 0)
            found = gates(call)
            self.assertTrue(found)
            for gate, before, after in found:
                self.assertEqual(before[-1][1], 0x00)
                self.assertLessEqual(gate - before[-1][0], 20)
                self.assertEqual(after[0][1], 0x80, "gate at %d" % gate)
                self.assertGreaterEqual(after[0][0] - gate, drivesim.BYTE, "gate at %d" % gate)


CALLS = {"LoadFiles": (LOAD, 0), "AppendFile": (APPEND, 0), "WriteFile": (WRITE, 2), "GetDiskInfo": (INFO, 0), "CheckFileCount": (CHECK, 1),
         "AdjustFileCount": (ADJUST, 0), "SetFileCount1": (SET1, 1), "SetFileCount": (SET, 2)}
ERRORS = ("ok", "wrong-id", "no-disk", "protected")


@functools.lru_cache(maxsize=None)       # a run is deterministic and takes seconds: the tests share it
def case(name, error="ok"):
    target, a = CALLS[name]
    m = machine()
    if error == "wrong-id":
        m.write(AT_ID, 0x55)            # the licensee byte: error $04
        if target == INFO:
            return None
    m.inserted, m.protected = error != "no-disk", error == "protected"
    m.write(0x0101, 0xC0)
    for i, v in enumerate((0x11, 0x22, 0x33)):
        m.write(0x0104 + i, v)
    return m, run(target, a, m)


class EndStateTest(unittest.TestCase):
    """The registers, the selector and the stack page bytes at the return, and what the file list and the count leave in `$06`/`$09`/`$0E`."""

    def test_every_call_returns_with_the_games_stack_page_bytes_and_stack(self):
        for name in CALLS:
            for error in ERRORS:
                got = case(name, error)
                if got is None:
                    continue
                m, call = got
                with self.subTest(name=name, error=error):
                    self.assertEqual([m.ram[0x101], *m.ram[0x104:0x107]], [0xC0, 0x11, 0x22, 0x33])
                    self.assertEqual(m.s, S_CALLER)


class ResultTest(unittest.TestCase):
    """A, Y and the flags of each call, as programs read them: pinned so that a change of the call's ending cannot move them."""
    OK = {"LoadFiles": (0x00, 2, 0x42), "AppendFile": (0x00, 0, 0x42), "WriteFile": (0x00, 0, 0x42), "GetDiskInfo": (0x00, 2, 0x42),
          "CheckFileCount": (0x00, 0, 0x42), "AdjustFileCount": (0x00, 0, 0x42), "SetFileCount1": (0x00, 0, 0x42), "SetFileCount": (0x00, 0, 0x42)}

    def result(self, name, error):
        m, call = case(name, error)
        self.assertEqual(call.x, call.a)
        return call.a, call.y, m.p & 0xCF

    def test_success(self):
        for name, want in self.OK.items():
            with self.subTest(name=name):
                self.assertEqual(self.result(name, "ok"), want)

    def test_errors_leave_the_code_and_y_clear(self):
        for name in CALLS:
            for error, code in (("wrong-id", 0x04), ("no-disk", 0x01), ("protected", 0x03)):
                if (name, error) in (("GetDiskInfo", "wrong-id"), ("LoadFiles", "protected"), ("GetDiskInfo", "protected")):
                    continue
                want = code
                with self.subTest(name=name, error=error):
                    y = 1 if (name, error) == ("GetDiskInfo", "no-disk") else 0
                    self.assertEqual(self.result(name, error), (want, y, 0x40))


class SpanTest(unittest.TestCase):
    """From the entry to the first `$4025` write 158 to 204 cycles, from the last one to the return 39 to 42, on all eight calls."""

    def spans(self, errors):
        for name in CALLS:
            for error in errors:
                got = case(name, error)
                if got is None or not got[1].control:
                    continue
                yield name, error, got[1]

    def test_the_first_drive_write_comes_as_soon_as_the_originals(self):
        for name, error, call in self.spans(("ok",)):
            with self.subTest(name=name, error=error):
                self.assertTrue(158 <= call.control[0][0] <= 204, call.control[0][0])

    def test_the_return_follows_the_last_drive_write_as_closely(self):
        for name, error, call in self.spans(("ok", "wrong-id", "protected")):
            with self.subTest(name=name, error=error):
                tail = call.cycles - call.control[-1][0]
                self.assertTrue(39 <= tail <= 42, tail)


def starts(call):
    """The motor starts of a call: writes that set the motor running (bit 0 set, bit 1 clear) after one that did not."""
    values = [v for _, v in call.control]
    return [i for i, v in enumerate(values) if v & 3 == 1 and (i == 0 or values[i - 1] & 3 != 1)]


class WritePassTest(unittest.TestCase):
    """Two passes with one whole motor start each; the second writes the count and reads on to the new file without stopping."""

    def test_each_pass_starts_the_motor_once_the_whole_way(self):
        for name in ("WriteFile", "AppendFile"):
            with self.subTest(name=name):
                self.assertEqual(len(starts(case(name)[1])), 4)      # a whole start is two: before the rewind and after it

    def test_nothing_stops_the_motor_between_the_count_write_and_the_end(self):
        for name in ("WriteFile", "AppendFile"):
            call = case(name)[1]
            last_gate = max(c for c, _, _ in gates(call))
            stops = [v for c, v in call.control if c > last_gate and v & 2]
            with self.subTest(name=name):
                self.assertEqual(len(stops), 1)                      # the end of the call only, its one write

    def test_a_given_file_number_writes_the_count_before_the_file_too_and_an_append_does_not(self):
        self.assertEqual(len(gates(case("WriteFile")[1])), 4)        # count, header, data; count
        self.assertEqual(len(gates(case("AppendFile")[1])), 3)       # header, data; count

    def test_the_file_lands_where_the_number_says(self):
        for number in (0, 1, 2):
            m = machine()
            with self.subTest(number=number):
                self.assertEqual(run(WRITE, number, m).a, 0)
                self.assertEqual(m.blocks[1], bytes([2, number + 1]))
                at = 2 + 2 * number
                self.assertEqual(m.blocks[at][:3], bytes([3, number, 0x40]))
                self.assertEqual(m.blocks[at + 1], bytes([4]) + NEW)


def block_ends(call):
    """For each written block: the `$4025` writes after its CRC enable (the write with bit 4 set in write mode), as (value, cycles since it), up to the next
    block's CRC enable or the call's end."""
    out, base = [], None
    for c, v in call.control:
        if v & 0x10 and not v & 0x04:
            base = c
            out.append([])
        elif base is not None:
            out[-1].append((v, c - base))
    return out


def gates_after_reads(call):
    """For each write gate that follows a block that was read: cycles from that block's CRC enable to the gate (`$69`)."""
    out, read, ctl = [], None, 0
    for c, v in call.control:
        if v & 0x10:
            read = c if v & 0x04 else None
        elif v & 0x40 and not ctl & 0x40 and not v & 0x04 and read is not None:
            out.append(c - read)
            read = None
        ctl = v
    return out


class BlockEndTest(unittest.TestCase):
    """The `$4025` writes after a written block's CRC enable."""

    def test_a_header_then_data_from_cpu_memory(self):
        self.assertEqual(block_ends(run(APPEND))[0][:4], [(0x2D, 915), (0x29, 1057), (0x69, 18983), (0xE9, 19016)])

    def test_a_header_then_data_from_ppu_memory(self):
        self.assertEqual(block_ends(run(APPEND, m=machine(1)))[0][:4], [(0x2D, 915), (0x29, 1102), (0x69, 19028), (0xE9, 19061)])

    def test_the_file_amount_then_a_header_at_once(self):
        self.assertEqual(block_ends(run(WRITE, 0))[0][:4], [(0x2D, 915), (0x29, 995), (0x69, 18921), (0xE9, 18954)])

    def test_data_at_the_end_of_the_write_pass(self):
        self.assertEqual(block_ends(run(APPEND))[1][:3], [(0x2D, 915), (0x2F, 974), (0x2E, 1038)])

    def test_the_file_amount_at_the_end_of_a_count_call(self):
        for name in ("SetFileCount", "SetFileCount1", "CheckFileCount", "AdjustFileCount"):
            with self.subTest(name=name):
                self.assertEqual(block_ends(case(name)[1])[0], [(0x2D, 915), (0x2F, 974)])

    def test_the_file_amount_then_reading_on(self):
        end = block_ends(run(APPEND))[2]
        self.assertEqual(end[0], (0x2D, 915))
        gate = next(t for v, t in end if v & 0x40)
        self.assertTrue(9_950 <= gate <= 9_975, gate)

    def test_a_block_written_right_after_a_read_block(self):
        # counted from the read block's CRC enable, as this model reads it
        for target, a in ((SET, 2), (APPEND, 0), (WRITE, 2), (WRITE, 0)):
            with self.subTest(target=hex(target), a=a):
                found = gates_after_reads(run(target, a))
                self.assertTrue(found)
                for cycles in found:
                    self.assertTrue(18_167 <= cycles <= 18_177, found)


class AttemptTest(unittest.TestCase):
    """Every pass of every call has two attempts, each with the whole motor start (two starts of the motor); no second one for the count
    check's `$31`, or a missing or protected disk found on entry."""
    TAKE_ID = [n for n in CALLS if n != "GetDiskInfo"]

    def test_a_wrong_disk_id_costs_two_attempts_on_every_call_that_takes_one(self):
        for name in self.TAKE_ID:
            call = case(name, "wrong-id")[1]
            with self.subTest(name=name):
                self.assertEqual((call.a, len(starts(call))), (0x04, 4))
                self.assertTrue(3_450_000 <= call.cycles <= 3_620_000, call.cycles)

    def test_no_disk_on_entry_gets_one_attempt(self):
        for name in CALLS:
            call = case(name, "no-disk")[1]
            with self.subTest(name=name):
                self.assertEqual((call.a, len(starts(call))), (0x01, 1))

    def test_a_protected_disk_gets_one_attempt_at_the_write(self):
        for name, want in (("WriteFile", 2), ("AppendFile", 2), ("SetFileCount", 2), ("SetFileCount1", 2), ("CheckFileCount", 4), ("AdjustFileCount", 4)):
            call = case(name, "protected")[1]
            with self.subTest(name=name):
                self.assertEqual((call.a, len(starts(call))), (0x03, want))

    def test_the_count_checks_own_error_gets_one_attempt(self):
        call = run(CHECK, 5)
        self.assertEqual((call.a, len(starts(call))), (0x31, 2))

    def test_a_block_that_misreads_once_is_read_again(self):
        for name, block, want in (("LoadFiles", 2, 4), ("GetDiskInfo", 4, 4), ("CheckFileCount", 1, 6), ("SetFileCount", 0, 4), ("AppendFile", 2, 6),
                                  ("WriteFile", 2, 6)):
            target, a = CALLS[name]
            m = machine()
            m.misreads[block] = 1
            call = run(target, a, m)
            with self.subTest(name=name):
                self.assertEqual((call.a, len(starts(call))), (0, want))
                if name == "GetDiskInfo":                      # the buffer is filled again from its start
                    self.assertEqual(bytes(m.prg[AT_INFO - 0x6000 + 10:][:12]), bytes([2, 5]) + b"KEEP1   " + bytes([6, ord("K")]))

    def test_a_verify_that_fails_twice_puts_the_old_count_back(self):
        for target, a in ((APPEND, 0), (WRITE, 2)):
            m = machine()
            m.bad_writes = True
            call = run(target, a, m)
            with self.subTest(target=hex(target)):
                self.assertEqual((call.a, len(starts(call))), (0x26, 8))        # the write pass, two verifies, one count write
                self.assertEqual(m.blocks[1], bytes([2, 2]))

    def test_a_disk_out_in_the_middle_of_a_pass_gets_the_second_attempt(self):
        for name in ("GetDiskInfo", "SetFileCount"):
            target, a = CALLS[name]
            m = machine()
            m.eject_start = 2                  # behind the entry check: the ready wait finds it
            call = run(target, a, m)
            with self.subTest(name=name):
                self.assertEqual((call.a, len(starts(call))), (0, 4))

    def test_the_second_verify_can_succeed(self):
        m = machine()
        m.misreads[6] = 1                  # the new header, the first time it is read back
        call = run(APPEND, m=m)
        self.assertEqual((call.a, len(starts(call)), m.blocks[1]), (0, 6, bytes([2, 3])))


class StackLevelTest(unittest.TestCase):
    """After every disk call `$04` = S - 5 (S: the caller's stack pointer before its `JSR`) and `$0101` is what it was."""

    def check(self, m, what):
        self.assertEqual((m.ram[0x04], m.ram[0x0101]), (S_CALLER - 5, 0xC0), what)

    def test_on_success_and_on_the_errors_of_every_call(self):
        for name in CALLS:
            for error in ERRORS:
                found = case(name, error)
                if found:
                    with self.subTest(name=name, error=error):
                        self.check(found[0], name)

    def test_on_the_count_checks_own_error(self):
        m = machine()
        m.write(0x0101, 0xC0)
        self.assertEqual(run(CHECK, 5, m).a, 0x31)
        self.check(m, "count check")

    def test_after_a_verify_that_fails(self):
        # an append that hides its file again ends like any call, the same as the other write
        for target, a in ((APPEND, 0), (WRITE, 2)):
            m = machine()
            m.write(0x0101, 0xC0)
            m.bad_writes = True
            self.assertEqual(run(target, a, m).a, 0x26)
            with self.subTest(target=hex(target)):
                self.check(m, target)

    def test_after_a_disk_pulled_in_the_middle_of_both_attempts(self):
        for name in CALLS:
            target, a = CALLS[name]
            m = machine()
            m.write(0x0101, 0xC0)
            m.eject_start = 2
            with self.subTest(name=name):
                run(target, a, m)
                self.check(m, name)


class LastWriteTest(unittest.TestCase):
    """After a call that ran the drive `$FA` = `$27` OR (its `$08` at entry), and the call's last `$4025` write is that value,
    the one that stops the motor: on success the write before it still has the motor running. A call that fails its own check ends on its code."""

    def check(self, m, call, want, running_before=False):
        (_, before), (_, last) = call.control[-2:]
        self.assertEqual((last, m.ram[0xFA]), (want, want))
        if running_before:
            self.assertEqual(before, want & ~2, "$%02X before the stop" % before)

    def test_on_success_and_on_the_errors_of_every_call(self):
        for name in CALLS:
            for error in ERRORS:
                found = case(name, error)
                if found:
                    with self.subTest(name=name, error=error):
                        self.check(*found, 0x2F, error == "ok")

    def test_with_the_other_mirroring(self):
        for name in CALLS:
            target, a = CALLS[name]
            m = machine()
            m.write(0xFA, 0x26)
            with self.subTest(name=name):
                self.check(m, run(target, a, m), 0x27, True)

    def test_on_the_count_checks_own_error_and_a_failed_verify(self):
        for target, a, bad in ((CHECK, 5, False), (APPEND, 0, True), (WRITE, 2, True)):
            m = machine()
            m.bad_writes = bad
            with self.subTest(target=hex(target)):
                self.check(m, run(target, a, m), 0x2F)


class LowRamTest(unittest.TestCase):
    """Bytes aimed below $0200, or at a mirror of it, are not stored."""

    def load(self, addr):
        data = bytes([0x5A] * 16)
        m = machine()
        head, body = d.file_blocks(d.File(5, "LOW", addr, data), 0)[:16], d.file_blocks(d.File(5, "LOW", addr, data), 0)[16:]
        m.blocks[2:4] = [head, body]
        at = addr & 0x7FF
        before = bytes(m.ram[at:at + 16])
        call = run(LOAD, 0, m)
        self.assertEqual((call.a, call.y), (0, 2))
        return before, bytes(m.ram[at:at + 16]), data

    def test_a_mirror_of_page_zero_or_the_stack_is_not_stored_to(self):
        for addr in (0x0090, 0x0890, 0x0940, 0x1090, 0x1140, 0x1890, 0x1940):
            with self.subTest(addr=hex(addr)):
                before, after, _ = self.load(addr)
                self.assertEqual(after, before)

    def test_from_page_two_of_each_mirror_up_the_bytes_land(self):
        for addr in (0x0200, 0x0A00, 0x1200, 0x1A00):
            with self.subTest(addr=hex(addr)):
                _, after, data = self.load(addr)
                self.assertEqual(after, data)


class RoundTripTest(unittest.TestCase):
    def test_a_written_file_is_on_the_disk_and_the_count_covers_it(self):
        m = machine()
        self.assertEqual(run(APPEND, m=m).a, 0)
        self.assertEqual(m.blocks[1], bytes([2, 3]))
        self.assertEqual(m.blocks[7], bytes([4]) + NEW)


if __name__ == "__main__":
    unittest.main()
