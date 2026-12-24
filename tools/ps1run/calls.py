# SPDX-License-Identifier: MPL-2.0
"""Every documented A0h, B0h and C0h entry (psx-spx, "BIOS Function Summary") and how the harness covers it.

how:  model      seeded inputs, the result judged against the documented behaviour
      returns    called with safe arguments; it must come back (and, where documented, return the value or leave the effect checked)
      events, threads, card, pads, cdfiles, exceptions   exercised by that suite
      halts      called; it must not come back
      not-called the harness does not call it; `why` says why"""
from __future__ import annotations

from typing import NamedTuple

HOW = ("model", "returns", "events", "threads", "card", "pads", "cdfiles", "exceptions", "halts", "not-called")


class Entry(NamedTuple):
    table: int
    number: int
    name: str
    how: str
    why: str = ""


HALTS = "halts by design"
NULL = "documented as a jump to address 0"
INSIDE = "only the kernel calls it, with its own structures"
NOFPU = "documented not to work: it needs a floating point unit"


def _rows(table, text):
    out = []
    for line in text.strip().splitlines():
        number, name, how, *why = line.split(None, 3)
        first, _, last = number.partition("-")
        for n in range(int(first, 16), int(last or first, 16) + 1):
            out.append(Entry(table, n, name, how, why[0] if why else ""))
    return out


A0 = """
00-05 file              cdfiles
06    exit halts  ends the program
07-09 isatty_getc_putc  cdfiles
0a    todigit           model
0b    atof halts  nofpu
0c    strtoul           model
0d    strtol            model
0e    abs               model
0f    labs              model
10    atoi              model
11    atol              model
12    atob              model
13-14 setjmp_longjmp    model
15    strcat            model
16    strncat           model
17    strcmp            model
18    strncmp           model
19    strcpy            model
1a    strncpy           model
1b    strlen            model
1c    index             model
1d    rindex            model
1e    strchr            model
1f    strrchr           model
20    strpbrk           model
21    strspn            model
22    strcspn           model
23    strtok            model
24    strstr            model
25    toupper           model
26    tolower           model
27    bcopy             model
28    bzero             model
29    bcmp              model
2a    memcpy            model
2b    memset            model
2c    memmove           model
2d    memcmp            model
2e    memchr            model
2f    rand              model
30    srand             model
31    qsort             model
32    strtod halts  nofpu
33    malloc            model
34    free              model
35    lsearch           model
36    bsearch           model
37    calloc            model
38    realloc           model
39    InitHeap          model
3a    _exit halts  ends the program
3b    getchar returns
3c    putchar           returns
3d    gets halts  waits for console input
3e    puts              returns
3f    printf            returns
40    SystemErrorUnresolvedException halts halts
41-42 LoadTest_Load     cdfiles
43    Exec              cdfiles
44    FlushCache        returns
45    init_vectors      returns
46-4a gpu_transfers     returns
4b    send_gpu_linked_list returns
4c    gpu_abort_dma     returns
4d    GetGPUStatus      returns
4e    gpu_sync          returns
4f-50 SystemError halts  halts
51    LoadExec cdfiles
52    GetSysSp          returns
53    SystemError halts  halts
54    _96_init          cdfiles
55    _bu_init          card
56    _96_remove        cdfiles
57-5a return0           returns
5b    dev_tty_init      not-called  inside
5c-5d dev_tty           returns
5e    dev_tty_ioctl     not-called  inside
5f-60 dev_cd            returns
61    dev_cd_close      not-called  inside
62-64 dev_cd            returns
65-6e dev_card          returns
6f    card_clear_error  card
70    _bu_init          card
71    _96_init          cdfiles
72    _96_remove        cdfiles
73-77 return0           returns
78    CdAsyncSeekL      cdfiles
79-7b return0           returns
7c    CdAsyncGetStatus  cdfiles
7d    return0           returns
7e    CdAsyncReadSector cdfiles
7f-80 return0           returns
81    CdAsyncSetMode    cdfiles
82-8f return0           returns
90-93 cd_irq_funcs      cdfiles
94    CdromGetInt5errCode returns
95    CdInitSubFunc     cdfiles
96    AddCDROMDevice    returns
97    AddMemCardDevice  returns
98    AddDuartTtyDevice cdfiles
99    add_nullcon_driver returns
9a-9b SystemError halts  halts
9c    SetConf           model
9d    GetConf           model
9e    SetCdromIrqAutoAbort returns
9f    SetMem            returns
a0    WarmBoot          returns
a1    SystemError halts  halts
a2-a3 cd_intr_queue     cdfiles
a4    CdGetLbn          cdfiles
a5    CdReadSector      cdfiles
a6    CdGetStatus       cdfiles
a7-aa card_callbacks    not-called  inside
ab    _card_info        card
ac    _card_load        card
ad    _card_auto        card
ae    card_callback     not-called  inside
af    card_write_test   card
b0-b1 return0           returns
b2    ioabort_raw       not-called  jumps through the kernel's abort buffer
b3    return0           returns
b4    GetSystemInfo     returns
"""

B0 = """
00-01 kernel_memory     model
02    init_timer        model
03    get_timer         model
04-05 timer_irq         model
06    restart_timer     model
07-0d events            events
0e-10 threads           threads
11    jump0 returns
12-16 pads              pads
17-19 exception_exit    exceptions
1a-1f SystemError halts  halts
20    UnDeliverEvent    events
21-23 SystemError halts  halts
24-29 jump0 returns
2a-2b SystemError halts  halts
2c-31 jump0 returns
32-37 file              cdfiles
38    exit halts  ends the program
39-3b isatty_getc_putc  cdfiles
3c    getchar returns
3d    putchar           returns
3e    gets halts  waits for console input
3f    puts              returns
40    chdir             cdfiles
41    format            card
42-43 firstfile_nextfile card
44-46 rename_erase_undelete card
47-48 AddDrv_DelDrv     cdfiles
49    PrintInstalledDevices returns
4a-50 card_low          card
51    Krom2RawAdd       returns
52    SystemError halts  halts
53    Krom2Offset       returns
54-55 get_errno_error   card
56    GetC0Table        returns
57    GetB0Table        returns
58    _card_chan        card
59    testdevice        returns
5a    SystemError halts  halts
5b    ChangeClearPAD    pads
5c-5d card_status_wait  card
"""

C0 = """
00    EnqueueTimerAndVblankIrqs returns
01    EnqueueSyscallHandler returns
02-03 SysEnqIntRP_SysDeqIntRP exceptions
04    get_free_EvCB_slot model
05    get_free_TCB_slot model
06    ExceptionHandler  not-called  inside
07    InstallExceptionHandlers returns
08-09 SysInit returns
0a    ChangeClearRCnt   model
0b    SystemError halts  halts
0c    InitDefInt        returns
0d    SetIrqAutoAck     returns
0e-11 return0           returns
12    InstallDevices    returns
13    FlushStdInOutPut  returns
14    return0           returns
15-18 tty_queue         not-called  inside
19    _ioabort returns
1a    set_card_find_mode card
1b    KernelRedirect    returns
1c    AdjustA0Table     returns
1d    get_card_find_mode card
"""

_WHY = {"nofpu": NOFPU, "halts": HALTS, "null": NULL, "inside": INSIDE}
ENTRIES = [e._replace(why=_WHY.get(e.why, e.why)) for t, text in ((0xa0, A0), (0xb0, B0), (0xc0, C0)) for e in _rows(t, text)]
