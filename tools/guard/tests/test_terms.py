# SPDX-License-Identifier: MPL-2.0
"""The term guard, on synthetic lists only: the real lists are private and never read here."""
import importlib.util
import io
import json
import os
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("terms_mod", os.path.join(HERE, "..", "terms.py"))
tg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tg)

LITERALS = {"titles": ["Zyxw Quest", "Plim", "Vo Ket"], "people": ["Qorvex"]}
HARD = "# synthetic\n\\bplonkward\\b\n"
ADVISORY = "# advisory\n\\bvexillum\\b\n"


class TermGuardTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.lists = os.path.join(self.tmp.name, "lists")
        os.mkdir(self.lists)
        for name, data in (("a-terms.json", json.dumps(LITERALS)), ("b-terms.txt", HARD), ("c-terms.txt", ADVISORY),
                           ("rules.txt", "\\bvexillum\\b\n"), ("other.json", json.dumps({"x": {"y": 1}}))):
            with open(os.path.join(self.lists, name), "w") as fh:
                fh.write(data)
        self.env = {"RELIABIOS_TERMS": self.lists}

    def run_guard(self, files, *args, env=None, config=None):
        root = tempfile.mkdtemp(dir=self.tmp.name)
        subprocess.run(["git", "init", "-q", root], check=True)
        if config:
            subprocess.run(["git", "-C", root, "config", "reliabios.terms", config], check=True)
        for p, data in files.items():
            full = os.path.join(root, p)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "wb") as fh:
                fh.write(data)
        subprocess.run(["git", "-C", root, "add", "-A"], check=True)
        err = io.StringIO()
        with mock.patch.dict(os.environ, self.env if env is None else env), redirect_stderr(err):
            if env is not None and "RELIABIOS_TERMS" not in env:
                os.environ.pop("RELIABIOS_TERMS", None)
            code = tg.main(["--root", root, *args])
        return code, err.getvalue()

    def assertHit(self, files, needle=None, *args):
        code, err = self.run_guard(files, *args)
        self.assertEqual(code, 1, (files, err))
        if needle:
            self.assertIn(needle, err)
        return err

    def assertClean(self, files, *args):
        code, err = self.run_guard(files, *args)
        self.assertEqual(code, 0, (files, err))

    def test_clean_tree_passes(self):
        self.assertClean({"a.s": b"; boot code\n"})

    def test_a_listed_name_fails_without_spelling_it(self):
        err = self.assertHit({"a.md": b"line one\nworks with zyxw quest\n"}, "a.md:2: titles term #1")
        self.assertNotIn("zyxw", err.lower())

    def test_rom_file_forms_of_a_listed_name_fail(self):
        for form in (b"Zyxw_Quest.a78", b"zyxw-quest", b"ZYXW.QUEST", b"ZyxwQuest.bin", b"Zyxw\n# Quest", b"Zyxw  Quest"):
            self.assertHit({"a.txt": b"x " + form + b" y\n"}, "titles term #1")

    def test_a_listed_name_inside_another_word_still_fails_in_its_exact_form(self):
        self.assertHit({"a.txt": b"aplimb\n"}, "titles term #2")

    def test_a_folded_form_needs_word_edges(self):
        self.assertClean({"a.txt": b"zyxw_questions zyxwquestion\n"})

    def test_a_personal_term_in_a_path_fails(self):
        self.assertHit({"qorvex/notes.txt": b"x\n"}, "path holds people term #1")

    def test_a_hard_regex_fails_and_the_advisory_one_only_with_the_flag(self):
        err = self.assertHit({"b.py": b"# a plonkward step\n"}, "b.py:1: b-terms term #1")
        self.assertNotIn("plonkward", err)
        self.assertClean({"c.txt": b"the vexillum\n"})
        self.assertHit({"c.txt": b"the vexillum\n"}, "c-terms term #1", "--method")

    def test_only_term_lists_are_read(self):
        self.assertClean({"c.txt": b"vexillum\n"})          # rules.txt is not a term list, other.json is not a list of strings

    def test_binary_checks_the_literal_lists_in_every_encoding(self):
        self.assertHit({"e.bin": b"\0\0QORVEX\0"}, "e.bin: binary holds people term #1")
        self.assertHit({"f.bin": b"\0\0" + "Qorvex".encode("utf-16-le") + b"\0"}, "people term #1")
        self.assertHit({"g.bin": b"\0\0" + "Qorvex".encode("utf-16-be") + b"\0"}, "people term #1")
        self.assertHit({"h.bin": b"\0\0OQVRXE\0"}, "people term #1")      # 16-bit byte-swapped, even offset
        self.assertHit({"i.bin": b"\0\0\0OQVRXE\0"}, "people term #1")    # and odd

    def test_builtin_patterns(self):
        # each sample is built in pieces so this file passes the guard itself
        for data in (b"see /ho" b"me/someone/x\n", b"host.example-tail.ts" b".net\n", b"at 192.16" b"8.1.20\n", b"a cart (US" b"A)\n",
                     b"Some Thing (" b"U) [" b"!].a78\n", b"Some Thing (" b"Proto).a78\n", b"Some Thing (" b"En,Fr,De)\n", b"ssh boxname.lo" b"cal\n"):
            self.assertHit({"f.txt": data}, None)
        self.assertClean({"g.sh": b"PATH=/home/linuxbrew/.linuxbrew/bin:~/.local/bin\n"})

    def test_the_bios_root_names_are_allowed(self):
        self.assertClean({"a.toml": b'root_name = "7800 BIOS (U).rom"\nother = "7800 BIOS (E).rom"\n'})
        self.assertClean({"b.py": b'roots = ["cv (E' b').rom"]\n', "c.md": b"| `aes.bin` (Eur" b"ope) x the same\nthe core asks for the (E" b") BIOS.\n"})
        self.assertHit({"d.md": b"load Zyx (Eur" b"ope).bin\n"}, "rom-set-tag")

    def test_no_named_lists_run_the_built_in_patterns_only(self):
        code, err = self.run_guard({"a.md": b"zyxw quest\n"}, env={})
        self.assertEqual(code, 0)
        self.assertIn("built-in patterns only", err)
        self.assertEqual(self.run_guard({"a.md": b"see /ho" b"me/someone/x\n"}, env={})[0], 1)
        self.assertEqual(self.run_guard({"a.md": b"x\n"}, "--require", env={})[0], 2)

    def test_a_named_directory_requires_its_lists(self):
        gone = os.path.join(self.tmp.name, "missing")
        self.assertEqual(self.run_guard({"a.md": b"x\n"}, env={"RELIABIOS_TERMS": gone})[0], 2)
        self.assertEqual(self.run_guard({"a.md": b"x\n"}, env={}, config=gone)[0], 2)

    def test_a_public_only_list_exempts_the_paths_a_drop_list_names(self):
        for name, data in (("d-terms.txt", "# public-only\n\\bglorp\\b\n"), ("x-drop-paths.txt", "private/\n")):
            with open(os.path.join(self.lists, name), "w") as fh:
                fh.write(data)
        self.assertClean({"private/a.md": b"a glorp\n"})
        self.assertHit({"public/a.md": b"a glorp\n"}, "d-terms term #1")

    def test_a_list_without_the_marker_binds_dropped_paths_too(self):
        with open(os.path.join(self.lists, "x-drop-paths.txt"), "w") as fh:
            fh.write("private/\n")
        self.assertHit({"private/a.md": b"a plonkward\n"}, "b-terms term #1")

    def test_git_config_names_the_lists(self):
        code, err = self.run_guard({"a.md": b"works with zyxw quest\n"}, env={}, config=self.lists)
        self.assertEqual(code, 1, err)
        self.assertIn("titles term #1", err)

    def test_binary_printable_runs_go_through_the_text_rules(self):
        for name, data in (("home.bin", b"\0\0/ho" b"me/someone/x\0"),
                           ("host.bin", b"\0\0box.example-tail.ts" b".net\0"),
                           ("under.bin", b"\0\0ZYXW_QUEST\0"),
                           ("spaces.bin", b"\0\0ZYXW  QUEST\0"),
                           ("swapped.bin", b"\0\0" + tg.swapped(b"ZYXW_QUEST")[0] + b"\0"),
                           ("hard.bin", b"\0\0a plonkward step\0")):
            self.assertHit({name: data}, name + ": binary text holds")
        self.assertHit({"wide.txt": ("see /ho" "me/someone/x\n").encode("utf-16")}, "wide.txt: binary text holds home-path")
        self.assertClean({"ok.bin": b"\0\0RELIABIOS PROBE\0\x01\x02abc\0"})

    def test_a_short_multi_word_name_fails_in_its_joined_forms(self):
        for form in (b"VoKet.a78", b"voket.bin", b"the VOKET cart", b"VoKet"):
            self.assertHit({"a.txt": b"x " + form + b" y\n"}, "titles term #3")
        self.assertHit({"roms/VoKet.a78": b"x\n"}, "path holds titles term #3")
        self.assertClean({"a.txt": b"invoket voketing\n"})

    def test_numbered_references_fail(self):
        # synthetic samples, each built in pieces so this file passes the guard itself
        for data in (b"; the flag (ite" b"m 7), not a key\n", b"the state of sec" b"tion 4.2.\n", b"(3.8.1 gi" b"ves 5; the route)\n",
                     b"do on it (6.2, ite" b"m 9 partial).\n", b"selected: Sec" b"tion 2.4 step 1\n", b"R1 = the low byte (ite" b"ms 12 and 13)\n",
                     b"as the ite" b"m 21) says\n", b"the loop does steps 2 to 9 o" b"f 41.6.\n", b"(the rest o" b"f 23.5)\n",
                     b"D4: the constants o" b"f 8.2 here\n"):
            self.assertHit({"f.s": data}, "numbered-ref")

    def test_numbers_that_are_not_references_pass(self):
        self.assertClean({"a.md": b"the animation (0.975 s), after hand-off (1.0.1), 23 of 24 (95.8%)\n",
                          "b.py": b"x = min(1.0, max(0.0, c))\nt = (0.85, 1.35, 0.95)\nf((1.5, y))\n",
                          "c.s": b".section .text\n; items are 4 words\n",
                          "d.s": b"; counter-clockwise in steps of 22.5 degrees, one of 3.5 frames, the mean of 0.25 and 0.5\n"})

    def test_the_licence_text_may_number_its_sections(self):
        self.assertClean({"LICENSE": b"under Sec" b"tion 3.1 of this licence\n", "notes.md": b"Source: (MPL-2.0 sec" b"tion 3.2)\n"})
        self.assertHit({"README.md": b"under Sec" b"tion 3.1 of this licence\n"}, "numbered-ref")

    def test_a_bad_list_is_an_error(self):
        with open(os.path.join(self.lists, "b-terms.txt"), "w") as fh:
            fh.write("(unclosed\n")
        self.assertEqual(self.run_guard({"a.md": b"x\n"})[0], 2)


    def test_three_part_section_number_refused(self):
        self.assertHit({"a.s": b"; pads the stage (23." b"17.2), as measured\n"}, "numbered-ref")
        self.assertClean({"a.md": b"after hand-off (1.0.1), scale(1.5), (0.975 s)\n"})

    MAIL = b"qorvy" + b"@mailhost.org"  # built in pieces so this file passes the guard

    def test_email_address_refused(self):
        self.assertHit({"a.md": b"mail qorvy.plint" + b"@mailhost.org for help\n"}, "a.md:1: email")

    def test_email_allowed_forms(self):
        self.assertClean({"a.md": b"x <someone" + b"@users.noreply.github.com>, x" + b"@example.com, logo" + b"@2x.png, a" + b"@3x.webp\n",
                          "branding/fonts/X-OFL.txt": b"Copyright (c) someone (" + self.MAIL + b")\n",
                          "branding/fonts/X.ttf": b"\0\1\0\0\0 font by " + self.MAIL + b"\0"})
        self.assertHit({"branding/x.ttf.md": self.MAIL + b"\n"}, "email")

    def test_other_org_repo_refused(self):
        org = "eter" "nal-mu"
        self.assertHit({"a.md": f"see github.com/{org}/plimrepo\n".encode()}, "org-repo")
        self.assertClean({"a.md": f"see github.com/{org}/bios and {org}/reliaBIOS\n".encode()})


if __name__ == "__main__":
    unittest.main()
