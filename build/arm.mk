# SPDX-License-Identifier: MPL-2.0
# arm: assembler and C flags. Usage: make -f build/arm.mk PREFIX=$(build/toolchains.sh arm) NAME=<image> SRC=<main.S> LDS=<script.ld> OUT=<dir> [DEFS="--defsym X=1"] [INC=<dir>]
include $(dir $(lastword $(MAKEFILE_LIST)))common.mk
ELFFMT = elf32-littlearm
ASFLAGS = -mcpu=arm7tdmi $(DEFS) $(if $(INC),-I $(INC))
CFLAGS += -mcpu=arm7tdmi
include $(dir $(lastword $(MAKEFILE_LIST)))image.mk
