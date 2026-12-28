; SPDX-License-Identifier: MPL-2.0
; The open Famicom Disk System BIOS (8192 bytes at $E000-$FFFF), written from public documentation only.
; Layout: fds.cfg puts one segment at every pinned address (pins.toml); bodies that do not fit their slot sit in HIGH behind a JMP. Parts:
;   core.s     reset, hand-off, delays, rendering switches, interrupt entries
;   helpers.s  VRAM, OAM, pads, keyboard, random, counters, fills, tileset
;   disk.s     the drive engine and the disk calls
;   loop.s     the entries of a program's own disk code
;   boot.s     the boot animation and the prompts (tables from boot_data.inc, generated at build time)
        .setcpu "6502"
        .include "regs.inc"
        .include "core.s"
        .include "helpers.s"
        .include "disk.s"
        .include "boot.s"
        .include "gaps.s"
        .include "loop.s"
        .include "jingle.s"

        .segment "VECTORS"
        .addr NMIEntry, Reset, IrqEntry
