#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
"""Guard: the image's character set ($F800-$FBFF, the first 1 KiB) must equal the shared font's glyph table that gen_boot.charset() builds at build time.
Carts draw the graphic characters ($40-$5F) through CHBASE, so no table or code may sit in the set. Compares against our own font only.

  charset_check.py IMAGE      exit 0 equal, 1 with the first differing glyphs on stderr
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gen_boot  # noqa: E402


def differences(image):
    """Codes (0-127) of the glyphs whose 8 bytes differ from the shared font's table; [] when the set is whole."""
    if len(image) != 2048:
        return list(range(128))
    want = gen_boot.charset()
    return [c for c in range(128) if image[c * 8:c * 8 + 8] != want[c * 8:c * 8 + 8]]


def main(argv):
    if len(argv) != 2:
        print("usage: charset_check.py IMAGE", file=sys.stderr)
        return 2
    bad = differences(open(argv[1], "rb").read())
    if bad:
        print("charset: %d glyph(s) differ from the shared font: %s" % (len(bad), " ".join("$%02X" % c for c in bad[:8])), file=sys.stderr)
        return 1
    print("charset: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
