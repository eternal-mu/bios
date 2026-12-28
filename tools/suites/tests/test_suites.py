# SPDX-License-Identifier: MPL-2.0
"""check.sh --tests-only: the suites run side by side (tools/suites/suites.py), and every step that fails says which one it was."""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
SUITES = os.path.join(ROOT, "tools", "suites", "suites.py")

PASSES = """
    import unittest
    class T(unittest.TestCase):
        def test_one(self):
            pass
"""
LEAVES = """
    import sys, unittest
    class T(unittest.TestCase):
        @classmethod
        def setUpClass(cls):
            sys.exit(%r)
        def test_one(self):
            pass
"""
FAILS = """
    import unittest
    class T(unittest.TestCase):
        def test_one(self):
            self.fail("broken on purpose")
"""
# marks itself as running, waits, and says how many suites it saw running
OVERLAPS = """
    import os, time, unittest
    class T(unittest.TestCase):
        def test_one(self):
            here = os.path.join(%r, str(os.getpid()))
            open(here, "w").close()
            seen = 0
            for _ in range(20):
                seen = max(seen, len(os.listdir(%r)))
                print("first line of", __file__) if _ == 0 else None
                time.sleep(0.05)
            os.unlink(here)
            print("seen", seen)
            print("last line of", __file__)
"""


class Runner(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name

    def suite(self, name, source):
        os.makedirs(os.path.join(self.tmp, name))
        with open(os.path.join(self.tmp, name, "test_%s.py" % name), "w") as f:
            f.write(textwrap.dedent(source))

    def run_suites(self, *args):
        r = subprocess.run([sys.executable, "-I", SUITES, *args], cwd=self.tmp, capture_output=True, text=True, timeout=120)
        return r.returncode, r.stdout + r.stderr

    def named(self, out):
        return re.findall(r"(?m)^check: step failed: unit test suite (\S+) \(", out)

    def test_passing_suites_exit_0_and_keep_their_output(self):
        self.suite("a", PASSES)
        self.suite("b", PASSES)
        code, out = self.run_suites("a", "b")
        self.assertEqual(code, 0, out)
        self.assertEqual(len(re.findall(r"(?m)^Ran 1 test in ", out)), 2, out)
        self.assertEqual(self.named(out), [])

    def test_a_failing_suite_is_named_and_the_others_still_run(self):
        self.suite("bad", FAILS)
        self.suite("good", PASSES)
        code, out = self.run_suites("bad", "good")
        self.assertEqual(code, 1, out)
        self.assertEqual(self.named(out), ["bad"])
        self.assertIn("broken on purpose", out)
        self.assertRegex(out, r"(?m)^== suite good: ok")

    def test_a_suite_left_before_its_summary_is_named(self):
        self.suite("gone", LEAVES % "no font here")
        code, out = self.run_suites("gone")
        self.assertEqual(code, 1, out)
        self.assertEqual(self.named(out), ["gone"])
        self.assertIn("no font here", out)
        self.assertIn("without a test summary", out)

    def test_leaving_with_exit_0_is_a_failure_too(self):
        self.suite("gone", LEAVES % 0)
        code, out = self.run_suites("gone")
        self.assertEqual(code, 1, out)
        self.assertEqual(self.named(out), ["gone"])

    def test_a_suite_where_no_test_ran_is_named(self):
        self.suite("empty", "")
        code, out = self.run_suites("empty")
        self.assertEqual(code, 1, out)
        self.assertEqual(self.named(out), ["empty"])
        self.assertIn("no test ran", out)

    def test_a_suite_that_is_not_there_is_named(self):
        code, out = self.run_suites("nowhere")
        self.assertEqual(code, 1, out)
        self.assertEqual(self.named(out), ["nowhere"])

    def test_a_pattern_picks_the_files(self):
        self.suite("p", PASSES)
        with open(os.path.join(self.tmp, "p", "test_other.py"), "w") as f:
            f.write("raise RuntimeError('not picked')\n")
        code, out = self.run_suites("p:test_p*.py")
        self.assertEqual(code, 0, out)

    def test_at_most_jobs_suites_at_once_each_output_whole(self):
        marks = os.path.join(self.tmp, "marks")
        os.makedirs(marks)
        for name in "abcde":
            self.suite(name, OVERLAPS % (marks, marks))
        code, out = self.run_suites("--jobs", "2", *"abcde")
        self.assertEqual(code, 0, out)
        self.assertEqual(max(int(n) for n in re.findall(r"(?m)^seen (\d+)", out)), 2, out)
        blocks = re.findall(r"(?ms)^== suite (\w) \(.*?^== suite \1: ok", out)
        self.assertEqual(sorted(blocks), list("abcde"), out)
        for block in re.finditer(r"(?ms)^== suite (\w) \((.*?)^== suite \1: ok", out):
            self.assertEqual(set(re.findall(r"test_(\w)\.py", block.group(2))), {block.group(1)}, out)


class CheckScript(unittest.TestCase):
    """check.sh --tests-only in a tree of stand-ins: nothing it runs may fail without its name in the output."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        with open(os.path.join(ROOT, "check.sh"), encoding="utf-8") as f:
            self.script = f.read()
        shutil.copy(os.path.join(ROOT, "check.sh"), self.tmp)
        for path in ["tools/guard/licence.py", "build/sh-env.sh", *re.findall(r"tools/[\w/]+\.py", self.script)]:
            self.stub(path, "")
        with open(SUITES) as f:
            self.stub("tools/suites/suites.py", f.read())
        self.stub("ps1/fetch_font.py", "def fetch():\n    pass\n")

    def stub(self, path, source):
        os.makedirs(os.path.dirname(os.path.join(self.tmp, path)), exist_ok=True)
        with open(os.path.join(self.tmp, path), "w") as f:
            f.write(source)

    def check(self):
        env = dict(os.environ, RETRY_SLEEP="0")
        r = subprocess.run(["bash", os.path.join(self.tmp, "check.sh"), "--tests-only"], env=env, capture_output=True, text=True, timeout=300)
        return r.returncode, r.stdout + r.stderr

    def failed(self, out):
        return re.findall(r"(?m)^check: step failed(?: \(exit \d+\))?: (.+)$", out)

    def test_every_step_that_fails_without_a_word_is_named(self):
        for path in ("tools/guard/licence.py", "tools/readme_versions.py", "tools/release/release.py"):
            self.stub(path, "raise SystemExit(1)\n")
        code, out = self.check()
        self.assertEqual(code, 1, out)
        steps = "\n".join(self.failed(out))
        for name in ("tools/guard/licence.py", "tools/readme_versions.py", "release.py versions check", "unit test suite tools", "unit test suite ps1"):
            self.assertIn(name, steps, out)
        self.assertRegex(out, r"(?m)^check: FAILED")

    def test_the_font_download_is_tried_again(self):
        self.stub("ps1/fetch_font.py", textwrap.dedent("""
            import os
            def fetch():
                with open("tries", "a") as f:
                    f.write("x")
                if os.path.getsize("tries") < 3:
                    raise SystemExit("ps1 font: a bad reply")
        """))
        _, out = self.check()
        with open(os.path.join(self.tmp, "tries")) as f:
            self.assertEqual(f.read(), "xxx", out)
        self.assertNotIn("font", "\n".join(self.failed(out)), out)

    def test_a_font_that_never_arrives_is_named(self):
        self.stub("ps1/fetch_font.py", 'def fetch():\n    raise SystemExit("ps1 font: a bad reply")\n')
        code, out = self.check()
        self.assertEqual(code, 1, out)
        self.assertIn("ps1 font download", "\n".join(self.failed(out)), out)


if __name__ == "__main__":
    unittest.main()
