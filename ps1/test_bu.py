# SPDX-License-Identifier: MPL-2.0
"""The card filesystem (src/io/bu.c) on a pretend card, with writes that fail or tear part way: psx-spx, "Memory Card Data Format".
What is on the card is read here with this file's own parser, never the code's copy of the directory."""
import ctypes as c
import unittest

import hostc

READ = c.CFUNCTYPE(c.c_uint32, c.c_void_p, c.c_uint32, c.POINTER(c.c_uint8))
WRITE = c.CFUNCTYPE(c.c_uint32, c.c_void_p, c.c_uint32, c.POINTER(c.c_uint8))
OK, ABSENT, FAILED = 0, 1, 3
NOT_FOUND, IO, EXISTS, FULL, UNFORMATTED = 0x02, 0x10, 0x11, 0x1c, 0x100
FRAME, BLOCK = 128, 0x2000


class Media(c.Structure):
    _fields_ = [("read", READ), ("write", WRITE), ("ctx", c.c_void_p)]


def checksum(f):
    x = 0
    for b in f[:127]:
        x ^= b
    return x


def summed(body):
    f = bytearray(body.ljust(FRAME, b"\0"))
    f[127] = checksum(f)
    return bytes(f)


class Card:
    def __init__(self, image=None):
        self.image = bytearray(image if image is not None else 16 * BLOCK)
        self.writes, self.fail_at, self.torn, self.bad_reads = [], None, False, set()
        self.media = Media(READ(self._read), WRITE(self._write), None)

    def _read(self, _, sector, to):
        if sector in self.bad_reads:
            return FAILED
        c.memmove(to, bytes(self.image[sector * FRAME:(sector + 1) * FRAME]), FRAME)
        return OK

    def _write(self, _, sector, data):
        """From write number fail_at on the card is gone; torn: that write leaves half a sector behind."""
        if self.fail_at is not None and len(self.writes) >= self.fail_at:
            if self.torn and len(self.writes) == self.fail_at:
                self.image[sector * FRAME:sector * FRAME + 64] = c.string_at(data, 64)
            self.writes.append(sector)
            return FAILED
        self.image[sector * FRAME:(sector + 1) * FRAME] = c.string_at(data, FRAME)
        self.writes.append(sector)
        return OK

    def frame(self, n):
        return bytes(self.image[n * FRAME:(n + 1) * FRAME])

    def set_entry(self, block, state, size=0, following=0xffff, name=b""):
        body = state.to_bytes(4, "little") + size.to_bytes(4, "little") + following.to_bytes(2, "little") + name
        self.image[block * FRAME:(block + 1) * FRAME] = summed(body)

    def entry(self, block):
        f = self.frame(block)
        if checksum(f) != f[127]:
            return None
        return int.from_bytes(f[:4], "little"), int.from_bytes(f[4:8], "little"), int.from_bytes(f[8:10], "little"), f[10:31].split(b"\0")[0]

    def chain(self, block):
        out = [block]
        following = self.entry(block)[2]
        while following != 0xffff and following < 15 and following + 1 not in out:
            block = following + 1
            out.append(block)
            following = self.entry(block)[2] if self.entry(block) else 0xffff
        return out

    def files(self):
        """{name: blocks} of the live files; asserts that each chain is whole."""
        out = {}
        for block in range(1, 16):
            e = self.entry(block)
            if not e or e[0] != 0x51:
                continue
            blocks = self.chain(block)
            assert len(blocks) == e[1] // BLOCK, ("chain of the wrong length", e[3], blocks)
            assert all(self.entry(b) and self.entry(b)[0] in (0x52, 0x53) for b in blocks[1:]), ("chain into a free block", e[3])
            assert e[3] not in out, ("two files of one name", e[3])
            out[e[3]] = blocks
        used = [b for blocks in out.values() for b in blocks]
        assert len(used) == len(set(used)), "two files share a block"
        return out


@unittest.skipUnless(hostc.CC, "no host C compiler")
class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = hostc.load("src/io/bu.c")
        cls.lib.bu_sector.restype = c.c_int32

    def dir_buffer(self):
        return c.create_string_buffer(2048)

    def formatted(self):
        card, d = Card(), self.dir_buffer()
        self.assertEqual(self.lib.bu_format(d, c.byref(card.media)), 0)
        card.writes = []
        return card

    def loaded(self, card):
        d = self.dir_buffer()
        self.assertEqual(self.lib.bu_load(d, c.byref(card.media)), 0)
        return d

    def create(self, card, d, name, blocks=1):
        at = c.c_int(-1)
        got = self.lib.bu_create(d, c.byref(card.media), name, blocks, c.byref(at))
        if got == 0:
            for i, block in enumerate(card.chain(at.value + 1)):     # give the file a content of its own
                card.image[block * BLOCK:(block + 1) * BLOCK] = (name + bytes([i])).ljust(64, b".") * 128
        return got

    def op(self, card, d, what, *names):
        return getattr(self.lib, "bu_" + what)(d, c.byref(card.media), *names)

    def content(self, card, blocks):
        return b"".join(bytes(card.image[b * BLOCK:(b + 1) * BLOCK]) for b in blocks)

    def contents(self, card):
        return {name: self.content(card, blocks) for name, blocks in card.files().items()}

    def listed(self, d, pattern=b"*", deleted=0):
        cursor, out = c.c_int(0), []
        while True:
            i = self.lib.bu_next(d, pattern, deleted, c.byref(cursor))
            if i < 0:
                return out
            out.append(i)


class Format(Base):
    def test_a_blank_card_becomes_an_empty_directory(self):
        card = self.formatted()
        self.assertEqual(card.frame(0), summed(b"MC"))
        self.assertTrue(all(checksum(card.frame(n)) == card.frame(n)[127] for n in range(36)))
        self.assertEqual([card.entry(n) for n in range(1, 16)], [(0xa0, 0, 0xffff, b"")] * 15)
        self.assertTrue(all(card.frame(16 + n)[:4] == b"\xff" * 4 for n in range(20)))

    def test_a_format_that_stops_part_way_leaves_an_unformatted_card(self):
        old = self.formatted()
        self.create(old, self.loaded(old), b"OLD")
        for torn in (False, True):
            for stop in range(1, 64):
                card = Card(old.image)
                card.fail_at, card.torn = stop, torn
                self.assertEqual(self.op(card, self.dir_buffer(), "format"), IO, stop)
                self.assertNotEqual(card.frame(0)[:2], b"MC", stop)


class Load(Base):
    def test_an_unformatted_or_unreadable_card_is_never_written(self):
        for card, want in ((Card(), UNFORMATTED), (Card(b"\xff" * 16 * BLOCK), UNFORMATTED)):
            self.assertEqual(self.lib.bu_load(self.dir_buffer(), c.byref(card.media)), want)
            self.assertEqual(card.writes, [])
        for sector in (0, 7, 20):
            card = self.formatted()
            card.bad_reads = {sector}
            self.assertEqual(self.lib.bu_load(self.dir_buffer(), c.byref(card.media)), IO)
            self.assertEqual(card.writes, [])

    def test_a_damaged_directory_frame_is_neither_a_file_nor_free(self):
        card = self.formatted()
        d = self.loaded(card)
        self.create(card, d, b"TWO", 2)
        card.image[1 * FRAME + 20] ^= 1                         # the head's frame: block 2 is now an orphan
        d = self.loaded(card)
        self.assertEqual(self.listed(d), [])
        self.assertEqual(self.create(card, d, b"BIG", 14), FULL)
        self.assertEqual(self.create(card, d, b"REST", 13), 0)
        self.assertNotIn(2, card.files()[b"REST"])


class Create(Base):
    def test_a_file_gets_the_asked_blocks(self):
        card = self.formatted()
        d = self.loaded(card)
        self.assertEqual(self.create(card, d, b"ONE", 1), 0)
        self.assertEqual(self.create(card, d, b"THREE", 3), 0)
        self.assertEqual(card.files(), {b"ONE": [1], b"THREE": [2, 3, 4]})
        self.assertEqual([card.entry(n)[:2] for n in (2, 3, 4)], [(0x51, 3 * BLOCK), (0x52, 0), (0x53, 0)])
        self.assertEqual(self.listed(self.loaded(card)), [0, 1])

    def test_refusals_write_nothing(self):
        card = self.formatted()
        d = self.loaded(card)
        self.create(card, d, b"TEN", 10)
        card.writes = []
        for name, blocks, want in ((b"TEN", 1, EXISTS), (b"SIX", 6, FULL), (b"NONE", 0, FULL), (b"HUGE", 16, FULL),
                                   (b"", 1, NOT_FOUND), (b"A*", 1, NOT_FOUND), (b"A?", 1, NOT_FOUND), (b"N" * 21, 1, NOT_FOUND)):
            self.assertEqual(self.create(card, d, name, blocks), want, name)
        self.assertEqual(card.writes, [])

    def test_a_twenty_character_name_is_whole(self):
        card = self.formatted()
        d = self.loaded(card)
        self.assertEqual(self.create(card, d, b"BESLUS-00000ABCDEFGH"), 0)
        self.assertEqual(list(card.files()), [b"BESLUS-00000ABCDEFGH"])
        self.assertEqual(self.lib.bu_find(self.loaded(card), b"BESLUS-00000ABCDEFGH", 0), 0)

    def test_taking_a_deleted_files_blocks_ends_its_chance_of_coming_back(self):
        card = self.formatted()
        d = self.loaded(card)
        self.create(card, d, b"FILL", 1)
        self.create(card, d, b"OLD", 3)                          # blocks 2, 3, 4
        self.op(card, d, "erase", b"FILL")
        self.op(card, d, "erase", b"OLD")
        self.assertEqual(self.create(card, d, b"NEW", 2), 0)     # blocks 1 and 2
        self.assertEqual(self.op(card, d, "undelete", b"OLD"), NOT_FOUND)
        self.assertEqual([card.entry(n)[0] for n in (3, 4)], [0xa0, 0xa0])


def fragmented(t):
    """Files A(1), B(1), C(1) with B erased, then D(2) over blocks 2 and 4."""
    card = t.formatted()
    d = t.loaded(card)
    for name in (b"A", b"B", b"C"):
        t.create(card, d, name)
    t.op(card, d, "erase", b"B")
    t.create(card, d, b"D", 2)
    return card


class Interrupted(Base):
    """Every write of every changing call, failing cleanly or half done."""

    def every_stop(self, before, what, names, check):
        whole = Card(before.image)
        d = self.loaded(whole)
        whole.writes = []
        self.assertEqual(self.run_op(whole, d, what, names), 0)
        self.assertTrue(whole.writes)
        for torn in (False, True):
            for stop in range(len(whole.writes)):
                card = Card(before.image)
                d = self.loaded(card)
                card.writes, card.fail_at, card.torn = [], stop, torn
                self.assertEqual(self.run_op(card, d, what, names), IO, (stop, torn))
                card.fail_at = None
                with self.subTest(stop=stop, torn=torn):
                    check(card, self.loaded(card), torn)

    def run_op(self, card, d, what, names):
        if what == "create":
            return self.lib.bu_create(d, c.byref(card.media), names[0], names[1], c.byref(c.c_int()))
        return self.op(card, d, what, *names)

    def others_unharmed(self, before, card, but):
        now = self.contents(card)
        for name, data in self.contents(before).items():
            if name != but:
                self.assertEqual(now.get(name), data, name)

    def back(self, now, d, torn, was):
        """Wherever the call stopped, a sector half written included, the file is there or comes back whole."""
        if b"D" not in now.files():
            self.assertEqual(self.op(now, d, "undelete", b"D"), 0, "the stopped call lost the file")
        self.assertEqual(self.contents(now)[b"D"], was)

    def test_create(self):
        card = self.formatted()
        d = self.loaded(card)
        self.create(card, d, b"KEEP", 2)
        self.create(card, d, b"OLD", 3)
        self.op(card, d, "erase", b"OLD")
        old = self.content(card, card.chain(3))

        def check(now, d, torn):
            self.others_unharmed(card, now, b"")
            if not torn:                                 # a half written first entry may already be the whole file
                self.assertNotIn(b"NEW", now.files())
            if self.op(now, d, "undelete", b"OLD") == 0:
                self.assertEqual(self.contents(now)[b"OLD"], old)

        self.every_stop(card, "create", (b"NEW", 4), check)

    def test_erase(self):
        card = fragmented(self)
        was = self.contents(card)[b"D"]

        def check(now, d, torn):
            self.others_unharmed(card, now, b"D")
            self.back(now, d, torn, was)

        self.every_stop(card, "erase", (b"D",), check)

    def test_undelete(self):
        card = fragmented(self)
        was = self.contents(card)[b"D"]
        self.op(card, self.loaded(card), "erase", b"D")

        def check(now, d, torn):
            self.others_unharmed(card, now, b"")
            self.back(now, d, torn, was)

        self.every_stop(card, "undelete", (b"D",), check)

    def test_rename(self):
        card = fragmented(self)
        was = self.contents(card)[b"D"]

        def check(now, d, torn):
            self.others_unharmed(card, now, b"D")
            found = [v for k, v in self.contents(now).items() if k in (b"D", b"E")]
            self.assertEqual(found, [was])

        self.every_stop(card, "rename", (b"D", b"E"), check)

    def test_a_frame_another_writer_left_bytes_in_is_not_hidden_either(self):
        card = fragmented(self)
        block = card.files() and [b for b, f in ((n, card.entry(n)) for n in range(1, 16)) if f[0] == 0x51 and f[3] == b"D"][0]
        frame = bytearray(card.frame(block))
        frame[31:127] = bytes(range(7, 103))
        card.image[block * FRAME:(block + 1) * FRAME] = summed(frame[:127])
        was = self.contents(card)[b"D"]

        def check(now, d, torn):
            self.assertEqual([v for k, v in self.contents(now).items() if k in (b"D", b"E")], [was])

        self.every_stop(card, "rename", (b"D", b"E"), check)


class EraseRenameUndelete(Base):
    def test_the_states_after_an_erase(self):
        card = self.formatted()
        d = self.loaded(card)
        self.create(card, d, b"KEEP")
        self.create(card, d, b"TWO", 2)
        self.assertEqual(self.op(card, d, "erase", b"TWO"), 0)
        self.assertEqual([card.entry(n)[0] for n in (1, 2, 3)], [0x51, 0xa1, 0xa3])
        self.assertEqual((self.listed(d), self.listed(d, deleted=1)), ([0], [1]))
        self.assertEqual(self.op(card, d, "undelete", b"TWO"), 0)
        self.assertEqual([card.entry(n)[0] for n in (1, 2, 3)], [0x51, 0x51, 0x53])

    def test_names_that_are_not_there_or_empty_change_nothing(self):
        card = self.formatted()
        d = self.loaded(card)
        self.create(card, d, b"ONE")
        self.create(card, d, b"TWO")
        card.writes = []
        for what, names, want in (("erase", (b"NO",), NOT_FOUND), ("erase", (b"",), NOT_FOUND), ("erase", (b"*",), NOT_FOUND),
                                  ("undelete", (b"NO",), NOT_FOUND), ("undelete", (b"ONE",), EXISTS), ("rename", (b"NO", b"X"), NOT_FOUND),
                                  ("rename", (b"ONE", b"TWO"), EXISTS), ("rename", (b"ONE", b""), NOT_FOUND),
                                  ("rename", (b"", b"X"), NOT_FOUND)):
            self.assertEqual(self.op(card, d, what, *names), want, (what, names))
        self.assertEqual(card.writes, [])

    def test_a_question_mark_erases_the_first_match_only(self):
        card = self.formatted()
        d = self.loaded(card)
        self.create(card, d, b"AB1")
        self.create(card, d, b"AB2")
        self.assertEqual(self.op(card, d, "erase", b"AB?"), 0)
        self.assertEqual(list(card.files()), [b"AB2"])

    def test_an_erase_never_touches_a_block_another_file_holds(self):
        card = self.formatted()
        card.set_entry(1, 0x51, 2 * BLOCK, 2, b"X")             # cross-linked: both lead to block 3
        card.set_entry(2, 0x51, 2 * BLOCK, 2, b"Y")
        card.set_entry(3, 0x53)
        self.assertEqual(self.op(card, self.loaded(card), "erase", b"X"), 0)
        self.assertEqual(card.entry(3)[0], 0x53)


class Sectors(Base):
    def test_a_files_sectors_follow_its_chain(self):
        card = fragmented(self)
        d = self.loaded(card)
        i = self.lib.bu_find(d, b"D", 0)
        self.assertEqual([self.lib.bu_sector(d, i, n) for n in (0, 63, 64, 127, 128)], [2 * 64, 2 * 64 + 63, 4 * 64, 4 * 64 + 63, -1])

    def test_a_listed_broken_sector_is_replaced(self):
        card = self.formatted()
        self.create(card, self.loaded(card), b"ONE")
        card.image[18 * FRAME:19 * FRAME] = summed((64 + 5).to_bytes(4, "little"))
        d = self.loaded(card)
        self.assertEqual([self.lib.bu_sector(d, 0, n) for n in (4, 5)], [64 + 4, 36 + 2])

    def test_a_chain_of_the_wrong_length_reads_nothing(self):
        card = self.formatted()
        card.set_entry(1, 0x51, 2 * BLOCK, 0xffff, b"SHORT")
        self.assertEqual(self.lib.bu_sector(self.loaded(card), 0, 0), -1)


class Match(Base):
    def test_wildcards_and_the_end_of_name_fault(self):
        for pattern, name, want in ((b"BA*", b"BAXY", 1), (b"??A?", b"AAA1", 1), (b"??A?", b"AAB2", 0), (b"AB", b"ABC", 0),
                                    (b"ABC", b"AB", 0), (b"FILE?.DAT", b"FILE", 1), (b"FILE?.DAT", b"FILE2.DAT", 1)):
            self.assertEqual(self.lib.bu_match(pattern, name, 1), want, (pattern, name))

    def test_a_star_counts_only_in_a_search(self):
        self.assertEqual((self.lib.bu_match(b"A*", b"ABC", 0), self.lib.bu_match(b"A?C", b"ABC", 0)), (0, 1))


if __name__ == "__main__":
    unittest.main()
