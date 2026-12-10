"""The channel timeline: the schedule unrolled into segments, looped forever on wall-clock time.

One loop = every programme in `schedule.order`, with an ad break (slate
segments) inserted before each break segment. Global segment number n maps to
loop n // N and index n % N, so MEDIA-SEQUENCE, DISCONTINUITY-SEQUENCE and
PROGRAM-DATE-TIME are pure functions of the wall clock: every server instance
(and every SSAI session) computes the same live window without shared state.
"""
from __future__ import annotations

import bisect
from dataclasses import dataclass, field

from .config import Channel


@dataclass
class Seg:
    asset: str             # program id, "slate"
    uri: str               # /media/<asset>/<file>
    duration: float
    start: float = 0.0     # offset within the loop (s)
    disc: bool = False     # EXT-X-DISCONTINUITY before this segment
    program: str = ""      # programme this belongs to (for EPG / now playing)
    brk: int | None = None # break index within the loop, if this is a break segment
    brk_pos: int = 0       # position of this segment inside its break
    brk_len: int = 0       # number of segments in the break
    brk_dur: float = 0.0
    cue_in: bool = False   # first segment after a break


@dataclass
class Timeline:
    segs: list[Seg]
    loop_duration: float
    disc_per_loop: int
    breaks_per_loop: int
    epoch: float
    seg_target: int
    starts: list[float] = field(default_factory=list)
    disc_prefix: list[int] = field(default_factory=list)  # discontinuities strictly before index i
    programs: list[tuple[float, float, str]] = field(default_factory=list)  # (start, end, program) in loop

    @property
    def n(self) -> int:
        return len(self.segs)

    def seg_at(self, g: int) -> tuple[Seg, float]:
        """Global segment g -> (segment, absolute start time)."""
        loop, i = divmod(g, self.n)
        return self.segs[i], self.epoch + loop * self.loop_duration + self.starts[i]

    def disc_before(self, g: int) -> int:
        loop, i = divmod(g, self.n)
        return loop * self.disc_per_loop + self.disc_prefix[i]

    def break_id(self, g: int) -> int | None:
        s, _ = self.seg_at(g)
        return None if s.brk is None else (g // self.n) * self.breaks_per_loop + s.brk

    def live_edge(self, now: float) -> int:
        """Number of segments completely available at `now` (index of the first future segment)."""
        t = now - self.epoch
        if t <= 0:
            return 0
        loop, r = divmod(t, self.loop_duration)
        i = bisect.bisect_right(self.starts, r) - 1          # segment playing now
        return int(loop) * self.n + i                        # segments before it are complete

    def window(self, now: float, size: int) -> list[int]:
        edge = self.live_edge(now)
        return list(range(max(0, edge - size), edge))

    def program_at(self, t_abs: float) -> tuple[str, float, float]:
        """(program id, absolute start, absolute end) airing at t_abs (breaks belong to their programme)."""
        t = t_abs - self.epoch
        loop, r = divmod(t, self.loop_duration)
        base = self.epoch + loop * self.loop_duration
        for s, e, pid in self.programs:
            if s <= r < e:
                return pid, base + s, base + e
        s, e, pid = self.programs[-1]
        return pid, base + s, base + e


def build(ch: Channel, cat: dict) -> Timeline:
    segs: list[Seg] = []
    slate = cat["slate"]["segments"]
    nbreak = 0
    programs: list[tuple[float, float, str]] = []
    t = 0.0
    for pid in ch["schedule"]["order"]:
        prog = cat["programs"][pid]
        p_start = t
        bset = set(prog["break_before_segment"])
        bpos = {seg_i: k for k, seg_i in enumerate(prog["break_before_segment"])}
        bd = prog["break_duration"]
        for i, s in enumerate(prog["segments"]):
            if i in bset:
                bdur = bd[bpos[i]] if isinstance(bd, list) else bd
                nb = int(round(bdur / ch.seg))
                for k in range(nb):
                    sl = slate[k % len(slate)]
                    segs.append(Seg("slate", f"/media/slate/{sl['uri']}", sl["duration"], disc=True, program=pid,
                                    brk=nbreak, brk_pos=k, brk_len=nb, brk_dur=float(bdur)))
                    t += sl["duration"]
                nbreak += 1
            seg = Seg(pid, f"/media/{pid}/{s['uri']}", s["duration"], program=pid,
                      disc=(i == 0) or (i in bset), cue_in=(i in bset))
            segs.append(seg)
            t += s["duration"]
        programs.append((p_start, t, pid))
    starts, acc = [], 0.0
    disc_prefix, d = [], 0
    for s in segs:
        s.start = acc
        starts.append(acc)
        disc_prefix.append(d)
        acc += s.duration
        d += 1 if s.disc else 0
    # RFC 8216: EXTINF rounded to the nearest integer must be <= TARGETDURATION
    target = max(int(round(s.duration)) for s in segs)
    return Timeline(segs, acc, d, nbreak, ch.epoch, target, starts, disc_prefix, programs)
