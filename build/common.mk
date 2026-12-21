# SPDX-License-Identifier: MPL-2.0
# Shared deterministic flags. Include after setting PREFIX (from build/toolchains.sh <arch>).
export SOURCE_DATE_EPOCH ?= 0
export TZ = UTC
export LC_ALL = C
AS      = $(PREFIX)as
CC      = $(PREFIX)gcc
LD      = $(PREFIX)ld
OBJCOPY = $(PREFIX)objcopy
NM      = $(PREFIX)nm
# No timestamps, no build ids, no host paths in output; freestanding C.
CFLAGS  = -ffreestanding -fno-builtin -nostdlib -O2 -fno-ident -fdebug-prefix-map=$(CURDIR)=. -ffile-prefix-map=$(CURDIR)=.
LDFLAGS = --build-id=none -nostdlib
