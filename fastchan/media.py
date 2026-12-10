"""Media preparation with FFmpeg: demo assets, break detection, conform + segment.

Every asset (programmes, ads, slate) is conformed to ONE profile (resolution,
frame rate, codec, audio rate/layout, GOP) and cut into MPEG-TS segments whose
boundaries include every ad-break point. That is what makes splicing different
assets into one live playlist seamless.
"""
from __future__ import annotations

import csv
import json
import math
import re
import subprocess
from pathlib import Path

from .config import Channel


def _ff(args: list[str]) -> None:
    subprocess.run(["ffmpeg", "-hide_banner", "-v", "error", "-y", *args], check=True)


def duration(path: Path, *, video: bool = False) -> float:
    args = ["ffprobe", "-v", "error"]
    if video:
        args += ["-select_streams", "v:0", "-show_entries", "stream=duration"]
    else:
        args += ["-show_entries", "format=duration"]
    r = subprocess.run([*args, "-of", "csv=p=0", str(path)], capture_output=True, text=True, check=True)
    return float(r.stdout.strip().splitlines()[0].rstrip(","))


# --------------------------------------------------------------------- demo content
def make_demo(ch: Channel, program_seconds: float = 60) -> None:
    """Royalty-free synthetic programmes (with a 1 s black+silent gap = natural break), ads and slate."""
    a = ch.root / "assets"
    a.mkdir(exist_ok=True)
    W, H, R = 640, 360, 25
    srcs = {"codecs101": "testsrc2", "campus-news": "smptehdbars", "robot-lab": "rgbtestsrc"}
    freqs = {"codecs101": 330, "campus-news": 440, "robot-lab": 550}
    for pid, src in srcs.items():
        half = program_seconds / 2
        # part1 | 1 s black + silence | part2  (the gap is what `breaks = "auto"` finds)
        fc = (f"[0:v]trim=0:{half - 0.5},setpts=PTS-STARTPTS[v0];[1:v]trim=0:1,setpts=PTS-STARTPTS[v1];"
              f"[0:v]trim={half + 0.5}:{program_seconds},setpts=PTS-STARTPTS[v2];"
              f"[2:a]atrim=0:{half - 0.5},asetpts=PTS-STARTPTS[a0];[3:a]atrim=0:1,asetpts=PTS-STARTPTS[a1];"
              f"[2:a]atrim={half + 0.5}:{program_seconds},asetpts=PTS-STARTPTS[a2];"
              "[v0][a0][v1][a1][v2][a2]concat=n=3:v=1:a=1[v][a]")
        _ff(["-f", "lavfi", "-i", f"{src}=size={W}x{H}:rate={R}:duration={program_seconds}",
             "-f", "lavfi", "-i", f"color=black:size={W}x{H}:rate={R}:duration=1",
             "-f", "lavfi", "-i", f"sine=frequency={freqs[pid]}:sample_rate=48000:duration={program_seconds}",
             "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono:d=1",
             "-filter_complex", fc, "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "ultrafast",
             "-c:a", "aac", "-metadata", f"title={pid}", str(a / f"{pid}.mp4")])
    ads = {"fest": ("orange", 8, 880), "canteen": ("green", 4, 660), "library": ("purple", 12, 990)}
    for aid, (color, d, f) in ads.items():
        _ff(["-f", "lavfi", "-i", f"color={color}:size={W}x{H}:rate={R}:duration={d}",
             "-f", "lavfi", "-i", f"sine=frequency={f}:sample_rate=48000:duration={d}:beep_factor=4",
             "-shortest", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(a / f"ad_{aid}.mp4")])
    _ff(["-f", "lavfi", "-i", f"color=0x203040:size={W}x{H}:rate={R}:duration=60",
         "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo:d=60",
         "-shortest", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(a / "slate.mp4")])


# --------------------------------------------------------------------- break detection
def detect_breaks(path: Path, min_gap: float = 0.4, min_spacing: float = 15.0, *,
                  pixel_threshold: float = 0.10, silence_db: float = -50) -> list[float]:
    """Ad-break candidates where black video and silence overlap (a classic broadcast heuristic)."""
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-vf",
                        f"blackdetect=d={min_gap}:pix_th={pixel_threshold}", "-af",
                        f"silencedetect=n={silence_db}dB:d={min_gap}",
                        "-f", "null", "-"], capture_output=True, text=True, check=True)
    black = [(float(a), float(b)) for a, b in re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", r.stderr)]
    s_start = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", r.stderr)]
    s_end = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", r.stderr)]
    silence = list(zip(s_start, s_end))
    total = duration(path)
    out: list[float] = []
    for b0, b1 in black:
        for s0, s1 in silence:
            lo, hi = max(b0, s0), min(b1, s1)
            if hi - lo >= min_gap * 0.5:
                t = round((lo + hi) / 2, 3)
                if 5.0 < t < total - 5.0 and (not out or t - out[-1] >= min_spacing):
                    out.append(t)
    return out


# --------------------------------------------------------------------- conform + segment
def conform(ch: Channel, src: Path, out_dir: Path, cut_points: list[float], target: float | None = None,
            *, video_timing: bool = False) -> list[dict]:
    """Encode to the channel profile and cut into TS segments at every multiple of the
    segment duration *and* at `cut_points`. Returns [{"uri", "start", "duration"}]."""
    p = ch["profile"]
    seg = ch.seg
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("*.ts"):
        old.unlink()
    total = target or duration(src)
    fps = int(p["fps"])
    snap = lambda t: round(t * fps) / fps  # cut points must fall on frame boundaries
    times = sorted({snap(t) for t in [k * seg for k in range(1, int(total // seg) + 1)] + list(cut_points)
                    if 0 < snap(t) < total - 0.5 / fps})
    tl = ",".join(f"{t:.4f}" for t in times)
    vf = (f"scale={p['width']}:{p['height']}:force_original_aspect_ratio=decrease,"
          f"pad={p['width']}:{p['height']}:(ow-iw)/2:(oh-ih)/2,fps={fps},format=yuv420p")
    af = "aresample=48000,aformat=channel_layouts=stereo"
    if target:  # ads: pad/trim to an exact multiple of the segment duration
        vf += f",tpad=stop_mode=clone:stop_duration={seg}"
        af += ",apad"
    args = ["-i", str(src), "-vf", vf, "-af", af]
    if target:
        args += ["-t", f"{target:.3f}"]
    args += ["-c:v", "libx264", "-preset", p.get("preset", "veryfast"), "-profile:v", "main",
             "-b:v", p["video_bitrate"], "-maxrate", p["video_bitrate"], "-bufsize", p["video_bitrate"],
             "-g", str(fps * seg), "-keyint_min", str(fps * seg), "-sc_threshold", "0",
             "-force_key_frames", tl or "0", "-c:a", "aac", "-b:a", p["audio_bitrate"],
             "-f", "segment", "-segment_format", "mpegts", "-segment_times", tl or str(seg),
             "-segment_list", str(out_dir / "segments.csv"), "-segment_list_type", "csv",
             "-reset_timestamps", "0", str(out_dir / "%05d.ts")]
    _ff(args)
    segs = []
    elapsed = 0.0
    with open(out_dir / "segments.csv") as f:
        for name, start, end in csv.reader(f):
            segment_duration = float(end) - float(start)
            offset = float(start)
            if video_timing:
                # The segment CSV includes the encoder's initial delay in the first
                # entry. Fixed-length ad slots use the duration of the video itself.
                segment_duration = duration(out_dir / name, video=True)
                offset = elapsed
                elapsed += segment_duration
            segs.append({"uri": name, "start": round(offset, 4), "duration": round(segment_duration, 4)})
    return segs


def _norm_break_duration(val) -> int | list[int]:
    return [int(x) for x in val] if isinstance(val, list) else int(val)


def prepare(ch: Channel, log=print) -> dict:
    """Conform every asset and write the catalog (work_dir/catalog.json)."""
    seg = ch.seg
    work = ch.work
    cat: dict = {"segment_duration": seg, "programs": {}, "ads": {}, "slate": None}
    for p in ch["program"]:
        src = ch.file(p["file"])
        if p.get("breaks", []) == "auto":
            breaks = detect_breaks(src)
            log(f"{p['id']}: detected breaks at {breaks}")
        else:
            breaks = [float(b) for b in p.get("breaks", [])]
        segs = conform(ch, src, work / "media" / p["id"], breaks)
        # map each break time to the segment that starts closest to it. Segment start
        # times carry the encoder's start offset (B-frame delay, ~2 frames), so allow 0.25 s.
        idx = []
        for b in breaks:
            i = min(range(len(segs)), key=lambda k: abs(segs[k]["start"] - b))
            if abs(segs[i]["start"] - b) <= 0.25 and 0 < i and i not in idx:
                idx.append(i)
            else:
                log(f"{p['id']}: break at {b}s ignored (no segment boundary near it)")
        bd = _norm_break_duration(p.get("break_duration", ch["ads"]["default_break_duration"]))
        cat["programs"][p["id"]] = {"title": p["title"], "segments": segs, "break_before_segment": idx,
                                    "break_duration": bd,
                                    "duration": round(sum(s["duration"] for s in segs), 3)}
        log(f"{p['id']}: {len(segs)} segments, breaks before segments {idx}")
    for a in ch["ad"]:
        src = ch.file(a["file"])
        if not src.exists():
            hint = "  ->  run: python scripts/fetch_amagi_ad.py" if "amagi" in a["id"].lower() else ""
            raise FileNotFoundError(f"ad '{a['id']}': file {src} not found (see [[ad]] in channel.toml){hint}")
        target = max(seg, round(duration(src) / seg) * seg)
        segs = conform(ch, src, work / "media" / "ads" / a["id"], [], target=float(target), video_timing=True)
        if len(segs) != target // seg or any(not math.isclose(s["duration"], seg, abs_tol=0.001) for s in segs):
            raise ValueError(f"ad {a['id']}: expected {target // seg} complete {seg}s video segments")
        cat["ads"][a["id"]] = {"advertiser": a.get("advertiser", a["id"]), "duration": target, "segments": segs}
        log(f"ad {a['id']}: {target}s, {len(segs)} segments")
    slate = ch.file(ch["slate"]["file"])
    segs = conform(ch, slate, work / "media" / "slate", [], video_timing=True)
    cat["slate"] = {"segments": segs, "duration": round(sum(s["duration"] for s in segs), 3)}
    max_break = max(
        [x for v in cat["programs"].values()
         for x in (v["break_duration"] if isinstance(v["break_duration"], list) else [v["break_duration"]])]
        + [0]
    )
    slots = max_break // seg
    if len(segs) < slots or any(not math.isclose(s["duration"], seg, abs_tol=0.001) for s in segs[:slots]):
        raise ValueError(f"slate needs {slots} complete {seg}s video segments for the longest break")
    (work / "catalog.json").write_text(json.dumps(cat, indent=1))
    return cat


def load_catalog(ch: Channel) -> dict:
    p = ch.work / "catalog.json"
    if not p.exists():
        raise FileNotFoundError(f"{p} missing: run `fastchan prepare` first")
    cat = json.loads(p.read_text())
    # channel.toml edited but `fastchan prepare` not re-run -> the catalog silently disagrees with the config
    # (new ads are unknown to the ad server, so breaks play no ads). Fail loudly instead.
    stale = [f"ad '{a['id']}' is not in the catalog" for a in ch["ad"] if a["id"] not in cat["ads"]]
    for prog in ch["program"]:
        c = cat["programs"].get(prog["id"])
        want = _norm_break_duration(prog.get("break_duration", ch["ads"]["default_break_duration"]))
        if c is None:
            stale.append(f"program '{prog['id']}' is not in the catalog")
        elif _norm_break_duration(c["break_duration"]) != want:
            stale.append(f"program '{prog['id']}' break is {c['break_duration']}s in the catalog but {want}s in channel.toml")
    if stale:
        raise ValueError("catalog is out of date vs channel.toml (" + "; ".join(stale) + "). Run `fastchan prepare` and start again.")
    return cat
