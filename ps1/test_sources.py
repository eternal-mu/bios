# SPDX-License-Identifier: MPL-2.0
"""bios.toml lists every file the image is built from: the manifest's digest and CI's choice of what to rebuild come from that list."""
import os
import tomllib
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))


class Sources(unittest.TestCase):
    def test_every_file_the_image_is_built_from_is_listed(self):
        with open(os.path.join(HERE, "bios.toml"), "rb") as f:
            listed = set(tomllib.load(f)["bios"]["sources"])
        wanted = {"ps1/build.sh", "ps1/bios.ld", "ps1/gen_boot.py", "ps1/gen_kanji.py", "ps1/fetch_font.py", "tools/emuboot/provision.py"}
        for top in ("src", "include", "fonts"):
            for directory, _, names in os.walk(os.path.join(HERE, top)):
                wanted.update("ps1/" + os.path.relpath(os.path.join(directory, n), HERE) for n in names if not n.endswith(".md"))
        self.assertEqual(sorted(wanted - listed), [])


if __name__ == "__main__":
    unittest.main()
