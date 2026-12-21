#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
"""Serves branding/ on a free localhost port and runs check_page.cjs against branding/jingles/index.html (MPL-2.0).
  PWC=<playwright-core dir> python3 branding/jingles/src/check_page.py"""
import functools, http.server, os, subprocess, sys, threading

HERE = os.path.dirname(os.path.abspath(__file__))
BRANDING = os.path.normpath(os.path.join(HERE, "..", ".."))


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def main():
    if not os.environ.get("PWC"):
        raise SystemExit("set PWC to a playwright-core directory")
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=BRANDING))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{srv.server_address[1]}/jingles/index.html"
        return subprocess.run(["node", os.path.join(HERE, "check_page.cjs"), url]).returncode
    finally:
        srv.shutdown()


if __name__ == "__main__":
    sys.exit(main())
