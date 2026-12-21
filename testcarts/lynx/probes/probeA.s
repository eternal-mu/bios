; SPDX-License-Identifier: MPL-2.0
; Probe A, spin: the whole plaintext is JMP $0200. Whatever the boot ROM leaves at hand-off is still there afterwards.
        .setcpu "65C02"
spin:   jmp spin
