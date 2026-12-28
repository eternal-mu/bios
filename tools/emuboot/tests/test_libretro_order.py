# SPDX-License-Identifier: MPL-2.0
import unittest
from unittest import mock

from emuboot import libretro


class _Fn:
    def __init__(self, log, name):
        self.log, self.name = log, name

    def __call__(self, *args):
        self.log.append(self.name)
        return 0


class _Lib:
    def __init__(self):
        self.log = []

    def __getattr__(self, name):
        fn = _Fn(self.log, name)
        setattr(self, name, fn)
        return fn


def order(**kw):
    lib = _Lib()
    with mock.patch.object(libretro.C, "CDLL", return_value=lib), mock.patch.object(libretro.os.path, "isfile", return_value=True):
        libretro.Core("core.so", "/nowhere", **kw)
    return lib.log


class StartOrderTest(unittest.TestCase):
    def test_the_default_sets_every_callback_before_the_core_starts(self):
        self.assertEqual(order()[-1], "retro_init")

    def test_a_core_that_builds_its_video_sink_at_start_gets_the_callbacks_after(self):
        log = order(init_first=True)
        self.assertEqual(log[:2], ["retro_set_environment", "retro_init"])
        self.assertIn("retro_set_video_refresh", log[2:])
