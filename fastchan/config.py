"""channel.toml: defaults, loading, validation."""
from __future__ import annotations

import copy
import datetime as dt
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DEFAULTS: dict[str, Any] = {
    "channel": {"name": "Campus FAST", "id": "campus-fast", "segment_duration": 4, "window_segments": 6,
                "epoch": "2026-01-01T00:00:00Z", "work_dir": ".fastchan", "language": "en"},
    "profile": {"width": 640, "height": 360, "fps": 25, "video_bitrate": "800k", "audio_bitrate": "96k",
                "preset": "veryfast"},
    "slate": {"file": "assets/slate.mp4"},
    "ads": {"default_break_duration": 16, "frequency_cap_per_hour": 2},
    "program": [],
    "ad": [],
    "schedule": {"order": []},
}


def _merge(a: dict, b: dict) -> dict:
    out = copy.deepcopy(a)
    for k, v in b.items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


@dataclass
class Channel:
    root: Path
    data: dict[str, Any]

    def __getitem__(self, k):
        return self.data[k]

    @property
    def seg(self) -> int:
        return int(self.data["channel"]["segment_duration"])

    @property
    def work(self) -> Path:
        return self.root / self.data["channel"]["work_dir"]

    @property
    def epoch(self) -> float:
        return dt.datetime.fromisoformat(self.data["channel"]["epoch"].replace("Z", "+00:00")).timestamp()

    def file(self, rel: str) -> Path:
        p = Path(rel)
        return p if p.is_absolute() else self.root / p

    def program(self, pid: str) -> dict:
        for p in self.data["program"]:
            if p["id"] == pid:
                return p
        raise KeyError(pid)


def load(path: str | Path = "channel.toml") -> Channel:
    path = Path(path)
    with open(path, "rb") as f:
        ch = Channel(path.resolve().parent, _merge(DEFAULTS, tomllib.load(f)))
    errs = validate(ch)
    if errs:
        raise ValueError("channel.toml is invalid:\n  - " + "\n  - ".join(errs))
    return ch


def validate(ch: Channel) -> list[str]:
    e = []
    seg = ch.seg
    if seg < 1 or seg > 10:
        e.append("channel.segment_duration must be 1..10 s")
    ids = [p.get("id") for p in ch["program"]]
    if len(ids) != len(set(ids)):
        e.append("program ids must be unique")
    for p in ch["program"]:
        for k in ("id", "title", "file"):
            if k not in p:
                e.append(f"program {p.get('id', '?')}: missing {k}")
        b = p.get("breaks", [])
        if b != "auto" and not (isinstance(b, list) and all(isinstance(x, (int, float)) for x in b)):
            e.append(f"program {p.get('id')}: breaks must be 'auto' or a list of seconds")
        bd = p.get("break_duration", ch["ads"]["default_break_duration"])
        if isinstance(bd, list):
            if b == "auto" or not isinstance(b, list) or len(bd) != len(b):
                e.append(f"program {p.get('id')}: break_duration list length must match breaks list")
            for x in bd:
                if not isinstance(x, int) or x <= 0 or x % seg:
                    e.append(f"program {p.get('id')}: break_duration {x} must be a positive multiple of segment_duration {seg}")
        elif bd <= 0 or bd % seg:
            e.append(f"program {p.get('id')}: break_duration {bd} must be a positive multiple of segment_duration {seg}")
    for o in ch["schedule"]["order"]:
        if o not in ids:
            e.append(f"schedule.order: unknown program {o!r}")
    if not ch["schedule"]["order"]:
        e.append("schedule.order is empty")
    aid = [a.get("id") for a in ch["ad"]]
    if len(aid) != len(set(aid)):
        e.append("ad ids must be unique")
    return e


EXAMPLE = '''# A FAST (free ad-supported streaming TV) channel. `fastchan prepare` after editing.
[channel]
name = "Campus FAST"
id = "campus-fast"
segment_duration = 4          # seconds; ad and break durations must be multiples of it
window_segments = 6           # live playlist sliding window
epoch = "2026-01-01T00:00:00Z" # channel clock origin (the loop restarts from here)

[profile]                     # every asset is conformed to this, so splices are seamless
width = 640
height = 360
fps = 25
video_bitrate = "800k"
audio_bitrate = "96k"

[slate]                       # what the house feed shows during breaks (replaced by ads in SSAI)
file = "assets/slate.mp4"

[ads]
default_break_duration = 16
frequency_cap_per_hour = 2    # per viewer session and ad

[[program]]
id = "codecs101"
title = "Codecs 101"
description = "Why video compression works"
genre = "Education"
file = "assets/codecs101.mp4"
breaks = "auto"               # detect black + silence; or a list like [30.0, 75.5]; or []
break_duration = 16

[[program]]
id = "campus-news"
title = "Campus News"
description = "This week on campus"
genre = "News"
file = "assets/campus-news.mp4"
breaks = [20.0]
break_duration = 12

[[program]]
id = "robot-lab"
title = "Robot Lab"
description = "Inside the robotics lab"
genre = "Science"
file = "assets/robot-lab.mp4"
breaks = "auto"

[[ad]]
id = "fest"
advertiser = "College Fest 2027"
file = "assets/ad_fest.mp4"
targeting = { geo = ["IN"], device = [] }   # empty list = any
weight = 3

[[ad]]
id = "canteen"
advertiser = "North Canteen"
file = "assets/ad_canteen.mp4"
targeting = { geo = [], device = ["mobile"] }
weight = 2

[[ad]]
id = "library"
advertiser = "Central Library"
file = "assets/ad_library.mp4"
targeting = { geo = [], device = [] }
weight = 1

[schedule]
order = ["codecs101", "campus-news", "robot-lab"]   # looped forever
'''
