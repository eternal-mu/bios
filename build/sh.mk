# SPDX-License-Identifier: MPL-2.0
# sh: assembler and C flags. Usage: make -f build/sh.mk PREFIX=$(build/toolchains.sh sh) NAME=<image> SRC=<main.S> LDS=<script.ld> OUT=<dir> [DEFS="--defsym X=1"] [INC=<dir>]
include $(dir $(lastword $(MAKEFILE_LIST)))common.mk
ELFFMT = elf32-sh
ASFLAGS = -big $(DEFS) $(if $(INC),-I $(INC))
CFLAGS += -m2 -mb
include $(dir $(lastword $(MAKEFILE_LIST)))image.mk
