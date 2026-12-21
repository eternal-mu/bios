# SPDX-License-Identifier: MPL-2.0
import importlib.util
import os
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("licence_mod", os.path.join(HERE, "..", "licence.py"))
lg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lg)


class LicenceGuardTest(unittest.TestCase):
    def check(self, files):
        with tempfile.TemporaryDirectory() as root:
            for p, data in files.items():
                full = os.path.join(root, p)
                os.makedirs(os.path.dirname(full), exist_ok=True)
                open(full, "wb").write(data)
            return lg.violations(root, list(files))

    def test_mpl_passes(self):
        self.assertEqual(self.check({"a.S": b"; SPDX-License-Identifier: MPL-2.0\n"}), [])

    def test_mit_header_fails(self):
        self.assertEqual(len(self.check({"a.S": b"; SPDX-License-Identifier: MIT\n"})), 1)

    def test_html_comment_style_fails(self):
        self.assertEqual(len(self.check({"a.md": b"<!-- SPDX-License-Identifier: MIT -->\n"})), 1)

    def test_vendored_fonts_skipped(self):
        self.assertEqual(self.check({"branding/fonts/x.txt": b"SPDX-License-Identifier: OFL-1.1\n"}), [])

    def test_branding_and_github_need_header(self):
        for p in ("branding/x.py", "branding/tokens.css", "branding/i.html", ".github/workflows/ci.yml"):
            self.assertEqual(len(self.check({p: b"x\n"})), 1, p)
        self.assertEqual(self.check({"branding/x.py": b"# SPDX-License-Identifier: MPL-2.0\n"}), [])
        self.assertEqual(self.check({"branding/fonts/x.py": b"x\n", "branding/m.md": b"x\n"}), [])

    def test_no_header_passes(self):
        self.assertEqual(self.check({"a.bin": b"\0\1\2"}), [])


if __name__ == "__main__":
    unittest.main()
