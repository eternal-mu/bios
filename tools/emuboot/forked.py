# SPDX-License-Identifier: MPL-2.0
"""Run one emulator session in a forked child: a libretro core keeps global state, and a core that crashes must not take the runner with it."""
from __future__ import annotations

import os
import pickle
from typing import Callable


class HostError(Exception):
    pass


def isolated(fn: Callable[[], object], tmp: str) -> object:
    """Run fn() in a forked child; its return value comes back pickled. A child that dies (a core crash) raises HostError with how."""
    out = os.path.join(tmp, "result.pickle")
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
            raise HostError(f.read())
    raise HostError("the emulator process died (%s)" % (("signal %d" % os.WTERMSIG(status)) if os.WIFSIGNALED(status) else "exit %d" % os.WEXITSTATUS(status)))
