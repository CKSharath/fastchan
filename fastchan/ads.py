"""A toy ad decision server (ADS): targeting, weighted selection, pods, frequency caps, beacons.

Decisions are deterministic per (session, break id) so every playlist refresh
of a session returns the same ads for the same break (a real SSAI caches the
decision for the same reason).
"""
from __future__ import annotations

import hashlib
import json
import random
import threading
import time
from dataclasses import dataclass, field

from .config import Channel


@dataclass
class Session:
    sid: str
    geo: str = ""
    device: str = ""
    created: float = field(default_factory=time.time)
    decisions: dict[int, list[str]] = field(default_factory=dict)   # break id -> ad ids ("" = slate filler)
    plays: list[tuple[float, str]] = field(default_factory=list)    # (time, ad id) for frequency capping


class AdServer:
    def __init__(self, ch: Channel, cat: dict, beacon_log=None):
        self.ch, self.cat = ch, cat
        self.ads = {a["id"]: a for a in ch["ad"] if a["id"] in cat["ads"]}
        self.sessions: dict[str, Session] = {}
        self.lock = threading.Lock()
        self.beacons: list[dict] = []
        self.beacon_log = beacon_log

    def session(self, sid: str, geo: str = "", device: str = "") -> Session:
        with self.lock:
            s = self.sessions.get(sid)
            if s is None:
                s = self.sessions[sid] = Session(sid, geo.upper(), device.lower())
            return s

    def eligible(self, s: Session, now: float) -> list[dict]:
        cap = int(self.ch["ads"]["frequency_cap_per_hour"])
        out = []
        for a in self.ads.values():
            t = a.get("targeting", {})
            if t.get("geo") and s.geo not in [g.upper() for g in t["geo"]]:
                continue
            if t.get("device") and s.device not in [d.lower() for d in t["device"]]:
                continue
            recent = sum(1 for (ts, aid) in s.plays if aid == a["id"] and now - ts < 3600)
            if cap and recent >= cap:
                continue
            out.append(a)
        return out

    def _recent_counts(self, s: Session, now: float) -> dict[str, int]:
        counts: dict[str, int] = {}
        for ts, aid in s.plays:
            if now - ts < 3600:
                counts[aid] = counts.get(aid, 0) + 1
        return counts

    def _best_fill(self, pool: list[dict], left: float, used: frozenset[str],
                   memo: dict[tuple[float, frozenset[str]], float]) -> float:
        key = (round(left, 3), used)
        if key in memo:
            return memo[key]
        best = 0.0
        for a in pool:
            aid = a["id"]
            if aid in used:
                continue
            d = float(self.cat["ads"][aid]["duration"])
            if d <= left + 1e-6:
                best = max(best, d + self._best_fill(pool, left - d, used | {aid}, memo))
        memo[key] = best
        return best

    def decide(self, s: Session, break_id: int, duration: float, now: float | None = None) -> list[str]:
        """Fill `duration` seconds with ads (each a multiple of the segment duration); remainder = slate ("")."""
        if now is None:
            now = time.time()
        with self.lock:
            if break_id in s.decisions:
                return s.decisions[break_id]
            seed = int(hashlib.sha256(f"{s.sid}:{break_id}".encode()).hexdigest()[:12], 16)
            rnd = random.Random(seed)
            pod: list[str] = []
            left = duration
            pool = self.eligible(s, now)
            counts = self._recent_counts(s, now)
            memo: dict[tuple[float, frozenset[str]], float] = {}
            used: frozenset[str] = frozenset()
            while pool:
                fits = [a for a in pool if self.cat["ads"][a["id"]]["duration"] <= left + 1e-6 and a["id"] not in used]
                if not fits:
                    break
                if len(pool) <= 12:
                    target = self._best_fill(pool, left, used, memo)
                    fits = [
                        a for a in fits
                        if abs(self.cat["ads"][a["id"]]["duration"]
                               + self._best_fill(pool, left - self.cat["ads"][a["id"]]["duration"], used | {a["id"]}, memo)
                               - target) <= 1e-6
                    ]
                min_plays = min(counts.get(a["id"], 0) for a in fits)
                least_played = [a for a in fits if counts.get(a["id"], 0) == min_plays]
                ad = rnd.choices(least_played, weights=[float(a.get("weight", 1)) for a in least_played])[0]
                pod.append(ad["id"])
                used = used | {ad["id"]}
                left -= self.cat["ads"][ad["id"]]["duration"]
            # optional `position` in channel.toml fixes the play order inside the break (stable sort:
            # ads without it keep the random order, so existing channels behave exactly as before)
            pod.sort(key=lambda aid: float(self.ads[aid].get("position", 0)))
            s.decisions[break_id] = pod
            s.plays.extend((now, aid) for aid in pod)
            return pod

    def pod_segments(self, pod: list[str], nseg: int) -> list[tuple[str, str, int, int]]:
        """Expand a pod into exactly nseg segments: (kind, id, index, count). kind = ad|slate."""
        out: list[tuple[str, str, int, int]] = []
        for aid in pod:
            segs = self.cat["ads"][aid]["segments"]
            out += [("ad", aid, i, len(segs)) for i in range(len(segs))]
        k = 0
        while len(out) < nseg:
            out.append(("slate", "slate", k, 0))
            k += 1
        return out[:nseg]

    def beacon(self, sid: str, break_id: int, ad: str, event: str) -> None:
        rec = {"time": round(time.time(), 3), "session": sid, "break": break_id, "ad": ad, "event": event}
        with self.lock:
            key = (sid, break_id, ad, event)
            if any((b["session"], b["break"], b["ad"], b["event"]) == key for b in self.beacons[-500:]):
                return  # players may re-fetch a segment; count each event once
            self.beacons.append(rec)
        if self.beacon_log:
            with open(self.beacon_log, "a") as f:
                f.write(json.dumps(rec) + "\n")

    @staticmethod
    def quartile_event(index: int, count: int) -> str | None:
        """Map the n-th ad segment fetch to VAST-style events."""
        if count <= 0:
            return None
        if index == 0:
            return "impression"
        frac = index / count
        for q, name in ((0.75, "thirdQuartile"), (0.5, "midpoint"), (0.25, "firstQuartile")):
            if frac >= q and (index - 1) / count < q:
                return name
        return None
