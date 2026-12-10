#!/usr/bin/env python3
"""Make the four 4 s colour ads that mychannel/channel.toml expects.

    python scripts/make_color_ads.py

Writes mychannel/assets/ad_laptop_orange.mp4, ad_laptop_purple.mp4,
ad_mobile_green.mp4 and ad_mobile_blue.mp4 (solid colour + beep, 640x360@25).
Afterwards: cd mychannel && fastchan prepare && fastchan serve
"""
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "mychannel" / "assets"
W, H, R, D = 640, 360, 25, 4
ADS = {  # file stem: (colour, beep Hz)
    "ad_laptop_orange": ("orange", 880),
    "ad_laptop_purple": ("purple", 990),
    "ad_mobile_green": ("green", 660),
    "ad_mobile_blue": ("blue", 770),
}

if not shutil.which("ffmpeg"):
    sys.exit("ffmpeg not found on PATH")
OUT.mkdir(parents=True, exist_ok=True)
for stem, (colour, hz) in ADS.items():
    out = OUT / f"{stem}.mp4"
    subprocess.run(["ffmpeg", "-hide_banner", "-v", "error", "-y",
                    "-f", "lavfi", "-i", f"color={colour}:size={W}x{H}:rate={R}:duration={D}",
                    "-f", "lavfi", "-i", f"sine=frequency={hz}:sample_rate=48000:duration={D}:beep_factor=4",
                    "-shortest", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", str(out)], check=True)
    print("wrote", out)
print("next:  cd mychannel && fastchan prepare && fastchan serve")
