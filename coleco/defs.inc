/* SPDX-License-Identifier: MPL-2.0
 * reliaBIOS ColecoVision OS-7 replacement: ports, RAM map and the cartridge header (public documentation). */
	.equ VDP_DATA, 0xBE
	.equ VDP_CTRL, 0xBF
	.equ SND_PORT, 0xFF
	.equ STROBE_SEG1, 0x80		/* write: select segment 1 (arm and keypad) */
	.equ STROBE_SEG0, 0xC0		/* write: select segment 0 (fire and joystick) */
	.equ CTRL1_PORT, 0xFC
	.equ CTRL2_PORT, 0xFF

	.equ STACK, 0x73B9
	.equ SND_LIST, 0x7020		/* PTR_LST_OF_SND_ADDRS */
	.equ SND_CH0, 0x7022		/* PTR_TO_S_ON_0..3: noise, tones 1 to 3 */
	.equ SAVE_CTRL, 0x702A
	.equ PARAM_AREA, 0x73BA
	.equ TIMER_LENGTH, 0x73C0
	.equ TEST_SIG_NUM, 0x73C2
	.equ VDP_MODE_WORD, 0x73C3
	.equ VDP_STATUS_BYTE, 0x73C5
	.equ DEFER_WRITES, 0x73C6
	.equ MUX_SPRITES, 0x73C7
	.equ RAND_NUM, 0x73C8
	.equ BUFFER, 0x73D1
	.equ QUEUE_SIZE, 0x73CA
	.equ QUEUE_HEAD, 0x73CB
	.equ QUEUE_TAIL, 0x73CC
	.equ HEAD_ADDRESS, 0x73CD
	.equ TAIL_ADDRESS, 0x73CF
	.equ TIMER_TABLE_BASE, 0x73D3
	.equ NEXT_TIMER_DATA, 0x73D5
	.equ DBNCE_BUFF, 0x73D7
	.equ SPIN_SW0_CT, 0x73EB
	.equ SPIN_SW1_CT, 0x73EC
	.equ S0_C0, 0x73EE
	.equ S0_C1, 0x73EF
	.equ S1_C0, 0x73F0
	.equ S1_C1, 0x73F1
	.equ VRAM_ADDR_TABLE, 0x73F2	/* sprite names, sprite generators, pattern names, pattern generators, colours */
	.equ SAVED_COUNT, 0x73FE

	/* The cartridge header at $8000 */
	.equ CARTRIDGE, 0x8000
	.equ LOCAL_SPR_TABLE, 0x8002
	.equ SPRITE_ORDER, 0x8004
	.equ WORK_BUFFER, 0x8006
	.equ CONTROLLER_MAP, 0x8008
	.equ START_GAME, 0x800A
	.equ GAME_NAME, 0x8024

	/* Timer flags */
	.equ T_DONE, 0x80
	.equ T_REPEAT, 0x40
	.equ T_FREE, 0x20
	.equ T_EOT, 0x10
	.equ T_LONG, 0x08

	/* Boot-screen scratch: the top of the stack area, below the hand-off stack pointer (masked as leftovers) */
	.equ BOOT_VARS, 0x7380
