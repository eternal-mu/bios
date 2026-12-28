# SPDX-License-Identifier: MPL-2.0
"""Tests of the open sm1 image on the bench model (bench.py). They check the observable contract
; they never compare with any other image. The image under test is
neogeo/prebuilt/sm1.bin (check.sh proves it equals a fresh build); SM1_IMAGE overrides it."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bench  # noqa: E402
sys.path.insert(0, os.path.join(HERE, "..", "..", "branding", "jingles", "src"))
import export  # noqa: E402

IMAGE = os.environ.get("SM1_IMAGE", os.path.join(HERE, "..", "prebuilt", "sm1.bin"))
MS = bench.CLOCK // 1000
SETTLE = 20 * MS            # far more than any handler needs
LOOP = 0xFFFD
TICK = bench.TIMER_A_T * (1024 - 85)          # $07 counts frames with timer A at NA = 85: 16.9 ms, a frame of an MVS


def image():
    with open(IMAGE, "rb") as f:
        return f.read()


def idle_board(noisy=True):
    b = bench.Board(image(), noisy)
    b.run(SETTLE)
    return b


def command(b, value, until=None, limit=SETTLE):
    """Sends a command and runs until `until()` (default: the CPU is idle again or parked), returning the T-states used."""
    b.send(value)
    done = until or (lambda: b.cpu.halted or b.cpu.pc >= LOOP)
    # the command must first be taken: run at least one step so a halted CPU wakes
    b.step()
    used = b.run_until(done, limit)
    assert used is not None, f"command {value:#04x} did not finish"
    return used


def after_01(b):
    b.send(0x01)
    b.run(SETTLE)
    assert b.cpu.pc >= LOOP, "not parked in RAM"


class Image(unittest.TestCase):
    def test_size_and_vectors(self):
        d = image()
        self.assertEqual(len(d), 131072)
        self.assertEqual(d[0], 0xF3)                          # di at the reset vector
        self.assertEqual(d[0x38:0x3A] != b"\xff\xff", True)
        self.assertEqual(d[0x66] != 0xFF, True)

    def test_rest_of_the_file_is_unprogrammed(self):        # the upper half and the unused rest are $FF
        d = image()
        self.assertEqual(set(d[0x10000:]), {0xFF})
        used = max(i for i, v in enumerate(d[:0x8000]) if v != 0xFF)
        self.assertLess(used, 0x1000)
        self.assertEqual(set(d[used + 1:]), {0xFF})

    def test_no_vendor_or_version_text(self):
        d = image()
        for needle in (b"SNK", b"NEO", b"Neo", b"Ver", b"(C)", b"(c)"):
            self.assertNotIn(needle, d)


class ResetToIdle(unittest.TestCase):
    def setUp(self):
        self.b = idle_board()

    def test_idle_state(self):
        b = self.b
        self.assertTrue(b.cpu.halted)
        self.assertTrue(b.nmi_enabled)
        self.assertTrue(b.cpu.iff1)
        self.assertEqual(b.cpu.im, 1)
        self.assertEqual(b.cpu.sp, 0xFFFC)

    def test_chip_silent_from_a_noisy_start(self):
        self.assertEqual(self.b.ym.audible(), [])

    def test_reply_stays_zero(self):                         # 
        self.assertEqual(self.b.reply, 0)
        self.assertTrue(all(v == 0 for _, v in self.b.reply_log))

    def test_the_command_latch_is_cleared_first(self):
        b = bench.Board(image())
        b.latch, b.latch_pending = 0x55, True
        b.run(SETTLE)
        self.assertFalse(b.latch_pending)
        self.assertEqual(b.reply_log and b.reply_log[-1][1], 0)

    def test_chip_protocol_is_respected(self):
        self.assertEqual(self.b.violations, [])
        self.assertGreater(len(self.b.ym_log), 20)

    def test_silencing_leaves_nothing_in_release(self):
        ym = self.b.ym
        self.assertTrue(all(v == 0xFF for v in ym.fm_rr.values()) and len(ym.fm_rr) == 16)
        self.assertTrue(all(v == 0x7F for v in ym.fm_tl.values()) and len(ym.fm_tl) == 16)

    def test_every_voice_class_is_written(self):
        regs = {(c, r) for _, c, r, _ in self.b.ym_log}
        for want in [(0, 0x07), (0, 0x08), (0, 0x09), (0, 0x0A), (0, 0x28), (0, 0x10), (0, 0x24), (0, 0x25), (0, 0x26), (0, 0x27), (1, 0x00), (1, 0x01)]:
            self.assertIn(want, regs)
        keyoffs = [v for _, c, r, v in self.b.ym_log if (c, r) == (0, 0x28)]
        self.assertEqual(sorted(keyoffs), [1, 2, 5, 6])      # operator bits clear
        dump = [v for _, c, r, v in self.b.ym_log if (c, r) == (1, 0x00)]
        self.assertEqual(dump, [0xBF])                       # dump bit and all six channels

    def test_only_spec_ports_and_work_ram_are_touched(self):
        self.assertEqual(self.b.stray_ports, [])
        self.assertEqual(self.b.stray_writes, [])
        self.assertEqual(self.b.rom_reads_high, 0)           # no banked window use

    def test_a_command_during_start_up_is_not_lost(self):
        b = bench.Board(image())
        b.run(100)                                           # past the latch clear, inside the silence sequence
        b.send(0x01)                                         # NMI is still disabled: the command waits in the latch
        b.run(SETTLE)
        self.assertEqual(b.reply, 0x01)
        self.assertGreaterEqual(b.cpu.pc, LOOP)

    def test_irq_is_acknowledged_and_returns_to_idle(self):
        b = self.b
        n = len(b.ym_log)
        b.cpu.irq(True)
        b.step()                                             # taken: vector $0038
        self.assertEqual(b.cpu.pc, 0x38)
        b.cpu.irq(False)
        b.run(SETTLE)
        self.assertEqual(b.ym_log[n:][0][2:], (0x27, 0x30))
        self.assertTrue(b.cpu.halted and b.cpu.iff1)
        self.assertEqual(b.violations, [])


class Command01(unittest.TestCase):
    def test_reply_is_one_after_the_chip_is_silent_and_the_loop_exists(self):
        b = idle_board()
        b.ym.load_noise()
        seen = {}
        orig = b.port_out

        def spy(port, val, high=0):
            if port == 0x0C and val == 1:
                seen["audible"] = b.ym.audible()
                seen["loop"] = bytes(b.ram[LOOP - bench.RAM_BASE:LOOP - bench.RAM_BASE + 3])
            orig(port, val, high)
        b.port_out = spy
        used = command(b, 0x01, until=lambda: b.reply == 1)
        self.assertEqual(seen["audible"], [])
        self.assertEqual(seen["loop"], bytes([0xC3, LOOP & 0xFF, LOOP >> 8]))
        self.assertLess(used, bench.FRAME_T)                 # well inside a frame

    def test_parks_in_ram_and_never_runs_rom_again(self):
        b = idle_board()
        b.send(0x01)
        b.run(SETTLE)
        rom_before = b.rom_steps
        b.run(50 * MS)
        self.assertEqual(b.rom_steps, rom_before)
        self.assertEqual(b.cpu.pc, LOOP)
        self.assertEqual(b.reply, 1)
        self.assertTrue(b.cpu.iff1)                          # interrupts enabled

    def test_latches_are_cleared_before_the_reply_and_it_is_written_last(self):
        b = idle_board()
        b.send(0x01)
        b.run(SETTLE)
        vals = [v for _, v in b.reply_log[-2:]]
        self.assertEqual(vals, [0, 1])
        last_ym = b.ym_log[-1][0]
        self.assertGreater(b.reply_log[-1][0], last_ym)      # the reply follows the final chip write
        self.assertFalse(b.latch_pending)

    def test_chip_protocol_and_stack(self):
        b = idle_board()
        b.send(0x01)
        b.run(SETTLE)
        self.assertEqual(b.violations, [])
        self.assertEqual(b.stray_writes, [])
        self.assertGreaterEqual(b.min_sp, 0xFFF0)

    def test_repeated_01_answers_each_time(self):
        b = idle_board()
        for _ in range(3):
            b.ym.load_noise()
            before = len(b.reply_log)
            b.send(0x01)
            b.run(SETTLE)
            self.assertEqual(b.reply, 1)
            self.assertEqual([v for _, v in b.reply_log[before:]], [0, 1])
            self.assertEqual(b.ym.audible(), [])

    def test_01_from_the_ram_loop_with_the_rom_still_there(self):
        b = idle_board()
        after_01(b)
        b.ym.load_noise()
        b.send(0x01)
        b.run(SETTLE)
        self.assertEqual((b.cpu.pc, b.reply, b.ym.audible()), (LOOP, 1, []))


class Command03(unittest.TestCase):
    def test_soft_reset_returns_to_the_start_within_100_ms(self):
        b = idle_board()
        after_01(b)
        n = len(b.reply_log)
        t0 = b.t
        b.send(0x03)
        visited_start = False
        while not b.cpu.halted:                               # idle again = the reset path has run to its end
            b.step()
            visited_start |= b.cpu.pc == 0x0100               # the start code the reset vector jumps to
            self.assertLess(b.t - t0, 100 * MS)
        self.assertTrue(visited_start)
        self.assertLess(b.t - t0, bench.FRAME_T)            # in fact inside one frame, far under the 100 ms budget
        self.assertEqual(b.reply_log[n:][-1][1], 0)          # reply latch reads $00 after the reset
        self.assertEqual(b.reply, 0)
        self.assertTrue(b.nmi_enabled)
        self.assertEqual(b.cpu.sp, 0xFFFC)

    def test_03_produces_no_reply_value_other_than_zero(self):
        b = idle_board()
        n = len(b.reply_log)
        b.send(0x03)
        b.run(SETTLE)
        self.assertTrue(all(v == 0 for _, v in b.reply_log[n:]))

    def test_chip_silent_and_protocol_clean_after_03(self):
        b = idle_board()
        after_01(b)
        b.ym.load_noise()
        b.send(0x03)
        b.run(SETTLE)
        self.assertEqual(b.ym.audible(), [])
        self.assertEqual(b.violations, [])

    def test_the_full_cycle_works_again_after_03(self):
        b = idle_board()
        for _ in range(2):
            after_01(b)
            self.assertEqual(b.reply, 1)
            b.send(0x03)
            b.run(SETTLE)
            self.assertEqual(b.reply, 0)
            self.assertTrue(b.cpu.halted)


class Command02(unittest.TestCase):
    def test_reply_80_once_no_chip_writes_registers_kept(self):    # 
        b = idle_board()
        b.cpu.a, b.cpu.f = 0x5A, 0x91
        b.cpu.b, b.cpu.h = 0x12, 0x34
        n_reply, n_ym = len(b.reply_log), len(b.ym_log)
        used = command(b, 0x02)
        self.assertEqual([v for _, v in b.reply_log[n_reply:]], [0x80])
        self.assertEqual(b.reply, 0x80)
        self.assertEqual(len(b.ym_log), n_ym)
        self.assertEqual((b.cpu.a, b.cpu.f, b.cpu.b, b.cpu.h), (0x5A, 0x91, 0x12, 0x34))
        self.assertTrue(b.cpu.halted and b.cpu.iff1)
        self.assertEqual(b.cpu.sp, 0xFFFC)
        self.assertLess(used, bench.FRAME_T // 100)

    def test_still_answers_01_and_03_afterwards(self):
        b = idle_board()
        command(b, 0x02)
        after_01(b)
        self.assertEqual(b.reply, 1)
        b.send(0x03)
        b.run(SETTLE)
        self.assertEqual((b.reply, b.cpu.halted), (0, True))

    def test_02_while_parked_in_ram_returns_to_the_loop(self):
        b = idle_board()
        after_01(b)
        b.send(0x02)
        b.run(SETTLE)
        self.assertEqual((b.cpu.pc, b.reply), (LOOP, 0x80))


class OtherCommands(unittest.TestCase):
    def test_every_other_byte_replies_80_once(self):          # 
        b = idle_board()
        n_ym = len(b.ym_log)
        for v in range(256):
            if v in (0x00, 0x01, 0x03, 0x07, 0x10):
                continue
            n = len(b.reply_log)
            command(b, v)
            self.assertEqual([r for _, r in b.reply_log[n:]], [0x80], v)
            self.assertTrue(b.cpu.halted, v)
            self.assertEqual(b.cpu.sp, 0xFFFC, v)
        self.assertEqual(len(b.ym_log), n_ym)
        self.assertEqual(b.violations, [])

    def test_00_and_10_give_no_reply_and_leave_the_latch(self):
        b = idle_board()
        for v in (0x00, 0x10):
            command(b, 0x05)                                  # latch at $80
            n = len(b.reply_log)
            command(b, v)
            self.assertEqual(len(b.reply_log), n, v)
            self.assertEqual(b.reply, 0x80, v)
            self.assertTrue(b.cpu.halted and b.cpu.iff1, v)
            self.assertEqual(b.cpu.sp, 0xFFFC, v)
        n_ym = len(b.ym_log)
        command(b, 0x00)
        self.assertEqual(len(b.ym_log), n_ym)

    def test_00_and_10_keep_the_registers(self):
        for v in (0x00, 0x10):
            b = idle_board()
            b.cpu.a, b.cpu.f = 0x5A, 0x91
            command(b, v)
            self.assertEqual((b.cpu.a, b.cpu.f), (0x5A, 0x91), v)

    def test_10_still_answers_01_and_03(self):
        b = idle_board()
        command(b, 0x10)
        after_01(b)
        self.assertEqual(b.reply, 1)
        b.send(0x03)
        b.run(SETTLE)
        self.assertEqual((b.reply, b.cpu.halted), (0, True))

    def test_every_byte_after_a_soft_reset_each_time(self):
        b = idle_board()
        for v, want in ((0x00, None), (0x04, 0x80), (0x7F, 0x80), (0x80, 0x80), (0xFF, 0x80), (0x10, None)):
            after_01(b)
            b.send(0x03)
            b.run(SETTLE)
            self.assertEqual(b.reply, 0)
            n = len(b.reply_log)
            command(b, v)
            self.assertEqual([r for _, r in b.reply_log[n:]], [] if want is None else [want], v)
            self.assertEqual(b.reply, 0 if want is None else want, v)
            after_01(b)
            self.assertEqual(b.reply, 1)

    def test_back_to_back_commands_the_last_one_wins_if_the_first_is_not_yet_taken(self):
        b = idle_board()
        b.send(0x05)
        b.send(0x01)                                         # replaces the latch before the NMI is taken
        b.step()
        b.run(SETTLE)
        self.assertEqual(b.reply, 0x01)


class Command07(unittest.TestCase):
    """Play the boot jingle (the MVS eye-catcher's sound): the exporter's register stream, a frame a tick of timer A, inside the NMI handler. It then
    returns to a loop it interrupted in RAM; code it interrupted in ROM is not resumed (the ROM under it may have been switched), the CPU halts."""

    def play(self, b, seconds=2.0):
        n = len(b.ym_log)
        b.send(0x07)
        b.run(int(seconds * bench.CLOCK))
        return b.ym_log[n:]

    def test_the_stream_is_written_a_frame_a_tick(self):
        frames = export.ym2610_frames(export.load("converge"), export.NEO_END)
        log = self.play(idle_board(noisy=False))
        want = [(0x24, 21), (0x25, 1), (0x27, 0x15)] + frames[0]
        starts = []
        for frame in frames[1:]:
            starts.append(len(want))
            want += [(0x27, 0x15)] + frame                    # the flag is reset, then the frame
        want += [(0x24, 0), (0x25, 0), (0x27, 0x30)]
        self.assertEqual({chip for _, chip, _, _ in log}, {0})
        self.assertEqual([(r, v) for _, _, r, v in log], want)
        loaded = log[2][0]
        for k, at in enumerate(starts, 1):
            self.assertAlmostEqual(log[at][0] - loaded, k * TICK, delta=2000, msg="frame %d" % k)

    def test_it_leaves_the_chip_silent_and_the_timer_stopped(self):
        b = idle_board(noisy=False)
        self.assertGreater(len(self.play(b)), 100)
        self.assertEqual(b.ym.audible(), [])
        self.assertFalse(b.timer_a_flag)
        self.assertEqual(b.violations, [])

    def untouched(self, b):
        """Sends $07 and checks that it returned with the registers, the stack, the reply and the RAM below the NMI's own two pushes unchanged."""
        regs = dict(zip("afbcdehl", (0x5A, 0x91, 0x12, 0x13, 0x14, 0x15, 0x16, 0x17)))
        for k, v in regs.items():
            setattr(b.cpu, k, v)
        sp, ram, replies, reply = b.cpu.sp, bytes(b.ram), len(b.reply_log), b.reply
        self.play(b)
        self.assertEqual({k: getattr(b.cpu, k) for k in regs}, regs)
        self.assertEqual((b.cpu.sp, b.reply, len(b.reply_log)), (sp, reply, replies))
        changed = [bench.RAM_BASE + i for i, (old, new) in enumerate(zip(ram, b.ram)) if old != new]
        self.assertEqual([a for a in changed if not sp - 4 <= a < sp], [])
        self.assertEqual((b.stray_writes, b.stray_ports), ([], []))

    def test_it_never_resumes_code_it_interrupted_in_rom(self):
        # a cart's program halted in its own ROM stays halted through the eye-catcher; woken, it would run whatever the board's ROM holds at that address
        b = idle_board(noisy=False)
        b.cpu.pc = 0x7000                                 # past a HALT of its own, where this ROM holds nothing to come back to
        self.untouched(b)
        self.assertTrue(b.cpu.halted)
        self.assertLess(b.cpu.pc, bench.RAM_BASE)
        command(b, 0x00)
        self.assertTrue(b.cpu.halted)
        after_01(b)
        self.assertEqual(b.reply, 1)
        b.send(0x03)
        b.run(SETTLE)
        self.assertEqual((b.cpu.halted, b.cpu.iff1, b.reply, b.cpu.sp), (True, True, 0, 0xFFFC))

    def test_it_returns_to_a_loop_parked_in_ram(self):
        b = idle_board(noisy=False)
        after_01(b)
        self.untouched(b)
        self.assertEqual((b.cpu.pc >= LOOP, b.cpu.iff1), (True, True))

    def test_01_stops_it_at_once(self):
        b = idle_board(noisy=False)
        self.play(b, 0.3)
        self.assertNotEqual(b.ym.audible(), [])
        after_01(b)
        self.assertEqual((b.reply, b.ym.audible()), (1, []))
        n = len(b.ym_log)
        b.run(bench.CLOCK // 10)
        self.assertEqual(len(b.ym_log), n)

    def test_03_stops_it_at_once(self):
        b = idle_board(noisy=False)
        self.play(b, 0.3)
        self.assertNotEqual(b.ym.audible(), [])
        b.send(0x03)
        b.run(SETTLE)
        self.assertEqual((b.cpu.halted, b.reply, b.ym.audible()), (True, 0, []))


class Protocol(unittest.TestCase):
    def test_all_writes_in_a_full_session_are_clean(self):
        b = idle_board()
        for c in (0x02, 0x01, 0x01, 0x03, 0x01, 0x03, 0x07, 0x01):
            b.ym.load_noise()
            b.send(c)
            b.run(SETTLE)
            self.assertEqual(b.violations, [], c)
        self.assertEqual(b.stray_ports, [])
        self.assertEqual(b.stray_writes, [])
        self.assertEqual(b.rom_reads_high, 0)

    def test_the_bench_rejects_an_unpolled_chip_write(self):
        # a self-check of the model: two data writes in a row without waiting are flagged
        b = bench.Board(image())
        b.t = 100
        b.port_out(0x04, 0x07)
        b.t += 20
        b.port_out(0x05, 0x3F)
        b.t += 20
        b.port_out(0x04, 0x08)
        self.assertEqual([v[2] for v in b.violations], ["write while busy"])


if __name__ == "__main__":
    unittest.main()
