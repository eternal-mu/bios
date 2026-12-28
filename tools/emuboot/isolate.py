# SPDX-License-Identifier: MPL-2.0
"""Run a function in a forked child: a libretro core keeps global state and can crash, so each session is its own process."""
from __future__ import annotations

import os
import pickle
from typing import Callable, Type


def isolated(fn: Callable[[], object], tmp: str, error: Type[Exception] = RuntimeError) -> object:
    """fn()'s return value, sent back pickled through `tmp`. A child that raises or dies (a core crash) raises `error` here with how."""
    out = os.path.join(tmp, "result.pickle")
    for p in (out, out + ".err"):
        if os.path.exists(p):
            os.remove(p)
    pid = os.fork()
    if pid == 0:                                    # child: never return into the caller's stack
        code = 70
        try:
            res = fn()
            with open(out, "wb") as f:
                pickle.dump(res, f)
            code = 0
        except BaseException as e:                  # report the failure to the parent rather than dying silently
            try:
                with open(out + ".err", "w") as f:
                    f.write("%s: %s" % (type(e).__name__, e))
            except OSError:
                pass
        finally:
            os._exit(code)
    _, status = os.waitpid(pid, 0)
    if os.WIFEXITED(status) and os.WEXITSTATUS(status) == 0:
        with open(out, "rb") as f:
            return pickle.load(f)
    if os.path.exists(out + ".err"):
        with open(out + ".err") as f:
            raise error(f.read())
    raise error("the emulator process died (%s)" % (("signal %d" % os.WTERMSIG(status)) if os.WIFSIGNALED(status) else "exit %d" % os.WEXITSTATUS(status)))
