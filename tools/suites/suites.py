#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
"""Runs unittest suites side by side, at most --jobs at once. Each suite's output is printed whole, under its own header, when it ends. A suite that does
not pass is named: a failing test, no test at all, or a process that left before unittest could report (a SystemExit in setUpClass or setUpModule ends the
whole run without a summary, with whatever exit code it was given, 0 included).

  suites.py [--jobs N] DIR[:PATTERN]...     `unittest discover -s DIR -p PATTERN` (default test_*.py); they start in the order given
"""
import argparse
import concurrent.futures
import re
import subprocess
import sys
import tempfile
import time

SUMMARY = re.compile(rb"(?m)^Ran (\d+) tests? in ")


def run_suite(spec):
    """(seconds, output, why it did not pass or None)"""
    directory, _, pattern = spec.partition(":")
    command = [sys.executable, "-W", "ignore::ResourceWarning", "-m", "unittest", "discover", "-s", directory, "-p", pattern or "test_*.py"]
    start = time.monotonic()
    with tempfile.TemporaryFile() as out:   # a file, not a pipe: a process a test leaves behind cannot keep the suite waiting
        code = subprocess.run(command, stdout=out, stderr=subprocess.STDOUT).returncode
        out.seek(0)
        output = out.read()
    ran = SUMMARY.findall(output)
    if ran and ran[-1] == b"0":
        why = "no test ran"
    elif code < 0:
        why = "killed by signal %d" % -code
    elif not ran:
        why = "ended without a test summary, exit %d" % code
    elif code:
        why = "exit %d" % code
    else:
        why = None
    return time.monotonic() - start, output, why


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("suites", nargs="+")
    args = parser.parse_args(argv)
    failed = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        running = {pool.submit(run_suite, spec): spec for spec in args.suites}
        for done in concurrent.futures.as_completed(running):
            name = running[done].partition(":")[0]
            seconds, output, why = done.result()
            print("== suite %s (%.0f s)" % (name, seconds), flush=True)
            sys.stdout.buffer.write(output if output.endswith(b"\n") or not output else output + b"\n")
            print("== suite %s: %s" % (name, "FAILED (%s)" % why if why else "ok"), flush=True)
            if why:
                failed[name] = why
    for name, why in failed.items():   # again at the end, where a long log is read first
        print("check: step failed: unit test suite %s (%s)" % (name, why), file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
