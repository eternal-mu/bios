# SPDX-License-Identifier: MPL-2.0
# sh: assembler and C flags for the SH-2 (Sega Saturn), big-endian. Usage: make -f build/sh.mk PREFIX=$(build/toolchains.sh sh) NAME=<image> SRC=<main.S> LDS=<script.ld> OUT=<dir> [DEFS="--defsym X=1"] [INC=<dir>]
# The distro's SH binutils only know the little-endian ELF emulation, so the big-endian output format is forced (as testcarts/saturn/build.sh does). Source build/sh-env.sh first for a user-level toolchain.
include $(dir $(lastword $(MAKEFILE_LIST)))common.mk
ELFFMT = elf32-shbig-linux
ASFLAGS = -big -isa=sh2 $(DEFS) $(if $(INC),-I $(INC))
LDFLAGS += -m shlelf_linux -z noexecstack
CFLAGS += -m2 -mb
include $(dir $(lastword $(MAKEFILE_LIST)))image.mk
