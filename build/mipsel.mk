# SPDX-License-Identifier: MPL-2.0
# mipsel: C and assembler flags, and one image from several sources.
# Usage: make -C <bios dir> -f ../build/mipsel.mk PREFIX=$(build/toolchains.sh mipsel) NAME=<image> SRCS="a.c b.s" LDS=<script.ld> OUT=<dir> [INC="dir .."] [DEFS="-DX=1"]
# SRCS are relative to the BIOS dir, so no host path reaches the image. $(OUT)/$(NAME).elf is kept for pin-check, $(OUT)/$(NAME).bin is the raw image.
include $(dir $(lastword $(MAKEFILE_LIST)))common.mk
ELFFMT = elf32-tradlittlemips
ARCHFLAGS = -march=mips1 -mabi=32 -mfp32 -EL -fno-pic -mno-shared -mno-abicalls -mno-llsc -fno-stack-protector
# Only the compiler's own freestanding headers, never a C library's.
CFLAGS := $(filter-out -O2,$(CFLAGS)) $(ARCHFLAGS) -nostdinc -isystem $(shell $(CC) -print-file-name=include) -Os -mno-gpopt -ffunction-sections -fdata-sections -fomit-frame-pointer -fno-strict-aliasing -Wno-attributes \
          $(DEFS) $(addprefix -I,$(INC))
OBJS = $(SRCS:%=$(OUT)/obj/%.o)

.PHONY: image
image: $(OUT)/$(NAME).bin
$(OUT)/obj/%.c.o: %.c
	@mkdir -p $(dir $@)
	$(CC) $(CFLAGS) -c -o $@ $<
$(OUT)/obj/%.s.o: %.s
	@mkdir -p $(dir $@)
	$(CC) $(ARCHFLAGS) $(addprefix -I,$(INC)) -c -o $@ $<
$(OUT)/$(NAME).elf: $(OBJS) $(LDS)
	$(CC) $(ARCHFLAGS) -nostdlib -static -Wl,--gc-sections,--build-id=none,--oformat=$(ELFFMT) $(LDFLAGS_EXTRA) -T $(LDS) -o $@ $(OBJS)
$(OUT)/$(NAME).bin: $(OUT)/$(NAME).elf
	$(OBJCOPY) -O binary $< $@
