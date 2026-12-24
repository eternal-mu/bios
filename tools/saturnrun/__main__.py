# SPDX-License-Identifier: MPL-2.0
"""`python3 tools/saturnrun`: the directory is runnable."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from saturnrun.saturnrun import main  # noqa: E402

sys.exit(main())
