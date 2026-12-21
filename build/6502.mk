# SPDX-License-Identifier: MPL-2.0
# 6502 family via cc65 (ca65 + ld65). Usage: make -f build/6502.mk NAME=<image> SRC=<main.s> CFG=<ld65.cfg> OUT=<dir> [DEFS="-D X=1"] [INC=<dir>]
# CPU defaults to 65C02 (Lynx); a plain NMOS 6502 target (a5200) passes CPU=6502 on the make line.
# ld65 writes the raw binary itself (the .cfg decides layout, size and fill), so there is no objcopy step. $(OUT)/$(NAME).lbl and .map are kept for tools.
# No timestamps: ca65 and ld65 embed none unless the source uses __DATE__ or .version-style macros (the repro check proves it).
export SOURCE_DATE_EPOCH ?= 0
export TZ = UTC
export LC_ALL = C
CA65 = $(PREFIX)ca65
LD65 = $(PREFIX)ld65
CPU ?= 65C02
ASFLAGS = --cpu $(CPU) $(DEFS) $(if $(INC),-I $(INC))
.PHONY: image
image: $(OUT)/$(NAME).bin
$(OUT)/$(NAME).o: $(SRC)
	$(CA65) $(ASFLAGS) -o $@ $<
$(OUT)/$(NAME).bin: $(OUT)/$(NAME).o $(CFG)
	$(LD65) -C $(CFG) -m $(OUT)/$(NAME).map -Ln $(OUT)/$(NAME).lbl -o $@ $<
