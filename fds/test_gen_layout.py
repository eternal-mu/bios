# SPDX-License-Identifier: MPL-2.0
import os
import re
import tomllib
import unittest

import gen_layout

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATE = "SEGMENTS {\n    LOW: load = ROM, type = ro, start = $E000;\n#@PINNED@\n    HIGH: load = ROM, type = ro, start = $EC80;\n}\n"


class RenderTest(unittest.TestCase):
    def pins(self, *syms):
        return {"symbol": [{"name": n, "address": a} for n, a in syms]}

    def test_symbols_become_segments_in_address_order(self):
        out = gen_layout.render(TEMPLATE, self.pins(("B", 0xE200), ("A", 0xE149)))
        self.assertLess(out.index("A: load"), out.index("B: load"))
        self.assertIn("A: load = ROM, type = ro, start = $E149;", out)
        self.assertNotIn("#@PINNED@", out)
        self.assertTrue(out.index("LOW:") < out.index("A: load") < out.index("HIGH:"))

    def test_no_symbols_is_an_error(self):
        with self.assertRaises(ValueError):
            gen_layout.render(TEMPLATE, {"symbol": []})

    def test_a_repeated_name_or_address_is_an_error(self):
        with self.assertRaises(ValueError):
            gen_layout.render(TEMPLATE, self.pins(("A", 0xE149), ("A", 0xE150)))
        with self.assertRaises(ValueError):
            gen_layout.render(TEMPLATE, self.pins(("A", 0xE149), ("B", 0xE149)))

    def test_an_address_outside_the_window_is_an_error(self):
        for addr in (0xDFFF, 0xFFFA, 0x0000):
            with self.assertRaises(ValueError):
                gen_layout.render(TEMPLATE, self.pins(("A", addr)))

    def test_a_template_without_exactly_one_marker_is_an_error(self):
        for t in ("SEGMENTS {\n}\n", TEMPLATE.replace("}\n", "#@PINNED@\n}\n")):
            with self.assertRaises(ValueError):
                gen_layout.render(t, self.pins(("A", 0xE149)))


class RepoFilesTest(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(HERE, "pins.toml"), "rb") as f:
            self.pins = tomllib.load(f)
        with open(os.path.join(HERE, "fds.cfg"), encoding="utf-8") as f:
            self.template = f.read()

    def test_the_real_pins_render(self):
        out = gen_layout.render(self.template, self.pins)
        self.assertEqual(len(re.findall(r"^    \w+: load = ROM, type = ro, start = \$E[0-9A-F]{3};$", out, re.M)), len(self.pins["symbol"]))   # LOW and HIGH are aligned differently and are not counted

    def test_the_sources_define_every_pinned_symbol_in_its_own_segment(self):
        src = ""
        for name in ("core.s", "helpers.s", "disk.s", "boot.s"):
            with open(os.path.join(HERE, name), encoding="utf-8") as f:
                src += f.read()
        for s in self.pins["symbol"]:
            n = s["name"]
            self.assertIn('.segment "%s"' % n, src, n)
            self.assertIn(".export %s" % n, src, n)

    def test_pinned_gaps_hold_a_jump_where_the_spec_says_so(self):
        # the gap after a pinned entry is its room; only AppendFile (2 bytes) is below a 3-byte JMP
        addrs = sorted(s["address"] for s in self.pins["symbol"])
        small = [(a, b - a) for a, b in zip(addrs, addrs[1:]) if b - a < 3]
        self.assertEqual(small, [(0xE237, 2)])


if __name__ == "__main__":
    unittest.main()
