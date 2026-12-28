/* SPDX-License-Identifier: MPL-2.0
 * The boot jingle on MVS. The sound CPU runs the board's own program (sm1) while the eye-catcher is up, and that program plays it on one command
 * ($07, sm1/sm1.S) and then returns to what it was doing. Nothing else changes: no reply, and the sound CPU is still reset at the launch. It is sent for
 * the eye-catcher of a start-up, not for the attract cycle's (BIOS_SYSRET_STATUS 1). AES has no sm1, so no sound.
 */
.ifdef MVS
/* Clobbers d0. */
jingle_cue:
	move.l	jingle_on(%pc),%d0
	beq.s	1f                         /* the switch a check turns off (zero; tools/emuboot/runner.py): the boot is the same without it */
	cmp.b	#1,BIOS_SYSRET_STATUS
	beq.s	1f
	move.b	#7,REG_SOUND
1:	rts
	.balign 4
jingle_on:
	.long	0x4A4E474C
.endif
