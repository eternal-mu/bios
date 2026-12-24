# SPDX-License-Identifier: MPL-2.0
# Source this after build/toolchains.sh sh: a user-level extract of the SH binutils and gcc (~/.cache/reliabios/toolchains/sh, no root) needs its own library directory on LD_LIBRARY_PATH. A system install needs nothing.
tc="$HOME/.cache/reliabios/toolchains/sh/usr/lib/x86_64-linux-gnu"
[ -d "$tc" ] && export LD_LIBRARY_PATH="$tc${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
unset tc
