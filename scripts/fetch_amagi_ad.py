#!/usr/bin/env python3
"""Download the Amagi ad from YouTube and cut it into mychannel/assets/ad_amagi.mp4.

    python scripts/fetch_amagi_ad.py                      # download + cut 36 s -> 55 s
    python scripts/fetch_amagi_ad.py --start 40 --end 60  # different cut
    python scripts/fetch_amagi_ad.py --source clip.mp4    # skip the download, cut a local file

Needs yt-dlp (pip install yt-dlp) and ffmpeg/ffprobe on PATH. Afterwards run `fastchan prepare`
inside mychannel/ so the new ad is conformed and segmented like every other asset.
(`prepare` rounds the 19 s clip up to 20 s -- a multiple of the 4 s segment -- by holding the last frame.)
"""
from __future__ import annotations

import argparse
import importlib.util
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

URL = "https://www.youtube.com/watch?v=3eUBMLtTx0k"
ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / "mychannel" / "assets" / "ad_amagi.mp4"


def run(cmd: list[str]) -> None:
    print("+", " ".join(str(c) for c in cmd), flush=True)
    subprocess.run(cmd, check=True)


def ytdlp() -> list[str]:
    exe = shutil.which("yt-dlp")
    if exe:
        return [exe]
    if importlib.util.find_spec("yt_dlp"):
        return [sys.executable, "-m", "yt_dlp"]
    sys.exit("yt-dlp not found. Install it with:  pip install yt-dlp")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", default=URL)
    ap.add_argument("--start", type=float, default=36.0, help="cut start, seconds (default 36)")
    ap.add_argument("--end", type=float, default=55.0, help="cut end, seconds (default 55)")
    ap.add_argument("--source", type=Path, help="use this local video instead of downloading")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    a = ap.parse_args()
    if a.end <= a.start:
        sys.exit("--end must be greater than --start")
    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            sys.exit(f"{tool} not found on PATH")

    with tempfile.TemporaryDirectory() as tmp:
        if a.source:
            src = a.source
        else:
            run([*ytdlp(), "-f", "bv*[height<=720]+ba/b", "--merge-output-format", "mp4",
                 "-o", str(Path(tmp) / "source.%(ext)s"), a.url])
            found = sorted(Path(tmp).glob("source.*"))
            if not found:
                sys.exit("download failed: no file produced")
            src = found[0]
        a.out.parent.mkdir(parents=True, exist_ok=True)
        # -ss before -i + re-encode = frame-accurate cut
        run(["ffmpeg", "-hide_banner", "-v", "error", "-y", "-ss", f"{a.start}", "-i", str(src),
             "-t", f"{a.end - a.start}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
             "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", str(a.out)])

    d = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(a.out)],
                       capture_output=True, text=True, check=True).stdout.strip()
    print(f"\nwrote {a.out}  ({float(d):.1f} s)\nnext:  cd mychannel && fastchan prepare && fastchan serve")


if __name__ == "__main__":
    main()
