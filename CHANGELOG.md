# Changelog

All notable changes to reliaBIOS are recorded here. Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow [SemVer](https://semver.org/).

## [Unreleased]

### lynx 1.0.2
- Games now start on more emulators

### saturn 1.1.0
- Homebrew discs a console starts are no longer refused

### intv 0.5.0
- Game card pictures now load; the startup picture stays still

### intv 0.4.0
- Programs go on after sounds and controller handlers

### coleco 1.0.8
- The startup now plays the reliaBIOS jingle

### neogeo 1.0.14
- The startup now plays the reliaBIOS jingle

### saturn 1.0.4
- The startup now plays the reliaBIOS jingle

### ps1 1.1.2
- The startup now plays the reliaBIOS jingle

### fds 0.4.7
- Startup jingle now hands off to the disk exactly on time

### a7800 0.1.8
- The startup now plays the reliaBIOS jingle

### fds 0.4.6
- The startup now plays the reliaBIOS jingle

### intv 0.3.0
- Many more program calls answered; input is safe by default

### neogeo 1.0.13
- Startup screen has the modern look: rounded bars, gradient, glow

### saturn 1.0.3
- Startup screen has the modern look: rounded bars, gradient, glow

### ps1 1.1.1
- Startup screen has the modern look: rounded bars, gradient, glow

### coleco 1.0.7
- Title screen shows the whole reliaBIOS name, not a fragment

### a5200 1.0.7
- Boot screen shows the whole name again, without stray characters

### fds 0.4.5
- Files aimed at mirrored low memory no longer crash the game

### fds 0.4.4
- An unusual memory fill no longer hangs the game

### fds 0.4.3
- Disk calls now stop the drive motor correctly

### fds 0.4.2
- A failed save now leaves programs in the correct state

### fds 0.4.1
- Resetting during the boot picture now restarts the boot properly

### fds 0.4.0
- Programs jumping into the text routine no longer get garbage

### fds 0.3.0
- Programs with their own disk load loop now work

### fds 0.2.0
- Disk calls leave stack page parameters alone; no more damaged disks

### intv 0.2.1
- Multiplying now sets the carry flag right

### intv 0.2.0
- Collision handlers that objects list now run when they touch

### intv 0.1.19
- Tunes and sound streams now play their notes at the right pitch

### intv 0.1.18
- Objects at screen edges now behave correctly

### fds 0.1.43
- MemFill with reversed pages follows the ordered cycle rule

### fds 0.1.42
- A disk call takes the motor off before its last write

### fds 0.1.41
- A full VRAM buffer now leaves the correct Y and cycles

### fds 0.1.40
- Disk calls end with the drive control value programs can read

### fds 0.1.39
- Stack level byte is right after every disk call

### fds 0.1.38
- Written blocks end in read mode with the correct write timing

### fds 0.1.37
- Every disk pass gets a second try with full motor start

### fds 0.1.36
- Disk system saves verify without an extra motor restart

### fds 0.1.35
- Disk calls start and return quickly enough for programs

### fds 0.1.34
- Disk system saving works again: no stray byte before written blocks

### fds 0.1.33
- Disk system calls leave the correct saved stack pointer again

### fds 0.1.32
- Disk system writes raise the write gate on time

### fds 0.1.31
- Disk system tile readback writes and returns the correct bytes

### fds 0.1.30
- Disk system helper routines return and take the correct flags and cycles

### fds 0.1.29
- Disk system calls leave game memory as they found it

### fds 0.1.28
- Disk system calls restart the motor between passes and retries

### fds 0.1.27
- Disk system object upload returns and takes the correct cycles

### fds 0.1.26
- Disk system fill and string preparation routines take the correct cycles

### fds 0.1.25
- Disk system VRAM buffer and structure writes take the correct cycles

### fds 0.1.24
- Disk system calls leave the drive control shadow correct

### intv 0.1.17
- Intellivision second object handler, number printing and multiplying fixed

### fds 0.1.23
- Disk system skipped disk ID bytes take the correct number of cycles

### fds 0.1.22
- Disk system waits longer before a block that follows a written one

### fds 0.1.21
- Disk system VRAM and memory helpers take the correct number of cycles

### fds 0.1.20
- Disk system VRAM string preparation takes the correct number of cycles

### fds 0.1.19
- Disk system tile loading takes the correct number of cycles

### fds 0.1.18
- Disk routines leave a game's zero page above $0E alone

### fds 0.1.17
- Disk writes wait for the byte-transfer bit

### intv 0.1.14
- Intellivision divide hands back the divisor without its sign

### intv 0.1.15
- Intellivision fill-and-print hands back the right colour word and flags

### intv 0.1.16
- Intellivision number printing shows the digits of -32768

### ps1 1.1.0
- PlayStation boot and no-disc screens now show on European machines

### ps1 1.0.0
- PlayStation BIOS released: ready for everyday use

### saturn 1.0.2
- Second Start no longer waits on a flag that never comes

### saturn 1.0.1
- Reset button restores 320 dots and stops leftover DMA

### saturn 1.0.0
- First Saturn BIOS: starts discs, keeps saves, plays audio CDs

### a5200 1.0.6
- Programs that read presets, glyphs and reset tail now run

### coleco 1.0.6
- Busy-wait delay entries answer at the addresses games call

### coleco 1.0.5
- Routines answer at the entry addresses games call directly

### lynx 1.0.1
- Hand-off timing, RAM and zero page changes

### odyssey2 1.0.1
- More carts reach the hand-off; key scan keeps the sound pointer
- Hand-off 312 cycles after the key, start-up costs fixed
- Sound registers and early iram bytes at hand-off set

### coleco 1.0.3
- Hand-off stack words set after the title

### coleco 1.0.4
- Title segments counted to the slash, through zero bytes

### coleco 1.0.2
- Boot screen holds 770 frames, fixed length

### coleco 1.0.1
- Hand-off state and call timing changes

### a5200 1.0.5
- Hand-off display list flags set

### a5200 1.0.4
- Character set stays the whole shared font

### a5200 1.0.3
- Hand-off display list reshaped

### a5200 1.0.2
- Hand-off lands on a fixed cycle in the scanline

### a5200 1.0.1
- Interrupt timing, title RAM and default display interrupt set

### coleco 1.0.0
- First release; every call and mobile object implemented

### fds 0.1.16
- Tileset loader cost per tile fixed

### fds 0.1.15
- Window starts with a zero byte; reset entry moved up one byte

### fds 0.1.14
- Skipped Disk ID byte padding fixed for any-byte disks

### fds 0.1.12
- Tileset loader keeps all of A in $04

### fds 0.1.11
- Soft reset timing fixed

### fds 0.1.10
- Object uploader returns fixed registers

### fds 0.1.9
- Tileset loader returns fixed registers and leaves $05-$06 alone

### fds 0.1.8
- Title paced by vertical blank, 25-frame hold, hand-off on a fixed frame

### fds 0.1.7
- Header block ends two cycles later

### fds 0.1.6
- Header read cadence, counter-driven 319-frame hold after the load

### fds 0.1.5
- Hand-off phase after the last frame, MemFill and Delay131 flags

### fds 0.1.4
- Hand-off after 321 frames, inline IRQ dispatcher, drive tail fixes

### fds 0.1.3
- Drive tail and entries at the documented addresses, hand-off mirrors

### fds 0.1.2
- Fill and object helpers, interrupt order and reset flag fixed

### intv 0.1.13
- Fill-and-print cells keep bit 15 clear, hand-off timing changes

### intv 0.1.12
- Graphics RAM solid at boot, process table copied after the press

### intv 0.1.11
- Collision masks, handler offsets and costs, square root range, shorter title

### intv 0.1.10
- Square root entry, flat object cost, idle scan cost, earlier hand-off

### intv 0.1.9
- Hook rule, cycles on fill, push and box test, fill-and-print entry

### intv 0.1.8
- Cycle pads on push and one object entry; smaller sound code

### intv 0.1.7
- Box test fixed; controller decode and boot stream smaller

### intv 0.1.6
- Signed distance, push, noise and copy results fixed

### intv 0.1.5
- Bit helpers, register contracts kept, random keeps R3 and R4

### intv 0.1.4
- Whistle and cheer sweeps, record clear, counter set, stream pointer

### intv 0.1.3
- Hand-off takes no interrupt, process counter restart, colour-stack fill

### intv 0.1.2
- Program start flags clear, fixed cycle costs, process counter suspend and resume

### intv 0.1.1
- Fixed routine cycle costs, pad return points, hand-off registers, whistle, cheer tail

### fds 0.1.1
- Insert-disk and error screens, timed writes, helper routines

### intv 0.1.0
- Unclipped title, hand-off entries, pad press latch, cheer steps, unpinned entries

### fds 0.1.0
- Open Famicom Disk System BIOS, boot animation and disk routines

### Added
- Plan for the Famicom Disk System BIOS, with test disk tooling
- Disk System timing and response fixes
- Plan and scaffolding for an Intellivision BIOS

### neogeo 1.0.12
- Cart header check reads a checksum

### neogeo 1.0.11
- Entry registers, cart check and retry pacing fixed

### neogeo 1.0.10
- First MVS game entry sees a fixed input byte

### neogeo 1.0.9
- Coin-pulse call lengths, counter-driven timers, AES start tail, abort status

### neogeo 1.0.8
- FIX_CLEAR write order, per-record MESS_OUT lengths, one-call title abort

### neogeo 1.0.7
- Timer tick in the coin call, title abort waits for the blank

### neogeo 1.0.6
- Short calls by countdown at entry, MESS_OUT per command, CREDIT_CHECK codes

### neogeo 1.0.5
- CREDIT_CHECK by case, SYSTEM_INT1 at its specified length, SCB1 attribute fill

### neogeo 1.0.4
- SYSTEM_IO, CARD, READ_CALENDAR and CREDIT_CHECK lengths follow one rule

### neogeo 1.0.3
- Hand-off at a fixed scanline, stack-free calls, SCB1 fill, call lengths

### neogeo 1.0.2
- Start spends one or two credits, title blank, faster MESS_OUT

### neogeo 1.0.1
- Card bus data, Start by user mode, eye-catcher after request 0
- Start spends the credit, palette zero at hand-off, title blank

### a7800 0.1.7
- PAL jump at $C610 for carts calling into the window

### a7800 0.1.6
- PAL carry from vector compare, RAM routine fixed

### a7800 0.1.5
- 2600 start routine with our own fixed hand-off timing

### a7800 0.1.4
- PAL pad fills, three-edge wait, control write timed for ProSystem

### a7800 0.1.3
- PAL hand-off timing and empty-slot behavior changes

### a7800 0.1.2
- 2600 start keeps the BIOS hidden; PAL hand-off timing changes

### a7800 0.1.1
- NTSC hand-off timing changes; 2600 start steadier

## [0.2.0] - 2026-12-11

### neogeo 1.0.0
- Full drop-in set: 68000 BIOS, Z80 BIOS, zoom table, fix layer

### lynx 1.0.0
- First release

### a5200 1.0.0
- First release

### odyssey2 1.0.0
- First release

### coleco 0.2.0
- Early preview, unstable zip only

### Changed
- Two zips: stable and unstable
- License now MPL-2.0
- New boot jingle and kerned wordmark

## [0.1.0] - 2026-12-10

### Added
- Open Neo Geo BIOS, 68000 side, eight images
- Build kit and tools
- Tagged releases with checksums
