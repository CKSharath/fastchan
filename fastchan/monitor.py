"""Live HLS monitor: polls a media playlist and checks it against the HLS rules (RFC 8216)
that most often break FAST channels and SSAI: sequence numbering, discontinuity
accounting, segment durations, program-date-time continuity, cue balance,
segment availability."""
from __future__ import annotations

import datetime as dt
import math
import time
import urllib.request
from dataclasses import dataclass, field
from urllib.parse import urljoin


@dataclass
class Playlist:
    target: float = 0
    media_seq: int = 0
    disc_seq: int = 0
    segs: list[dict] = field(default_factory=list)   # {uri, dur, disc, pdt, tags}
    final_url: str = ""


def parse(text: str, base: str) -> Playlist:
    pl = Playlist(final_url=base)
    pending: dict = {"disc": False, "tags": [], "pdt": None}
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("#EXT-X-TARGETDURATION:"):
            pl.target = float(line.split(":", 1)[1])
        elif line.startswith("#EXT-X-MEDIA-SEQUENCE:"):
            pl.media_seq = int(line.split(":", 1)[1])
        elif line.startswith("#EXT-X-DISCONTINUITY-SEQUENCE:"):
            pl.disc_seq = int(line.split(":", 1)[1])
        elif line == "#EXT-X-DISCONTINUITY":
            pending["disc"] = True
        elif line.startswith("#EXT-X-PROGRAM-DATE-TIME:"):
            try:
                pending["pdt"] = dt.datetime.fromisoformat(line.split(":", 1)[1].replace("Z", "+00:00")).timestamp()
            except (ValueError, OverflowError, OSError) as exc:
                raise ValueError(f"invalid PROGRAM-DATE-TIME: {line}") from exc
        elif line.startswith("#EXTINF:"):
            try:
                pending["dur"] = float(line[8:].split(",")[0])
            except ValueError as exc:
                raise ValueError(f"invalid EXTINF: {line}") from exc
        elif line.startswith("#EXT-X-CUE") or line.startswith("#EXT-X-DATERANGE"):
            pending["tags"].append(line)
        elif not line.startswith("#"):
            pl.segs.append({"uri": urljoin(base, line), "dur": pending.get("dur", 0), "disc": pending["disc"],
                            "pdt": pending["pdt"], "tags": pending["tags"]})
            pending = {"disc": False, "tags": [], "pdt": None}
    return pl


def fetch(url: str, timeout: float = 10) -> tuple[str, str]:
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return r.read().decode(), r.geturl()


def monitor(url: str, seconds: float = 60, fetch_segments: bool = True, log=None) -> dict:
    t_end = time.monotonic() + seconds
    seen: dict[int, dict] = {}
    seen_interstitials: set[str] = set()
    errors: list[str] = []
    rep = {"url": url, "polls": 0, "segments": 0, "discontinuities": 0, "cue_out": 0, "cue_in": 0,
           "interstitials": 0, "ad_segments": 0, "segment_fetch_ms_max": 0.0, "bytes": 0}
    prev: Playlist | None = None
    last_advance = time.monotonic()
    while time.monotonic() < t_end:
        try:
            text, final = fetch(url)
            url = final  # follow SSAI session redirect once
        except Exception as e:
            errors.append(f"playlist fetch failed: {e}")
            time.sleep(1)
            continue
        rep["polls"] += 1
        try:
            pl = parse(text, url)
        except ValueError as exc:
            errors.append(f"invalid playlist: {exc}")
            time.sleep(1)
            continue
        if not text.startswith("#EXTM3U"):
            errors.append("playlist does not start with #EXTM3U")
        if not math.isfinite(pl.target) or pl.target <= 0:
            errors.append("playlist requires a positive TARGETDURATION")
            time.sleep(1)
            continue
        for i, s in enumerate(pl.segs):
            n = pl.media_seq + i
            if not math.isfinite(s["dur"]) or s["dur"] <= 0:
                errors.append(f"seg {n}: missing or invalid EXTINF")
                continue
            if round(s["dur"]) > pl.target:
                errors.append(f"seg {n}: EXTINF {s['dur']} > TARGETDURATION {pl.target}")
            if s["pdt"] is None:
                errors.append(f"seg {n}: missing PROGRAM-DATE-TIME")
            if n in seen:
                if seen[n]["uri"].split("?")[0] != s["uri"].split("?")[0]:
                    errors.append(f"seg {n}: URI changed between refreshes")
                continue
            seen[n] = s
            rep["segments"] += 1
            rep["discontinuities"] += s["disc"]
            rep["cue_out"] += sum(t.startswith("#EXT-X-CUE-OUT:") for t in s["tags"])
            rep["cue_in"] += sum(t == "#EXT-X-CUE-IN" for t in s["tags"])
            for tag in s["tags"]:
                if 'CLASS="com.apple.hls.interstitial"' in tag:
                    seen_interstitials.add(tag.partition('ID="')[2].partition('"')[0])
            rep["ad_segments"] += "/ssai/ad/" in s["uri"]
            previous = seen.get(n - 1)
            if previous is not None and previous["pdt"] is not None and s["pdt"] is not None:
                gap = s["pdt"] - previous["pdt"] - previous["dur"]
                if abs(gap) > 0.05:
                    errors.append(f"seg {n}: PROGRAM-DATE-TIME jumps by {gap:+.3f}s")
            if fetch_segments:
                t0 = time.monotonic()
                try:
                    with urllib.request.urlopen(s["uri"], timeout=10) as r:
                        body = r.read()
                    rep["bytes"] += len(body)
                    if not body or body[0] != 0x47:
                        errors.append(f"seg {n}: not MPEG-TS (sync byte missing)")
                except Exception as e:
                    errors.append(f"seg {n}: fetch failed {e}")
                rep["segment_fetch_ms_max"] = max(rep["segment_fetch_ms_max"], round((time.monotonic() - t0) * 1000, 1))
        if prev:
            if pl.media_seq < prev.media_seq:
                errors.append(f"MEDIA-SEQUENCE went backwards {prev.media_seq} -> {pl.media_seq}")
            elif pl.media_seq > prev.media_seq:
                last_advance = time.monotonic()
                dropped = pl.media_seq - prev.media_seq
                expect = prev.disc_seq + sum(1 for s in prev.segs[:dropped] if s["disc"])
                # when the new first segment keeps its own DISCONTINUITY tag it is not counted yet
                if dropped <= len(prev.segs) and pl.disc_seq != expect:
                    errors.append(f"DISCONTINUITY-SEQUENCE {pl.disc_seq}, expected {expect} at MS {pl.media_seq}")
        if time.monotonic() - last_advance > 3 * max(pl.target, 1):
            errors.append(f"playlist stalled at MEDIA-SEQUENCE {pl.media_seq}")
            last_advance = time.monotonic()
        prev = pl
        if log:
            log(f"MS={pl.media_seq} DS={pl.disc_seq} segs={len(pl.segs)} seen={rep['segments']} errors={len(errors)}")
        time.sleep(max(0.5, pl.target / 2))
    rep["interstitials"] = len(seen_interstitials)
    rep["errors"] = errors[:50]
    rep["error_count"] = len(errors)
    rep["ok"] = not errors and rep["segments"] > 0
    return rep
