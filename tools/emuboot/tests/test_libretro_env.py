# SPDX-License-Identifier: MPL-2.0
import ctypes as C
import unittest

from emuboot import libretro


def _variables(*pairs):
    """The array a core hands to SET_VARIABLES: key and 'Description; default|other' pairs, ended by two nulls."""
    arr = (libretro._Var * (len(pairs) + 1))()
    for i, (key, value) in enumerate(pairs):
        arr[i].key, arr[i].value = key, value
    return arr


class Defaults(unittest.TestCase):
    def core(self, options, defaults):
        core = libretro.Core.__new__(libretro.Core)
        core.options, core.defaults = dict(options), defaults
        return core

    def announce(self, core, arr):
        self.assertTrue(core._env(libretro.ENV_SET_VARIABLES, C.cast(arr, C.c_void_p).value))

    def test_the_first_choice_answers_an_option_the_caller_did_not_set(self):
        core = self.core({"a_model": b"other"}, True)
        self.announce(core, _variables((b"a_model", b"Model; first|other"), (b"a_drive", b"Drive emulation; enabled|disabled"), (b"a_one", b"One; only")))
        self.assertEqual(core.options, {"a_model": b"other", "a_drive": b"enabled", "a_one": b"only"})

    def test_without_the_flag_only_the_callers_options_answer(self):
        core = self.core({"a_model": b"other"}, False)
        self.announce(core, _variables((b"a_drive", b"Drive emulation; enabled|disabled")))
        self.assertEqual(core.options, {"a_model": b"other"})

class Keyboard(unittest.TestCase):
    def core(self):
        core = libretro.Core.__new__(libretro.Core)
        core._keyboard = None
        return core

    def test_a_key_goes_to_the_callback_the_core_registered(self):
        seen = []
        callback = libretro._KEYBOARD(lambda down, code, char, mods: seen.append((down, code)))
        data = libretro._KeyboardCallback(callback)
        core = self.core()
        self.assertTrue(core._env(libretro.ENV_SET_KEYBOARD_CALLBACK, C.addressof(data)))
        core.key(97, True)
        core.key(97, False)
        self.assertEqual(seen, [(True, 97), (False, 97)])

    def test_a_core_without_a_keyboard_refuses_a_key(self):
        with self.assertRaises(libretro.EmuError):
            self.core().key(97, True)


if __name__ == "__main__":
    unittest.main()
