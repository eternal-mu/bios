# SPDX-License-Identifier: MPL-2.0
"""The serial protocols (src/io/wire.c) against a pretend pad and card: psx-spx, "Controller Communication Sequence", "Memory Card
Read/Write Commands"."""
import ctypes as c
import unittest

import hostc

SELECT = c.CFUNCTYPE(None, c.c_void_p, c.c_int)
XFER = c.CFUNCTYPE(c.c_int, c.c_void_p, c.c_uint8, c.c_int)
DESELECT = c.CFUNCTYPE(None, c.c_void_p)
OK, ABSENT, NEW, FAILED = 0, 1, 2, 3
FILTER = c.CFUNCTYPE(c.c_uint8, c.c_uint32, c.c_uint32)
ON = 0xffffffff


class Wire(c.Structure):
    _fields_ = [("select", SELECT), ("xfer", XFER), ("deselect", DESELECT), ("ctx", c.c_void_p)]


class Device:
    """Answers byte by byte from a generator; a byte past its end is not acknowledged."""

    def __init__(self, script=None):
        self.script, self.sent, self.slot, self.open = script, [], None, False
        self.wire = Wire(SELECT(self._select), XFER(self._xfer), DESELECT(self._deselect), None)

    def _select(self, _, slot):
        self.slot, self.open, self.sent = slot, True, []
        if self.script:
            self.answers = self.script(self)
            next(self.answers)

    def _xfer(self, _, out, wait_ack):
        self.sent.append(out)
        if not self.script:
            return -1 if wait_ack else 0xff
        try:
            reply, ack = self.answers.send(out)
        except StopIteration:
            return -1 if wait_ack else 0xff
        return reply if ack or not wait_ack else -1

    def _deselect(self, _):
        self.open = False


def pad(ident, data):
    def script(dev):
        out = yield
        replies = [0xff, ident, 0x5a] + list(data)
        for i, reply in enumerate(replies):
            out = yield reply, i + 1 < len(replies)
    return script


def card(flag=0, sector_data=bytes(range(128)), end=0x47, bad_checksum=False, got=None):
    def script(dev):
        out = yield                                     # the address
        out = yield 0xff, True                          # the command
        command = out
        out = yield flag, True
        out = yield 0x5a, True
        msb = yield 0x5d, True
        lsb = yield 0, True
        if command == 0x52:
            out = yield msb, True
            for reply in (0x5c, 0x5d, msb, lsb):
                out = yield reply, True
            check = msb ^ lsb
            for b in sector_data:
                check ^= b
                out = yield b, True
            out = yield check ^ (1 if bad_checksum else 0), True
            yield end, False
        else:
            data = []
            out = yield msb, True
            data.append(out)
            for _ in range(127):
                out = yield 0, True
                data.append(out)
            check = yield 0, True
            out = yield 0, True
            out = yield 0x5c, True
            out = yield 0x5d, True
            if got is not None:
                got.append((msb << 8 | lsb, bytes(data), check))
            yield end, False
    return script


@unittest.skipUnless(hostc.CC, "no host C compiler")
class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = hostc.load("src/io/wire.c")
        cls.lib.pad_buttons.restype = c.c_uint32


class Pad(Base):
    def poll(self, script, slot=0, output=None, patched=False):
        """One poll; self.seen gets (which filter, byte, mask) for every byte that went through one."""
        dev = Device(script)
        buf = (c.c_uint8 * 0x22)(*[0xaa] * 0x22)
        self.seen = []

        def made(which):
            def run(byte, mask):
                self.seen.append((which, byte, mask))
                return byte & mask & 0xff if patched else int(bool(byte and mask))
            return FILTER(run)
        filters = (FILTER * 2)(made(0), made(1))
        source = None if output is None else (c.c_uint8 * 0x22)(*output)
        self.lib.wire_pad(c.byref(dev.wire), slot, buf, source, filters)
        self.assertFalse(dev.open)
        return dev, bytes(buf)

    def test_a_digital_pad_gives_status_id_and_two_button_bytes(self):
        dev, buf = self.poll(pad(0x41, [0x12, 0x34]), slot=1)
        self.assertEqual(buf, b"\0\x41\x12\x34" + b"\xaa" * 30)
        self.assertEqual((dev.slot, dev.sent[:2]), (1, [0x01, 0x42]))

    def test_an_empty_port_changes_the_status_byte_only(self):
        self.assertEqual(self.poll(None)[1], b"\xff" + b"\xaa" * 33)

    def test_the_low_nibble_of_the_id_counts_halfwords_and_zero_is_sixteen(self):
        data = list(range(1, 33))
        self.assertEqual(self.poll(pad(0x80, data))[1], b"\0\x80" + bytes(data))
        self.assertEqual(self.poll(pad(0x73, data[:6]))[1], b"\0\x73" + bytes(data[:6]) + b"\xaa" * 26)

    def test_a_pad_that_stops_answering_changes_the_status_byte_only(self):
        self.assertEqual(self.poll(pad(0x73, [1, 2]))[1], b"\xff" + b"\xaa" * 33)

    def test_without_an_output_buffer_the_bytes_sent_are_0(self):
        dev, _ = self.poll(pad(0x73, [1, 2, 3, 4, 5, 6]))
        self.assertEqual(dev.sent, [0x01, 0x42] + [0] * 7)

    def test_the_output_buffer_goes_out_from_the_fourth_byte_through_the_two_filters_in_turn(self):
        dev, _ = self.poll(pad(0x73, [1, 2, 3, 4, 5, 6]), output=[1, 0x40, 0x01, 0, 0xff, 9, 7])
        self.assertEqual(dev.sent, [0x01, 0x42, 0, 1, 1, 0, 1, 1, 1])
        self.assertEqual(self.seen, [(0, 0x40, ON), (1, 0x01, ON), (0, 0, ON), (1, 0xff, ON), (0, 9, ON), (1, 7, ON)])

    def test_filters_a_program_changed_send_the_bytes_as_they_are(self):
        dev, _ = self.poll(pad(0x41, [1, 2]), output=[1, 0x40, 0x99], patched=True)
        self.assertEqual(dev.sent, [0x01, 0x42, 0, 0x40, 0x99])

    def test_a_first_byte_of_0_turns_output_off(self):
        for patched in (False, True):
            dev, _ = self.poll(pad(0x41, [1, 2]), output=[0, 0x40, 0x99], patched=patched)
            self.assertEqual(dev.sent, [0x01, 0x42, 0, 0, 0])
            self.assertEqual([mask for _, _, mask in self.seen], [0, 0])

    def buttons(self, data):
        return self.lib.pad_buttons((c.c_uint8 * 0x22)(*data))

    def test_the_halfword_has_the_first_button_byte_on_top(self):
        self.assertEqual(self.buttons([0, 0x41, 0x12, 0x34]), 0x1234)

    def test_other_pads_and_no_pad_read_as_nothing_held(self):
        self.assertEqual([self.buttons(d) for d in ([0xff, 0x41, 0, 0], [0, 0x73, 0, 0], [0, 0, 0, 0])], [0xffff] * 3)

    def test_a_twist_pad_is_filled_up_and_its_analog_buttons_count_past_10h(self):
        self.assertEqual(self.buttons([0, 0x23, 0x00, 0x00, 0x80, 0x10, 0x10, 0]), 0x07c7)
        self.assertEqual(self.buttons([0, 0x23, 0xff, 0xff, 0x80, 0x11, 0x00, 0]), 0xffbf)
        self.assertEqual(self.buttons([0, 0x23, 0xff, 0xff, 0x80, 0x00, 0x11, 0]), 0xff7f)


class Card(Base):
    def call(self, name, dev, *args):
        new = c.c_int(-1)
        got = getattr(self.lib, name)(c.byref(dev.wire), *args, c.byref(new))
        self.assertFalse(dev.open)
        return got, new.value

    def read(self, script, sector=0x123, allow=0, port=0):
        dev, buf = Device(script), (c.c_uint8 * 128)()
        got = self.call("wire_card_read", dev, port, sector, buf, allow)
        return got, bytes(buf), dev

    def write(self, script, data=bytes(range(128)), sector=0x123, allow=0, port=0):
        dev = Device(script)
        got = self.call("wire_card_write", dev, port, sector, (c.c_uint8 * 128)(*data), allow)
        return got, dev

    def test_a_read_returns_the_sector(self):
        got, data, dev = self.read(card(), port=0x10)
        self.assertEqual((got, data), ((OK, 0), bytes(range(128))))
        self.assertEqual((dev.slot, dev.sent[:6]), (1, [0x81, 0x52, 0, 0, 0x01, 0x23]))

    def test_a_read_with_a_bad_checksum_or_end_byte_fails(self):
        self.assertEqual(self.read(card(bad_checksum=True))[0][0], FAILED)
        self.assertEqual(self.read(card(end=0xff))[0][0], FAILED)

    def test_a_write_sends_the_sector_and_its_checksum(self):
        got, data = [], bytes(range(100, 228))
        result, _ = self.write(card(got=got), data)
        check = 0x01 ^ 0x23
        for b in data:
            check ^= b
        self.assertEqual((result, got), ((OK, 0), [(0x123, data, check)]))

    def test_a_write_the_card_rejects_fails(self):
        self.assertEqual(self.write(card(end=0x4e))[0][0], FAILED)

    def test_a_changed_card_is_not_written_unless_allowed(self):
        got = []
        result, dev = self.write(card(flag=8, got=got))
        self.assertEqual((result, got), ((NEW, 1), []))
        self.assertEqual(dev.sent, [0x81, 0x57])                 # no address and no data ever left
        result, _ = self.write(card(flag=8, got=got), allow=1)
        self.assertEqual((result, len(got)), ((OK, 1), 1))

    def test_a_changed_card_is_not_read_unless_allowed(self):
        self.assertEqual(self.read(card(flag=8))[0], (NEW, 1))
        self.assertEqual(self.read(card(flag=8), allow=1)[0], (OK, 1))

    def test_nothing_in_the_slot(self):
        self.assertEqual(self.read(None)[0][0], ABSENT)
        self.assertEqual(self.write(None)[0][0], ABSENT)
        self.assertEqual(self.call("wire_card_probe", Device(None), 0)[0], ABSENT)

    def test_a_probe_reads_the_flag_and_stops(self):
        dev = Device(card(flag=8))
        self.assertEqual(self.call("wire_card_probe", dev, 0), (OK, 1))
        self.assertEqual(len(dev.sent), 4)
        self.assertEqual(self.call("wire_card_probe", Device(card()), 0), (OK, 0))


if __name__ == "__main__":
    unittest.main()
