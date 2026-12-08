"""fastchan command line."""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import __version__, scte35
from .config import EXAMPLE, load
from .epg import listings, xmltv


def _ctx(a):
    from .media import load_catalog
    from .timeline import build
    ch = load(a.config)
    cat = load_catalog(ch)
    return ch, cat, build(ch, cat)


def cmd_init(a) -> int:
    root = Path(a.dir)
    root.mkdir(parents=True, exist_ok=True)
    cfg = root / "channel.toml"
    if cfg.exists() and not a.force:
        print(f"{cfg} exists (use --force)", file=sys.stderr)
        return 1
    cfg.write_text(EXAMPLE)
    (root / ".gitignore").write_text(".fastchan/\nassets/\n")
    if a.demo:
        from .media import make_demo
        make_demo(load(cfg), a.program_seconds)
    print(json.dumps({"channel": str(root.resolve()), "demo_assets": a.demo}))
    return 0


def cmd_prepare(a) -> int:
    from .media import prepare
    from .timeline import build
    ch = load(a.config)
    t = time.monotonic()
    cat = prepare(ch, log=lambda m: print(m, file=sys.stderr))
    tl = build(ch, cat)
    print(json.dumps({"catalog": str(ch.work / "catalog.json"), "seconds": round(time.monotonic() - t, 1),
                      "loop_duration_s": round(tl.loop_duration, 3), "segments_per_loop": tl.n,
                      "breaks_per_loop": tl.breaks_per_loop, "target_duration": tl.seg_target}))
    return 0


def cmd_epg(a) -> int:
    ch, cat, tl = _ctx(a)
    now = time.time()
    if a.xml:
        sys.stdout.write(xmltv(ch, tl, now, a.hours))
    else:
        from .hls import iso
        for it in listings(ch, tl, now, a.hours):
            print(f"{iso(it['start'])}  {iso(it['stop'])}  {it['title']}")
    return 0


def cmd_serve(a) -> int:
    from .server import App, serve
    ch, cat, tl = _ctx(a)
    httpd = serve(App(ch, cat, tl), a.host, a.port)
    print(f"fastchan: http://localhost:{a.port}/  (player)  | house /channel/live.m3u8 | SSAI /ssai/live.m3u8 | "
          f"SGAI /sgai/live.m3u8 | /epg.xml | /status", file=sys.stderr)
    if a.duration:
        threading.Timer(a.duration, httpd.shutdown).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


def cmd_monitor(a) -> int:
    from .monitor import monitor
    rep = monitor(a.url, a.seconds, fetch_segments=not a.no_fetch,
                  log=(lambda m: print(m, file=sys.stderr)) if a.verbose else None)
    print(json.dumps(rep, indent=1))
    return 0 if rep["ok"] else 3


def cmd_record(a) -> int:
    # Short ad assets can reset the TS clock by less than FFmpeg's 10 s default.
    # Normalize those jumps before applying the output duration limit.
    cmd = ["ffmpeg", "-hide_banner", "-v", "error", "-y", "-dts_delta_threshold", "0.5",
           "-live_start_index", "-3", "-i", a.url, "-t", str(a.seconds), "-c", "copy", a.output]
    r = subprocess.run(cmd)
    if r.returncode == 0:
        d = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", a.output],
                           capture_output=True, text=True).stdout.strip()
        print(json.dumps({"output": a.output, "duration": float(d or 0)}))
    return r.returncode


def cmd_scte35(a) -> int:
    if a.action == "decode":
        print(json.dumps(scte35.decode(a.value).to_dict(), indent=1))
    else:
        b = scte35.splice_insert(a.event_id, a.action == "out", pts=None if a.pts is None else int(a.pts * 90000),
                                 duration=a.duration if a.action == "out" else None)
        print(json.dumps({"hex": scte35.to_hex(b), "base64": scte35.to_b64(b)}))
    return 0


def cmd_doctor(a) -> int:
    ok = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
    print(f"fastchan {__version__}; ffmpeg: {shutil.which('ffmpeg') or 'MISSING'}; ffprobe: {shutil.which('ffprobe') or 'MISSING'}")
    return 0 if ok else 1


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="fastchan", description="FAST channel: playout, SCTE-35, SSAI, SGAI, EPG")
    p.add_argument("--version", action="version", version=__version__)
    p.add_argument("-c", "--config", default="channel.toml")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("init", help="create a channel folder")
    i.add_argument("dir")
    i.add_argument("--demo", action="store_true", help="generate demo programmes, ads and slate with FFmpeg")
    i.add_argument("--program-seconds", type=float, default=60)
    i.add_argument("--force", action="store_true")
    i.set_defaults(fn=cmd_init)
    sub.add_parser("prepare", help="detect breaks, conform + segment all assets, write catalog").set_defaults(fn=cmd_prepare)
    e = sub.add_parser("epg", help="print the programme guide")
    e.add_argument("--hours", type=float, default=3)
    e.add_argument("--xml", action="store_true", help="XMLTV output")
    e.set_defaults(fn=cmd_epg)
    s = sub.add_parser("serve", help="run the origin (player at /)")
    s.add_argument("--host", default="0.0.0.0")
    s.add_argument("--port", type=int, default=8090)
    s.add_argument("--duration", type=float, help="stop after N seconds")
    s.set_defaults(fn=cmd_serve)
    m = sub.add_parser("monitor", help="check a live HLS playlist for N seconds")
    m.add_argument("url")
    m.add_argument("--seconds", type=float, default=60)
    m.add_argument("--no-fetch", action="store_true", help="do not download segments")
    m.set_defaults(fn=cmd_monitor)
    r = sub.add_parser("record", help="record a live playlist to a file with FFmpeg")
    r.add_argument("url")
    r.add_argument("output")
    r.add_argument("--seconds", type=float, default=60)
    r.set_defaults(fn=cmd_record)
    sc = sub.add_parser("scte35", help="decode or encode SCTE-35 splice_insert")
    sc.add_argument("action", choices=["decode", "out", "in"])
    sc.add_argument("value", nargs="?", help="hex (0xFC...) or base64 for decode")
    sc.add_argument("--event-id", type=int, default=1)
    sc.add_argument("--pts", type=float, help="splice time in seconds (omit = immediate)")
    sc.add_argument("--duration", type=float, default=30.0)
    sc.set_defaults(fn=cmd_scte35)
    sub.add_parser("doctor", help="check ffmpeg/ffprobe").set_defaults(fn=cmd_doctor)
    a = p.parse_args(argv)
    try:
        return a.fn(a)
    except (ValueError, FileNotFoundError, KeyError) as e:
        print(f"error: {e}", file=sys.stderr)
        if a.verbose:
            raise
        return 1


if __name__ == "__main__":
    sys.exit(main())
