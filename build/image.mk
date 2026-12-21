# SPDX-License-Identifier: MPL-2.0
# One image: SRC -> $(OUT)/$(NAME).o -> $(OUT)/$(NAME).elf (kept for pin-check and nm) -> $(OUT)/$(NAME).bin.
# The linker script decides layout and size; the .elf output format is forced so symbols survive.
# ELFFMT is set per arch fragment.
ELFFMT ?= $(error set ELFFMT, e.g. elf32-m68k)
.PHONY: image
image: $(OUT)/$(NAME).bin
$(OUT)/$(NAME).o: $(SRC)
	$(AS) $(ASFLAGS) -o $@ $<
$(OUT)/$(NAME).elf: $(OUT)/$(NAME).o $(LDS)
	$(LD) $(LDFLAGS) -T $(LDS) --oformat $(ELFFMT) -o $@ $<
$(OUT)/$(NAME).bin: $(OUT)/$(NAME).elf
	$(OBJCOPY) -O binary $< $@
