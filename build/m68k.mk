# SPDX-License-Identifier: MPL-2.0
# m68k: assembler and C flags. Usage: make -f build/m68k.mk PREFIX=$(build/toolchains.sh m68k) NAME=<image> SRC=<main.S> LDS=<script.ld> OUT=<dir> [DEFS="--defsym X=1"] [INC=<dir>]
include $(dir $(lastword $(MAKEFILE_LIST)))common.mk
ELFFMT = elf32-m68k
ASFLAGS = -m68000 --register-prefix-optional $(DEFS) $(if $(INC),-I $(INC))
CFLAGS += -m68000
include $(dir $(lastword $(MAKEFILE_LIST)))image.mk
