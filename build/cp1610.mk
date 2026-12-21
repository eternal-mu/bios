# SPDX-License-Identifier: MPL-2.0
# CP1610 (the Intellivision CPU, 16-bit words addressed by word) via the Macroassembler AS, the same asl and p2bin as build/8048.mk (one pinned build, build/install-asl.sh).
# Usage: make -f build/cp1610.mk PREFIX=$(build/toolchains.sh cp1610) NAME=<image> SRC=<main.s> OUT=<dir> FROM=<first word address> WORDS=<count> [FILL=<byte>] [DEFS="-D X=1"] [INC=<dir>]
# asl writes a relocatable .p; p2bin cuts the word range FROM..FROM+WORDS-1 into a raw image of WORDS x 2 bytes, each word big-endian (the byte order of an Executive .bin) and fills gaps
# with FILL (default $00: an all-zero word is HLT, so a stray jump into a gap stops the CPU in the emulator). The NoICE-format symbol file (`DEFINE <name> 0x<word address>`; romfix pin-check reads it, no ELF
# exists for this arch) is a by-product asl writes next to SRC, so build from a temp copy of the sources.
# -relaxed turns on the Intel-style `$` hex numbers and no `#` before an immediate (`mvii $1234,r0`, the form as1600 documents: `mvii #$1234,r0` is an error in asl).
# asl's CP-1600 target silently drops a string or character constant in `word` (no error, no bytes): emit text as numbers (a generator script does it).
# Case-sensitive labels (-U). No timestamps reach the image: asl's date and time symbols appear only in listings, which this does not write.
export SOURCE_DATE_EPOCH ?= 0
export TZ = UTC
export LC_ALL = C
ASL = $(PREFIX)asl
P2BIN = $(PREFIX)p2bin
FROM ?= 0x1000
WORDS ?= 4096
FILL ?= 0x00
ASFLAGS = -cpu CP-1600 -relaxed -q -U -g NoICE $(DEFS) $(if $(INC),-i $(INC))
.PHONY: image
image: $(OUT)/$(NAME).bin
$(OUT)/$(NAME).p: $(SRC)
	$(ASL) $(ASFLAGS) -o $@ $<
$(OUT)/$(NAME).bin: $(OUT)/$(NAME).p
	$(P2BIN) -q $< $@ -r $(FROM)-$$(( $(FROM) + $(WORDS) - 1 )) -l $(FILL)
