# SPDX-License-Identifier: MPL-2.0
# MCS-48 (8048 family) via the Macroassembler AS. Usage: make -f build/8048.mk PREFIX=$(build/toolchains.sh 8048) NAME=<image> SRC=<main.a48> OUT=<dir> SIZE=<bytes> [FROM=<first address, default 0>] [DEFS="-D X=1"] [INC=<dir>]
# asl writes a relocatable .p; p2bin cuts the address range FROM..FROM+SIZE-1 into the raw image and fills the gaps with $FF (an erased ROM). The NoICE-format
# symbol file (`DEFINE <name> 0x<addr>` per label; romfix pin-check reads it, no ELF exists for this arch) is a by-product that asl writes next to SRC, so build from a temp copy of the sources.
# Case-sensitive labels (-U). No timestamps reach the image: asl's date and time symbols appear only in listings and map files, which this does not write.
export SOURCE_DATE_EPOCH ?= 0
export TZ = UTC
export LC_ALL = C
ASL = $(PREFIX)asl
P2BIN = $(PREFIX)p2bin
SIZE ?= 1024
FROM ?= 0
ASFLAGS = -cpu 8048 -q -U -g NoICE $(DEFS) $(if $(INC),-i $(INC))
.PHONY: image
image: $(OUT)/$(NAME).bin
$(OUT)/$(NAME).p: $(SRC)
	$(ASL) $(ASFLAGS) -o $@ $<
$(OUT)/$(NAME).bin: $(OUT)/$(NAME).p
	$(P2BIN) -q $< $@ -r $(FROM)-$$(( $(FROM) + $(SIZE) - 1 )) -l 0xFF
