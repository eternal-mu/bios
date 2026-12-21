# SPDX-License-Identifier: MPL-2.0
# z80 (GNU binutils z80-unknown-coff or z80-elf): assembler flags. Usage: make -f build/z80.mk PREFIX=$(build/toolchains.sh z80) NAME=<image> SRC=<main.S> LDS=<script.ld> OUT=<dir> [DEFS="--defsym X=1"] [INC=<dir>]
# The COFF target limits section names to 8 characters (use .vect, .ctab, not .calltable). Its ld has no --build-id, so LDFLAGS is overridden.
# Gaps between linker-script sections come out as $00 (a NOP slide on a Z80).
include $(dir $(lastword $(MAKEFILE_LIST)))common.mk
ELFFMT ?= coff-z80
ASFLAGS = -march=z80 $(DEFS) $(if $(INC),-I $(INC))
LDFLAGS = -nostdlib
include $(dir $(lastword $(MAKEFILE_LIST)))image.mk
