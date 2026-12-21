# SPDX-License-Identifier: MPL-2.0
# mipsel: assembler and C flags. Usage: make -f build/mipsel.mk PREFIX=$(build/toolchains.sh mipsel) NAME=<image> SRC=<main.S> LDS=<script.ld> OUT=<dir> [DEFS="--defsym X=1"] [INC=<dir>]
include $(dir $(lastword $(MAKEFILE_LIST)))common.mk
ELFFMT = elf32-tradlittlemips
ASFLAGS = -EL -march=mips1 -mabi=32 $(DEFS) $(if $(INC),-I $(INC))
CFLAGS += -march=mips1 -mabi=32 -EL
include $(dir $(lastword $(MAKEFILE_LIST)))image.mk
