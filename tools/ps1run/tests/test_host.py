# SPDX-License-Identifier: MPL-2.0
"""A verdict must not depend on how busy the machine is."""
import unittest

from ps1run import host


class Deterministic(unittest.TestCase):
    def test_rearmed_reads_the_disc_without_a_read_ahead_thread(self):
        options = host.CORES["rearmed"][2]("scph5501.bin")
        self.assertEqual(options.get("pcsx_rearmed_cd_readahead"), "0")

    def test_the_recompiler_cell_has_the_recompiler_on_and_the_other_has_it_off(self):
        self.assertEqual(host.CORES["rearmed"][2]("scph5501.bin")["pcsx_rearmed_drc"], "disabled")
        self.assertEqual(host.CORES[host.DRC][2]("scph5501.bin")["pcsx_rearmed_drc"], "enabled")


if __name__ == "__main__":
    unittest.main()
