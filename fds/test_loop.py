# SPDX-License-Identifier: MPL-2.0
"""A program's own disk code, on the built image (drivesim.py): the two entries that fetch its pointers, the wait for a block, FileMatchTest on the file
header it reads itself, and the load of the matched file."""
import os
import sys
import tomllib
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import drivesim  # noqa: E402
import test_drive as t  # noqa: E402  first: it puts the test carts' builder on the path
import cases  # noqa: E402

with open(os.path.join(HERE, "pins.toml"), "rb") as f:
    PINS = {s["name"]: s["address"] for s in tomllib.load(f)["symbol"]}
ARGS, ARGS_PROTECT, WAIT_BLOCK, LOAD_DATA = 0xE3E7, 0xE3EA, 0xE68F, 0xE4F9
HEADER_CHECK, NUM_FILES, MATCH, TAIL = (PINS[n] for n in ("CheckDiskHeader", "GetNumFiles", "FileMatchTest", "DriveTail"))
PROGRAM, PASS, SEEN = 0x6100, 0x6180, 0x0700           # the program's routine, its pass, where it records what it saw
C, Z, I, V = 0x01, 0x02, 0x04, 0x40


def lo(v):
    return bytes([v & 0xFF, v >> 8])


def jsr(at):
    return bytes([0x20]) + lo(at)


def sta(at):
    return bytes([0x8D]) + lo(at)


RECORD = bytes([0x08]) + sta(SEEN) + bytes([0x8E]) + lo(SEEN + 1) + bytes([0x8C]) + lo(SEEN + 2) + bytes([0x68]) + sta(SEEN + 3) \
    + bytes([0xBA, 0x8E]) + lo(SEEN + 4)               # PHP, A, X, Y, the flags, S


def put(m, at, data):
    for i, b in enumerate(data):
        m.write(at + i, b)


def setUpModule():
    t.IMAGE = drivesim.build_image()


class ArgsTest(unittest.TestCase):
    """The program's routine R: LDA #mode, JSR the entry, record, RTS. The words follow R's caller's JSR."""

    def call(self, entry, mode, words, flags=b"", disk=True, protected=False):
        m = t.machine()
        m.inserted, m.protected, m.s = disk, protected, 0xF0
        put(m, 0x00, bytes([0x11] * 7))
        put(m, SEEN, bytes([0xEE] * 6))
        code = flags + bytes([0xA9, mode]) + jsr(entry) + RECORD + bytes([0xA9, 0x99]) + sta(SEEN + 5) + bytes([0x60])
        put(m, PROGRAM, code)
        out = m.call(PROGRAM, b"".join(lo(w) for w in words))       # returns only if R's caller resumes right after the words
        return m, out, bytes(m.ram[SEEN:SEEN + 6])

    def assert_pointers(self, m, mode, words):
        want = lo(words[0]) + (lo(words[1]) if len(words) == 2 else bytes([mode, 0x11]))
        self.assertEqual(bytes(m.ram[0:4]).hex(), want.hex())
        # S is $EE inside R, $EC inside the entry; R's caller's JSR left $6002
        self.assertEqual((m.ram[4], bytes(m.ram[5:7]).hex()), (0xEB, lo(drivesim.CALL_AT + 2).hex()))

    def test_one_and_two_words(self):
        for entry, x, carry in ((ARGS, 1, C), (ARGS_PROTECT, 3, 0)):
            for mode, words in ((0xFF, (0x7123, 0x7456)), (0x42, (0x7123,)), (0x00, (0x74FF,))):
                for flags in (bytes([0x58, 0xB8]), bytes([0x78, 0xA9, 0x40, 0x85, 0x20, 0x24, 0x20])):     # I and V clear, then both set
                    with self.subTest(entry=hex(entry), mode=mode, flags=flags.hex()):
                        m, _, seen = self.call(entry, mode, words, flags)
                        self.assert_pointers(m, mode, words)
                        a, got_x, y, p, s, after = seen
                        self.assertEqual((a, got_x, y, s, after), (0, x, 2 * len(words), 0xEE, 0x99))
                        kept = I | V if flags[0] == 0x78 else 0
                        self.assertEqual(p & (C | Z | I | V), carry | Z | kept)

    def test_no_disk_or_protected_ends_the_routine(self):
        for entry, disk, protected, code in ((ARGS, False, False, 1), (ARGS_PROTECT, False, False, 1), (ARGS_PROTECT, True, True, 3)):
            with self.subTest(entry=hex(entry), code=code):
                m, out, seen = self.call(entry, 0xFF, (0x7123, 0x7456), bytes([0x78]), disk, protected)
                self.assertEqual((out.a, out.x, out.y), (code, code, 0x0E))
                self.assertFalse(m.p & I)
                self.assertEqual(seen, bytes([0xEE] * 6))           # R did not go on

    def test_only_the_second_entry_minds_write_protection(self):
        m, _, seen = self.call(ARGS, 0xFF, (0x7123, 0x7456), protected=True)
        self.assertEqual((seen[0], seen[5]), (0, 0x99))


LOADABLE = [t.d.File(5, "PRG", 0x7400, bytes(range(1, 17))), t.d.File(6, "OTHER", 0x7440, bytes(range(32, 48))),
            t.d.File(7, "CHR", 0x0800, bytes(range(64, 96)), t.d.CHR), t.d.File(8, "ZERO", 0x0090, bytes(8)),
            t.d.File(9, "LAST", 0x74F0, bytes(range(128, 160)))]


def disk():
    out = [t.d.info_block(3), t.d.file_amount_block(len(LOADABLE))]
    for i, f in enumerate(LOADABLE):
        b = t.d.file_blocks(f, i)
        out += [b[:16], b[16:]]
    return out


class Session:
    """A disk and a program in the shape a program's own loop has: R fetches its pointers, keeps $0101, calls its pass, records and puts $0101 back."""

    def __init__(self, body, wanted=(5, 7, 9), disk_id=cases.ID_BOOT):
        self.m = m = drivesim.Machine(t.IMAGE, disk())
        put(m, t.AT_ID, disk_id)
        put(m, t.AT_LIST, cases.file_list(list(wanted)))
        put(m, SEEN, bytes([0xEE] * 16))
        m.write(0x0101, 0x80)
        m.s = 0xF0
        self.ppu = []
        write = m.write
        m.write = lambda at, value: (self.ppu.append(value) if at == 0x2007 else None, write(at, value))[1]
        put(m, PROGRAM, bytes([0xA9, 0xFF]) + jsr(ARGS) + bytes([0xAD, 0x01, 0x01, 0x48]) + jsr(PASS) + RECORD + bytes([0x68]) + sta(0x0101) + bytes([0x60]))
        put(m, PASS, body)

    def run(self):
        return self.m.call(PROGRAM, lo(t.AT_ID) + lo(t.AT_LIST))


def stop_and_return(a=0):
    return jsr(TAIL) + bytes([0xA9, a, 0x60])


def loop(after_load=b""):
    """CheckDiskHeader, GetNumFiles, then per file: wait for the header, match it, load or drop its data; count down $06."""
    one = bytes([0xA9, 0x03]) + jsr(WAIT_BLOCK) + jsr(MATCH) + jsr(LOAD_DATA) + after_load + bytes([0xC6, 0x06])
    return jsr(HEADER_CHECK) + jsr(NUM_FILES) + bytes([0xA9, 0x00, 0x85, 0x0E]) + one + bytes([0xD0, (-(len(one) + 2)) & 0xFF]) + stop_and_return()


def first_file(tail):
    return jsr(HEADER_CHECK) + jsr(NUM_FILES) + bytes([0xA9, 0x03]) + jsr(WAIT_BLOCK) + tail


class LoopTest(unittest.TestCase):
    def loaded(self, s, i):
        f = LOADABLE[i]
        return bytes(s.m.prg[f.addr - 0x6000:f.addr - 0x6000 + len(f.data)]) == f.data

    def test_the_listed_files_are_loaded_and_no_other(self):
        s = Session(loop())
        before = list(s.m.blocks)
        s.run()
        self.assertEqual(s.m.ram[SEEN], 0)
        self.assertEqual((self.loaded(s, 0), self.loaded(s, 1), self.loaded(s, 4)), (True, False, True))
        self.assertEqual(bytes(s.ppu), LOADABLE[2].data)
        self.assertEqual((s.m.ram[0x06], s.m.ram[0x0E], s.m.ram[0x0101]), (0, 3, 0x80))
        self.assertEqual(s.m.blocks, before)
        self.assertEqual(s.m.ctl & 2, 2)                            # the motor is stopped

    def test_bytes_below_page_two_are_not_stored(self):
        s = Session(loop(), wanted=(8,))
        before = bytes(s.m.ram[0x90:0x98])
        s.run()
        self.assertEqual((s.m.ram[SEEN], s.m.ram[0x0E]), (0, 1))
        self.assertEqual(bytes(s.m.ram[0x90:0x98]), before)

    def test_after_a_load_the_address_is_past_the_end_and_the_size_is_ffff(self):
        for wanted, i in ((5, 0), (7, 2)):
            with self.subTest(file=LOADABLE[i].name):
                copy = bytes([0xA2, 0x03, 0xB5, 0x0A, 0x9D]) + lo(SEEN + 16) + bytes([0xCA, 0x10, 0xF8])      # $0A-$0D aside
                head = jsr(HEADER_CHECK) + jsr(NUM_FILES)
                files = (bytes([0xA9, 0x03]) + jsr(WAIT_BLOCK) + jsr(MATCH) + jsr(LOAD_DATA)) * (i + 1)
                s = Session(head + files + copy + stop_and_return(), wanted=(wanted,))
                s.run()
                f = LOADABLE[i]
                self.assertEqual(bytes(s.m.ram[SEEN + 16:SEEN + 20]).hex(), (lo(f.addr + len(f.data)) + b"\xff\xff").hex())

    def test_match_reads_the_header_up_to_the_address(self):
        s = Session(first_file(jsr(MATCH) + bytes([0xA5, 0x09]) + sta(SEEN + 6) + bytes([0xA5, 0x0E]) + sta(SEEN + 7) + stop_and_return()))
        s.m.write(0x0E, 0)
        s.m.write(0x09, 0x55)
        s.run()
        self.assertEqual((s.m.ram[SEEN + 6], s.m.ram[SEEN + 7]), (0x00, 1))

    def test_what_the_wait_returns(self):
        body = first_file(sta(SEEN + 8) + bytes([0x8E]) + lo(SEEN + 9) + bytes([0x8C]) + lo(SEEN + 10) + bytes([0xA5, 0xFA]) + sta(SEEN + 11)
                          + stop_and_return())
        s = Session(body)
        s.run()
        self.assertEqual(bytes(s.m.ram[SEEN + 8:SEEN + 11]).hex(), "032424")
        self.assertEqual(s.m.ram[SEEN + 11] & 0x40, 0x40)

    def test_a_wrong_block_unwinds_to_the_routine(self):
        went_on = bytes([0xA9, 0x77]) + sta(SEEN + 8) + bytes([0x60])
        s = Session(jsr(HEADER_CHECK) + jsr(NUM_FILES) + bytes([0xA9, 0x04]) + jsr(WAIT_BLOCK) + went_on)
        s.run()
        self.assertEqual((s.m.ram[SEEN], s.m.ram[SEEN + 8], s.m.ram[0x0101]), (0x25, 0xEE, 0x80))
        self.assertEqual(s.m.ctl & 2, 2)

    def test_a_wrong_disk_unwinds_to_the_routine(self):
        went_on = bytes([0xA9, 0x77]) + sta(SEEN + 8) + bytes([0x60])
        s = Session(jsr(HEADER_CHECK) + went_on, disk_id=cases.disk_id_with("licensee", 0x55, cases.ID_EXACT))
        s.run()
        self.assertEqual((s.m.ram[SEEN], s.m.ram[SEEN + 8], s.m.ram[0x0101]), (0x04, 0xEE, 0x80))
        self.assertEqual(s.m.ctl & 2, 2)

    def test_the_count_is_read_from_where_the_check_left_the_head(self):
        stops = []
        for extra in (b"", jsr(NUM_FILES)):
            s = Session(jsr(HEADER_CHECK) + bytes([0xA5, 0xFA]) + sta(SEEN + 8) + extra + bytes([0xA5, 0x04]) + sta(SEEN + 9) + stop_and_return())
            stops.append(sum(1 for _, v in s.run().control if v & 2))
            self.assertEqual(s.m.ram[SEEN + 8] & 3, 1)              # the motor runs on after the check
            self.assertEqual(s.m.ram[SEEN + 9], 0xEB)               # $04 stays the level the pointers' entry set
        self.assertEqual(s.m.ram[0x06], len(LOADABLE))
        self.assertEqual(stops[0], stops[1])                        # no stop or rewind between the two


if __name__ == "__main__":
    unittest.main()
