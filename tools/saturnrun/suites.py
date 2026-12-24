# SPDX-License-Identifier: MPL-2.0
"""The Saturn runs and judgements: boot a BIOS with the test disc (and without a disc), read the result block, judge it alone
(`self_test`). Report text only: a check name, PASS or FAIL, and the names or counts that differ."""
from __future__ import annotations

import os
import struct
import sys
import tempfile
import zlib
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence

from emuboot import report

from . import cores, host, model
from .layout import CARTS, L, disc_dir
from .model import Check

sys.path.insert(0, CARTS)
import build_disc  # noqa: E402
import iso9660  # noqa: E402

MAX_BOOT_FRAMES = 1800        # a BIOS that has not handed off to a disc in 30 s of emulated time has failed to
CALL_FRAMES = 30              # frames the disc gets to run one batch of calls before it counts as hung
NODISC_FRAMES = 900
SLOT_WORDS = tuple(sorted(L.SLOTS.items()))
@dataclass
class DiscRun:
    crashed: str = ""
    entry_frame: Optional[int] = None        # first frame the initial program's entry had run
    first_read_frame: Optional[int] = None
    ready_frame: Optional[int] = None
    frames: int = 0
    fps: float = 60.0
    block: Optional[model.Block] = None
    slots: Dict[str, int] = field(default_factory=dict)
    batches: List[List[model.Result]] = field(default_factory=list)
    hung: Optional[int] = None               # index of the batch that never finished
    hung_at: int = 0                         # the entry inside it


@dataclass
class NoDiscRun:
    crashed: str = ""
    frames: int = 0
    first_picture: Optional[int] = None
    distinct: int = 0
    last_blank: bool = True


class StageTracker:
    """The first frames the disc's entry and first-read program were seen. A BIOS may use the result block's memory before the hand-off: a word that is no
    stage, or a stage that goes away again, was not the disc's."""

    def __init__(self) -> None:
        self.entry_frame: Optional[int] = None
        self.first_read_frame: Optional[int] = None

    def see(self, frame: int, stage: int) -> None:
        if not L.STAGE_ENTRY <= stage <= L.STAGE_READY:
            self.entry_frame = self.first_read_frame = None
            return
        if self.entry_frame is None:
            self.entry_frame = frame
        if stage >= L.STAGE_FIRST_READ and self.first_read_frame is None:
            self.first_read_frame = frame


def disc_path() -> str:
    cue = os.path.join(disc_dir(), "saturn-test.cue")
    if not os.path.isfile(cue):
        raise host.HostError("no test disc at %s: run testcarts/saturn/build.sh (or set SATURN_DISC_DIR)" % cue)
    return cue


def _frame_state(m: host.Machine) -> int:
    return m.u32(L.RES + L.O_STAGE) if m.u32(L.RES) == L.MAGIC or m.u32(L.RES + L.O_STAGE) else 0


def boot_disc(bios: bytes, batches: Sequence[Sequence[model.Entry]] = (), tables: Sequence = (), core: Optional[str] = None,
              max_frames: int = MAX_BOOT_FRAMES) -> DiscRun:
    """Boot with the test disc; once the disc reports ready, feed it each batch of calls and collect the results."""
    def drive(m: host.Machine) -> DiscRun:
        r = DiscRun(fps=m.av_info()[0] or 60.0)
        seen = StageTracker()
        for f in range(1, max_frames + 1):
            m.run(1)
            r.frames = f
            st = m.u32(L.RES + L.O_STAGE)
            seen.see(f, st)
            r.entry_frame, r.first_read_frame = seen.entry_frame, seen.first_read_frame
            if st == L.STAGE_READY and m.u32(L.RES) == L.MAGIC:
                r.ready_frame = f
                break
        if r.ready_frame is None:
            if r.entry_frame is not None:                       # the entry ran: whatever the disc recorded so far is still worth judging
                r.block = model.parse_block(m.read(L.RES, L.O_SNAP + 4 * len(L.SNAPSHOT)))
            return r
        r.block = model.parse_block(m.read(L.RES, L.O_SNAP + 4 * len(L.SNAPSHOT)))
        r.slots = {name: m.u32(addr) for name, addr in SLOT_WORDS}
        for addr, data in tables:
            m.write(addr, data)
        for bi, ents in enumerate(batches):
            if not ents:
                r.batches.append([])
                continue
            if len(ents) > L.Q_MAX:
                raise host.HostError("a batch holds at most %d calls" % L.Q_MAX)
            q = L.RES + L.O_Q
            m.write(L.RES + L.O_ENT, model.encode_entries(list(ents)))
            m.put32(q + 8, len(ents))
            m.put32(q, (m.u32(q + 4) + 1) & 0xFFFFFFFF)
            for _ in range(CALL_FRAMES):
                m.run(1)
                if m.u32(q) == m.u32(q + 4):
                    break
            else:
                r.hung, r.hung_at = bi, m.u32(q + 12)
                break
            r.batches.append(model.decode_results(m.read(L.RES + L.O_ENT, len(ents) * L.ENT_SIZE), len(ents)))
        return r
    try:
        return host.session(bios, disc_path(), drive, core)      # type: ignore[return-value]
    except host.HostError as e:
        if "no test disc" in str(e):
            raise
        return DiscRun(crashed=str(e))


def boot_nodisc(bios: bytes, frames: int = NODISC_FRAMES, core: Optional[str] = None) -> NoDiscRun:
    def drive(m: host.Machine) -> NoDiscRun:
        m.run(frames)
        return NoDiscRun(frames=len(m.hashes), first_picture=(m.blank.index(False) + 1) if False in m.blank else None,
                         distinct=len(set(m.hashes)), last_blank=m.blank[-1] if m.blank else True)
    try:
        return host.session(bios, None, drive, core)          # type: ignore[return-value]
    except host.HostError as e:
        return NoDiscRun(crashed=str(e))


def _seconds(run: DiscRun, frame: Optional[int]) -> str:
    return "%.2f s" % (frame / run.fps) if frame is not None else "never"


def boot_checks(r: DiscRun) -> List[Check]:
    out = []
    if r.crashed:
        why = "the emulator stopped: " + r.crashed
        return [Check("handoff: reaches the disc's initial program", False, why),
                Check("handoff: first-read program starts and the result block is ready", False, why)]
    reached = r.entry_frame is not None
    out.append(Check("handoff: reaches the disc's initial program", reached, "no hand-off in %d frames" % r.frames))
    ready = r.ready_frame is not None
    why = "no hand-off" if not reached else "stage never passed %s" % ("the entry" if r.first_read_frame is None else "the snapshot")
    out.append(Check("handoff: first-read program starts and the result block is ready", ready, "" if ready else why))
    if reached:
        out[0].detail = "entry after frame %d (%s), result block ready after frame %s (%s)" % (
            r.entry_frame, _seconds(r, r.entry_frame), r.ready_frame, _seconds(r, r.ready_frame))
    return out


def nodisc_checks(r: NoDiscRun) -> List[Check]:
    why = "the emulator stopped: " + r.crashed
    if r.crashed:
        return [Check("nodisc: runs %d frames without stopping" % NODISC_FRAMES, False, why), Check("nodisc: a picture is shown by frame 600", False, why),
                Check("nodisc: the picture changes while the screen is up", False, why)]
    return [Check("nodisc: runs %d frames without stopping" % NODISC_FRAMES, r.frames >= NODISC_FRAMES, "%d frames" % r.frames),
            Check("nodisc: a picture is shown by frame 600", r.first_picture is not None and r.first_picture <= 600,
                  "first picture at frame %s" % r.first_picture),
            Check("nodisc: the picture changes while the screen is up", r.distinct >= 2, "%d distinct frames" % r.distinct)]


def call_batches(fuzz: int, seed: int, names: Optional[Sequence[str]] = None):
    """(entries, tables, batches): the fuzz sequence split into batches the queue holds, then a last batch with the clock change."""
    ents, tables = model.gen_calls(fuzz, seed)
    if names is not None:
        keep = {L.FUNCS[n] for n in names}
        ents = [e for e in ents if e[0] in keep]
    batches = [ents[i:i + L.Q_MAX] for i in range(0, len(ents), L.Q_MAX)]
    return ents, tables, batches


def clock_batch() -> List[model.Entry]:
    return [(L.FUNCS["clock_set"], m, 0, 0) for m in (1, 0, 1, 0)]


def call_checks(r: DiscRun, ents: List[model.Entry], nfuzz: int, calls: Optional[Sequence[str]] = None) -> List[Check]:
    """One check per judged call (all of them, run or not), then whether every batch finished."""
    names = [n for n in model.JUDGED if calls is None or n in calls]
    ready = not r.crashed and r.ready_frame is not None
    results = [x for b in r.batches[:nfuzz] for x in b] if ready else []
    judged = model.judge_all(ents[:len(results)], results)
    out: List[Check] = []
    for name in names:
        if name in judged:
            n, ok, bad = judged[name]
            out.append(Check("call %s: documented result" % name, not bad, "%d of %d held" % (ok, n), ["input %d" % i for i in bad[:16]]))
        else:
            out.append(Check("call %s: documented result" % name, False, r.crashed or "no input ran"))
    if r.hung is not None:
        i = r.hung * L.Q_MAX + r.hung_at - 1
        where = model.FN_NAME.get(ents[i][0], "clock_set") if 0 <= i < len(ents) else "clock_set"
        out.append(Check("calls: every call returns", False, "batch %d did not finish (stuck at call %d, %s)" % (r.hung, r.hung_at, where)))
    else:
        out.append(Check("calls: every call returns", ready, "" if ready else (r.crashed or "no result block")))
    return out


def clock_checks(r: DiscRun, nfuzz: int) -> List[Check]:
    ents = clock_batch()
    res = r.batches[nfuzz] if len(r.batches) > nfuzz and len(r.batches[nfuzz]) == len(ents) else []
    if not res:
        return [Check("call clock_set: documented result", False, "the call did not return" if r.hung is not None else "no input ran")]
    m = model.Model()
    held = [m.judge(e, x) for e, x in zip(ents, res)]
    return [Check("call clock_set: documented result", bool(res) and all(held), "%d of %d held" % (sum(1 for h in held if h), len(ents)))]


def self_test(bios: bytes, fuzz: int = 20, seed: int = 1, calls: Optional[Sequence[str]] = None, core: Optional[str] = None) -> List[Check]:
    ents, tables, batches = call_batches(fuzz, seed, calls)
    r = boot_disc(bios, batches + [clock_batch()], tables, core)
    out = boot_checks(r)
    out += model.state_checks(r.block if r.ready_frame is not None else None, r.slots)
    out += call_checks(r, ents, len(batches), calls)
    if calls is None or "clock_set" in calls:
        out += clock_checks(r, len(batches))
    out += nodisc_checks(boot_nodisc(bios, core=core))
    return out


PLAY_FRAMES = 6000            # three boots and everything the program does between them
TRAY_FRAMES = 30              # frames the tray stays open, and then again before it closes


@dataclass
class PlayRun:
    crashed: str = ""
    words: Dict[str, int] = field(default_factory=dict)
    frames: int = 0
    core: str = "beetle"
    saves: bool = False                      # this build hands its backup memory to the host, so saves are judged whatever the core's table says


def second_disc(first: bytes) -> bytes:
    """Disc 2 of the set from disc 1's image: the same programs, its own device field and data."""
    image = bytearray(first)
    image[build_disc.DEVICE_OFFSET:build_disc.DEVICE_OFFSET + 8] = b"CD-2/2  "
    data = build_disc.data_file(2)
    image[L.DATA_LSN * iso9660.SECTOR:L.DATA_LSN * iso9660.SECTOR + len(data)] = data
    return bytes(image)


def disc_for_request(n: int) -> int:
    """The image put in for the program's n-th request: the first disc again (the wrong one), then the second."""
    return 0 if n == 1 else 1


def boot_play(bios: bytes, core: Optional[str] = None) -> PlayRun:
    first_path = os.path.join(disc_dir(), "saturn-play.iso")
    if not os.path.isfile(first_path):
        raise host.HostError("no test disc at %s: run testcarts/saturn/build.sh (or set SATURN_DISC_DIR)" % first_path)
    with open(first_path, "rb") as f:
        first = f.read()

    with tempfile.TemporaryDirectory(prefix="saturnplay-") as tmp:
        cues = []
        for n, image in enumerate((first, second_disc(first)), 1):
            with open(os.path.join(tmp, "disc%d.iso" % n), "wb") as f:
                f.write(image)
            cues.append("disc%d.cue" % n)
            with open(os.path.join(tmp, cues[-1]), "w") as f:
                f.write(build_disc.cue("disc%d.iso" % n))
        playlist = os.path.join(tmp, "set.m3u")
        with open(playlist, "w") as f:
            f.write("\n".join(cues) + "\n")

        def word(m: host.Machine, name: str) -> int:
            return m.u32(L.PLAY + 4 * L.PLAY_WORDS.index(name))

        so = cores.core_path(core)
        kind = cores.kind_of(so)
        content = playlist if cores.CORES[kind].disc_control else os.path.join(tmp, cues[0])

        def drive(m: host.Machine) -> PlayRun:
            r = PlayRun(core=kind, saves=cores.keeps_saves(kind, m.lib.retro_get_memory_size(host.SAVE_RAM)))
            served = 0
            while r.frames < PLAY_FRAMES:
                m.run(1)
                r.frames += 1
                if word(m, "magic") != L.MAGIC:
                    continue
                if word(m, "stage") == 5:
                    break
                if word(m, "want") == served + 1 and m.eject_disc and m.set_disc:
                    served += 1
                    m.eject_disc(True)
                    m.run(TRAY_FRAMES)
                    m.set_disc(disc_for_request(served))
                    m.run(TRAY_FRAMES)
                    m.eject_disc(False)
                    r.frames += 2 * TRAY_FRAMES
            if word(m, "magic") == L.MAGIC:
                r.words = {name: word(m, name) for name in L.PLAY_WORDS}
            return r
        try:
            return host.session(bios, content, drive, so)      # type: ignore[return-value]
        except host.HostError as e:
            return PlayRun(crashed=str(e), core=kind)


def play_checks(r: PlayRun) -> List[Check]:
    w = dict.fromkeys(L.PLAY_WORDS, 0)
    w.update(r.words)
    table = (
        ("interrupts run the program's V-Blank function", 58 <= w["irqs_in_60"] <= 62, "%d calls in 60 frames" % w["irqs_in_60"]),
        ("disc reads under interrupts give the disc's data", w["cd_reads"] == 4 and w["cd_irqs"] > 0,
         "%d of 4 reads, %d interrupts meanwhile" % (w["cd_reads"], w["cd_irqs"])),
        ("a saved file reads back", w["saved"] == 1, ""),
        ("the slave starts and runs beside the master's reads", w["slave_ran"] == 1 and w["slave_read"] == 1, ""),
        ("a soft reset starts the disc again and keeps the power-on clear memory", w["reset_seen"] == 1, ""),
        ("after the reset the slave is off, interrupts masked, and they work again", w["clean"] == 1 and 28 <= w["irqs_again"] <= 32,
         "%d calls in 30 frames" % w["irqs_again"]),
        ("the saved file is still there after the reset", w["kept"] == 1, ""),
        ("a disc change is seen and the new disc read", w["changes"] >= 1, "%d changes" % w["changes"]),
        ("the second disc is asked for: the wrong one refused, the right one read", w["refused"] == 1 and w["disc2_data"] == 1, ""),
        ("a reset with the second disc in starts that disc", w["booted_disc"] == 2 and w["stage"] == 5, ""),
        ("a mask call on the second CPU leaves the stored mask", w["slave_set"] == 1 and w["slave_chg"] == 1,
         "set %s, change %s" % ("kept" if w["slave_set"] else "changed", "kept" if w["slave_chg"] else "changed")),
        ("after it the master's mask change keeps its own value and V-Blank still runs", w["mask_after"] == 1, ""),
        ("the routines at the fixed ROM addresses come back with r8-r15 and PR kept", w["rom_calls"] == 7,
         ", ".join("%08X %s" % (a, "returned" if w["rom_calls"] & (1 << i) else "failed") for i, a in enumerate(L.ROM_CALLS))),
    )
    cannot = {name: why for name, why in cores.CORES[r.core].cannot.items() if not (r.saves and why == cores.NO_SAVES)}
    out = []
    for name, ok, note in table:
        c = Check("play: " + name, ok and not r.crashed, "the emulator stopped: " + r.crashed if r.crashed else note)
        if not r.crashed and c.name in cannot:
            c.ok, c.na = False, cannot[c.name]
        out.append(c)
    return out


# ---- the return disc: the BIOS's own screen reached from a program, and the disc started again from it ---------------------------------------
BACK_SETTLE = 120             # frames for the program's call to reach the screen
STILL_WINDOW = 90             # the screen's moving mark repeats in this many frames
HELD_FRAMES = 300             # five seconds with the buttons still held
BACK_PICTURE_AT = 10          # frames after a record before its picture is taken: the program waits longer than this


@dataclass
class BackRecord:
    """What one run of the return disc saw at its entry."""
    words: Dict[str, int]
    state: Dict[str, int]
    entry: tuple
    picture: tuple            # width, height, checksum
    silent: bool


@dataclass
class BackRun:
    crashed: str = ""
    first: Optional[BackRecord] = None
    second: Optional[BackRecord] = None
    held: str = ""            # what went wrong while the buttons were held, or when they were let go
    reset: Optional[BackRecord] = None   # the run after the reset button


def boot_back(bios: bytes, core: Optional[str] = None) -> BackRun:
    cue = os.path.join(disc_dir(), "saturn-back.cue")
    if not os.path.isfile(cue):
        raise host.HostError("no test disc at %s: run testcarts/saturn/build.sh (or set SATURN_DISC_DIR)" % cue)
    so = cores.core_path(core)
    buttons = {0, 3, 8, cores.CORES[cores.kind_of(so)].pad_c}      # A, Start, B and C: the soft-reset buttons

    def drive(m: host.Machine) -> BackRun:
        r = BackRun()

        def word(name: str) -> int:
            return m.u32(L.BACK + 4 * L.BACK_WORDS.index(name))

        def reach(stage: int) -> bool:
            for _ in range(MAX_BOOT_FRAMES):
                if word("magic") == L.MAGIC and word("stage") == stage:
                    return True
                m.run(1)
            return False

        def record() -> BackRecord:
            m.run(BACK_PICTURE_AT)
            width, height, pixels = m.picture()
            sound = m.listen(20)
            return BackRecord(words={n: word(n) for n in L.BACK_WORDS},
                              state={x.name: m.u32(L.BACK + L.BACK_STATE_AT + 4 * i) & x.mask for i, x in enumerate(L.BACK_STATE)},
                              entry=struct.unpack(">%dI" % len(L.ENTRY_NAMES), m.read(L.RES + L.O_ENTRY, 4 * len(L.ENTRY_NAMES))),
                              picture=(width, height, zlib.crc32(pixels)), silent=not any(sound))

        def screen_pictures() -> set:
            at = len(m.hashes)
            m.run(STILL_WINDOW)
            return set(m.hashes[at:])

        def left_alone() -> bool:
            return word("magic") == L.MAGIC and word("stage") == L.BACK_CALLING

        if not reach(L.BACK_RECORDED):
            return r
        r.first = record()
        if not reach(L.BACK_CALLING):
            return r
        r.first.words.update({n: word(n) for n in L.BACK_WORDS if n.startswith("busy_")})
        m.held = set(buttons)
        m.run(BACK_SETTLE)
        shown = screen_pictures()
        m.run(HELD_FRAMES)
        if not left_alone() or screen_pictures() != shown:
            r.held = "the screen changed while the buttons were held"
        m.held = set()
        m.run(BACK_SETTLE)
        if not r.held and (not left_alone() or screen_pictures() != shown):
            r.held = "letting the buttons go started something"
        m.press(3, after=0)
        if not reach(L.BACK_AGAIN):
            return r
        second = record()
        if reach(L.BACK_DONE):
            second.words = {n: word(n) for n in L.BACK_WORDS}
            r.second = second
        if r.second and reach(L.BACK_RESET_DONE):
            r.reset = record()
        return r
    try:
        return host.session(bios, cue, drive, so)      # type: ignore[return-value]
    except host.HostError as e:
        return BackRun(crashed=str(e))


def back_checks(r: BackRun) -> List[Check]:
    first, second = r.first, r.second
    missing = "the emulator stopped: " + r.crashed if r.crashed else "the disc was not started again"
    ran = first is not None and second is not None and not r.crashed
    busy = ran and bool(first.words["busy_dma"] and first.words["busy_slave"] and first.words["busy_clock"] == 1)

    def same(name: str, pairs) -> Check:
        if not ran:
            return Check(name, False, missing)
        if not busy:
            return Check(name, False, "the first run did not leave the machine busy")
        differs = [what for what, a, b in pairs() if a != b]
        return Check(name, not differs, "differs: " + ", ".join(differs) if differs else "")

    def state(group: str):
        return [(x.name, first.state[x.name], second.state[x.name]) for x in L.BACK_STATE if x.group == group]

    def words(*names: str):
        return [(n, first.words[n], second.words[n]) for n in names]

    start = Check("play: return: a held button does nothing and a fresh press of Start starts the disc again",
                  ran and not r.held, r.held or ("" if ran else missing))
    out = [start,
           same("play: return: the second start enters the program with the first's registers",
                lambda: list(zip(L.ENTRY_NAMES, first.entry, second.entry))),
           same("play: return: the second start leaves the machine as the first did (interrupts, on-chip, SCU, SMPC, CD, system area)",
                lambda: state("machine") + words("vectors", "slots", "priority", "semaphores", "scu_funcs", "dotsel", "header")),
           same("play: return: the second start leaves video and sound as the first did",
                lambda: state("video") + [("picture", first.picture, second.picture), ("silent", first.silent, second.silent)]),
           same("play: return: the second start leaves work RAM as the first did", lambda: words("dirt_low", "dirt_high"))]
    after = second.words if ran else {}
    wrong = [n for n, ok in (("V-Blank interrupts", 28 <= after.get("irqs", 0) <= 32), ("the second CPU", after.get("slave_ran") == 1),
                             ("a disc read", after.get("disc_ok") == 1)) if not ok]
    out.append(Check("play: return: interrupts, the second CPU and the disc work after the second start", ran and not wrong,
                     (", ".join(wrong) + " failed") if ran and wrong else ("" if ran else missing)))
    out.append(reset_check(r))
    return out


def reset_check(r: BackRun) -> Check:
    """The reset button only raises an NMI: the BIOS has to undo what the program left running before it starts the disc again."""
    name = "play: return: after the reset button the dot clock is 320, the SCU's DMA is stopped and DMAOR is 0"
    if r.crashed or r.first is None or r.reset is None:
        return Check(name, False, "the emulator stopped: " + r.crashed if r.crashed else "the disc was not started again after the reset button")
    after = r.reset
    if not after.words["reset_armed"]:
        return Check(name, False, "the program did not leave 352 dots and DMAOR set")
    wrong = [what for what, bad in (("dot select", after.words["dotsel"]),
                                    ("TVMD", after.state["vdp2_tvmd"] != r.first.state["vdp2_tvmd"]), ("DMAOR", after.state["sh_dmaor"]),
                                    ("SCU DMA enables", after.words["reset_d0en"]), ("an SCU DMA still runs", after.words["reset_dma"])) if bad]
    return Check(name, not wrong, "left: " + ", ".join(wrong) if wrong else "")


def play_suite(bios: bytes, core: Optional[str] = None) -> List[Check]:
    """Everything the `play` command judges: the play disc, then the return disc."""
    return play_checks(boot_play(bios, core=core)) + back_checks(boot_back(bios, core=core))


def judged(checks: List[Check]) -> List[Check]:
    return [c for c in checks if not c.na]


def format_results(checks: List[Check], values: bool = False) -> str:
    """The shared report text for each judged check, `NOT JUDGED` with the reason for the rest, then the totals."""
    lines = []
    for c in checks:
        if c.na:
            lines += ["NOT JUDGED " + c.name, "    reason: " + c.na]
        else:
            lines += report.format_results([c]).splitlines()[:-1]     # without its one-check total
    skipped = len(checks) - len(judged(checks))
    lines.append("%d checks, %d failed" % (len(checks), sum(1 for c in judged(checks) if not c.ok)) + (", %d not judged" % skipped if skipped else ""))
    return "\n".join(lines)
