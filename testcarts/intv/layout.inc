; SPDX-License-Identifier: MPL-2.0
; The one place the test carts' addresses are written down. The carts include it; tools/intvcase reads the same `NAME equ <expression>` lines (numbers, `$hex`, names, + and -),
; so a move here is a move everywhere. Written from the public memory map only; no Executive content.
;
; Result block, in RAM the Executive does not own (FreeIntv keeps all of $0400-$0FFF as plain RAM; tools/emuboot probe.toml reads word 0 and word 1):
RES         equ $0500
R_STAGE     equ RES+0       ; 1 = the cart was entered, 2 = the call started, 3 = the cart finished its work (calltest: the call returned)
R_TICKS     equ RES+1       ; frames counted by the cart's interrupt hook
R_ID        equ RES+2       ; which cart: 1 calltest, 2 boot, 3 hook, 4 gromtest, 5 defhook, 6 ctl
R_FRAMES    equ RES+3       ; calltest: the case's frame count (echo)
R_AFTER     equ RES+4       ; calltest, after the call: R0..R5, the status word (gswd), the stack pointer: 8 words
R_AFTER_LEN equ 8
R_HOOK      equ RES+0x10    ; hook cart: see hook.s
R_STACK     equ RES+0x20    ; calltest: the 16 words at SP_BASE after the call
R_STACK_LEN equ 16
SNAP_A      equ $0600       ; boot/calltest snapshots: SP, R0..R5, status, then RAM $0100-$01EF and $0200-$035F
SNAP_B      equ $0900
SNAP_REGS   equ 8
SNAP_LOW    equ $0100       ; the 8-bit scratch RAM
SNAP_LOW_N  equ 240
SNAP_SYS    equ $0200       ; BACKTAB and the Executive's system RAM
SNAP_SYS_N  equ 352
SNAP_LEN    equ 600         ; SNAP_REGS + SNAP_LOW_N + SNAP_SYS_N
GROM_BASE   equ $3000       ; the graphics ROM, 2048 bytes
GROM_BUF    equ $0600       ; gromtest: the 2048 graphics-ROM bytes, one per word
SCRATCH     equ $0C00       ; free RAM a case may preset and a routine may write: $0C00-$0EFF
SCRATCH_LEN equ $0300
RNG_SEED    equ $035E       ; the random seed (public memory map): the one Executive cell a case may preset, so `random` is a function of its input
SP_BASE     equ $0F00       ; every cart's own stack; $0F00-$0FFF
;
; Cartridge ROM (Intellicart segments; every word is a 10-bit decle, so 16-bit values are stored low byte first, as two words):
HEADER      equ $5000
CODE        equ $5040
CODE_B      equ $5100       ; boot carts: the program start (the post-title code sits right after the title string, before it)
RETURNED    equ $5400       ; calltest: where a routine that returns through R5 lands, and the end of the stub
CASE        equ $5800       ; calltest: the case block, patched per case by tools/intvcase
CASE_KIND   equ CASE+0      ; 0 call, 1 jump, 2 call with RETURNED pushed on the stack first (the sound entries pop their return); the stub below carries the instruction under test
CASE_REGS   equ CASE+1      ; R0, R1, R2, R3, R4 as (low, high) pairs: 10 words (R5 is the link: a call overwrites it, a jump case gets RETURNED)
CASE_FLAGS  equ CASE+11     ; the status word's S Z O C already in bits 7..4
CASE_EI     equ CASE+12     ; 1 = interrupts enabled before the call, 0 = disabled
CASE_FRAMES equ CASE+13     ; frames the host runs after the call (information)
CASE_NPRE   equ CASE+14     ; the number of RAM presets (0..)
CASE_STREAM equ CASE+15     ; per preset: address (low, high), count (1..255), count words as (low, high) pairs
CASE_STREAM_LEN equ 200
STUB        equ $5900       ; `jsr r5, <address>` (or `j <address>`), then STUB_INLINE_LEN words of nop the inline data overwrite, then `j RETURNED`
STUB_INLINE equ STUB+3
STUB_INLINE_LEN equ 64
