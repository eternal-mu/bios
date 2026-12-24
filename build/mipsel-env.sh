# SPDX-License-Identifier: MPL-2.0
# Source this after build/toolchains.sh mipsel: a user-level extract of the mipsel binutils and gcc (~/.cache/reliabios/toolchains/mipsel, no root) needs its own library directory on LD_LIBRARY_PATH. A system install needs nothing.
tc="$HOME/.cache/reliabios/toolchains/mipsel/usr/lib/x86_64-linux-gnu"
[ -d "$tc" ] && export LD_LIBRARY_PATH="$tc${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
unset tc
