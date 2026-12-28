# SPDX-License-Identifier: MPL-2.0
import os
import unittest

from emuboot import fdssave, runner

A, B = fdssave.disk_maker().SAVE_FILES


def ram(phase, load_a=0, load_y=0, write=0xFF, append=0xFF, stage=3, files=()):
    b = bytearray(0x800)
    b[0x400:0x406] = bytes([stage, phase, load_a, load_y, write, append])
    for f, data in files:
        b[f.addr:f.addr + len(data)] = data
    return bytes(b)


WROTE = ram(1, write=0, append=0)
READ = ram(2, load_y=2, files=((A, A.data), (B, B.data)))


def failed(checks):
    return [c.id for c in checks if not c.ok]


class VerdictTest(unittest.TestCase):
    def test_a_written_and_appended_file_read_back_passes(self):
        self.assertEqual(failed(fdssave.verdict(WROTE, READ)), [])
        self.assertEqual([c.id for c in fdssave.verdict(WROTE, READ)], ["write", "append", "reboot", "written file", "appended file"])

    def test_a_failed_write_call_fails_with_its_error_code(self):
        checks = fdssave.verdict(ram(1, write=0x23, append=0), READ)
        self.assertEqual(failed(checks), ["write"])
        self.assertIn("$23", checks[0].detail)

    def test_a_failed_append_call_fails(self):
        self.assertEqual(failed(fdssave.verdict(ram(1, write=0, append=0x23), READ)), ["append"])

    def test_a_first_boot_that_never_finished_fails_both_writes(self):
        self.assertEqual(failed(fdssave.verdict(ram(1, write=0, append=0, stage=1), READ)), ["write", "append"])

    def test_a_first_boot_that_found_the_files_already_there_is_not_a_write(self):
        self.assertEqual(failed(fdssave.verdict(ram(2, load_y=2), READ)), ["write", "append"])

    def test_a_disk_that_was_not_kept_fails_the_reboot_and_both_files(self):
        self.assertEqual(failed(fdssave.verdict(WROTE, WROTE)), ["reboot", "written file", "appended file"])

    def test_one_wrong_byte_names_the_file_and_the_offset(self):
        bad = bytearray(A.data)
        bad[260] ^= 1
        checks = fdssave.verdict(WROTE, ram(2, load_y=2, files=((A, bytes(bad)), (B, B.data))))
        self.assertEqual(failed(checks), ["written file"])
        self.assertIn("byte 260", checks[3].detail)


class FakeCore:
    """Two boots of one disk: the drive's writes show up in save RAM (`keeps`), which the next boot only sees when it is put back."""

    def __init__(self, log, keeps):
        self.log, self.keeps, self.saved = log, keeps, b"\0" * 8

    def load(self, path):
        self.log.append(("load", os.path.basename(path)))

    def run(self, frames=1):
        pass

    def memory(self, kind, offset=0, size=None):
        if kind == fdssave.MEMORY_SAVE_RAM:
            return (b"written!" if self.saved != b"\0" * 8 or not self.log_has_poke() else self.saved) if self.keeps else b""
        return READ if self.log_has_poke() else WROTE

    def log_has_poke(self):
        return any(e[0] == "poke" for e in self.log)

    def poke(self, kind, offset, data):
        self.log.append(("poke", kind, offset, data))

    def close(self):
        self.log.append(("close",))


class RunTest(unittest.TestCase):
    def test_the_disk_the_first_boot_wrote_is_put_back_before_the_second_runs(self):
        log = []
        trace = fdssave.run_save("fceumm", {"disksys.rom": b"x"}, __file__, self.tmp(), open_core=lambda *a: FakeCore(log, True))
        self.assertIsNone(trace.crashed)
        self.assertEqual(failed(trace.checks), [])
        self.assertEqual([e[0] for e in log], ["load", "close", "load", "poke", "close"])
        self.assertEqual(log[3][1:], (fdssave.MEMORY_SAVE_RAM, 0, b"written!"))

    def test_a_core_that_cannot_start_is_a_crash_not_a_pass(self):
        def broken(*a):
            raise fdssave.EmuError("core not found")
        trace = fdssave.run_save("fceumm", {"disksys.rom": b"x"}, __file__, self.tmp(), open_core=broken)
        self.assertIn("core not found", trace.crashed)

    def tmp(self):
        import tempfile
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        return t.name


class PlanTest(unittest.TestCase):
    def test_the_fds_check_saves_on_every_core(self):
        items, notes = runner.generic_items(runner.root_dir(), "fds")
        self.assertEqual([(i.emu, i.case) for i in items if i.case == "save"], [("fceumm", "save"), ("mesen_nes", "save"), ("arq_nes", "save")])
        self.assertEqual(notes, [])
        self.assertEqual(runner.EMUS_FOR["fds"], ["fceumm", "mesen_nes", "arq_nes"])


if __name__ == "__main__":
    unittest.main()
