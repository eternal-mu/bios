; SPDX-License-Identifier: MPL-2.0
; The licence-screen bypass every test disk uses: a boot file loaded to PPUCTRL enables NMIs while the BIOS is still loading,
; selector $C0 sends the first NMI to `bypass`, which puts the cart's NMI handler in NMI 3's vector, sets the reset flag and type and re-enters the BIOS reset.
; The program must define `nmi`, `irq`, `reset` and `nmi_other` (or, with NMI12 set, `nmi1` and `nmi2`). Include this last.
        .segment "CODE"
bypass: lda #$00
        sta PPUCTRL
        lda #<nmi
        sta $DFFA
        lda #>nmi
        sta $DFFB
        lda #$35
        sta $0102
        lda #$AC
        sta $0103
        jmp ($FFFC)

        .segment "VECTORS"
        .ifdef NMI12
        .addr nmi1, nmi2, bypass, reset, irq        ; the vectors disk watches NMI 1 and NMI 2 too
        .else
        .addr nmi_other, nmi_other, bypass, reset, irq
        .endif

        .segment "NMIEN"
        .byte $80
