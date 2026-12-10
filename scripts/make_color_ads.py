#!/usr/bin/env python3
"""Make the four 4 s colour ads that mychannel/channel.toml expects.

    python scripts/make_color_ads.py

Writes mychannel/assets/ad_laptop_orange.mp4, ad_laptop_purple.mp4,
ad_mobile_green.mp4 and ad_mobile_blue.mp4 (640x360@25 with "laptop AD" or
"mobile AD" rendered into the video + beep).
Afterwards: cd mychannel && fastchan prepare && fastchan serve
"""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "mychannel" / "assets"
W, H, R, D = 640, 360, 25, 4
ADS = {  # file stem: (rgb, beep Hz, overlay label)
    "ad_laptop_orange": ((255, 165, 0), 880, "laptop AD"),
    "ad_laptop_purple": ((128, 0, 128), 990, "laptop AD"),
    "ad_mobile_green": ((0, 128, 0), 660, "mobile AD"),
    "ad_mobile_blue": ((0, 0, 255), 770, "mobile AD"),
}

# 5x9 bitmap glyphs (rows 0..1 ascenders, 2..6 x-height, 7..8 descenders) so
# text renders reliably even when FFmpeg is built without libfreetype/drawtext.
FONT: dict[str, tuple[str, ...]] = {
    " ": (".....", ".....", ".....", ".....", ".....", ".....", ".....", ".....", "....."),
    "A": ("..#..", ".#.#.", "#...#", "#...#", "#####", "#...#", "#...#", ".....", "....."),
    "D": ("####.", "#...#", "#...#", "#...#", "#...#", "#...#", "####.", ".....", "....."),
    "a": (".....", ".....", ".###.", "....#", ".####", "#...#", ".####", ".....", "....."),
    "b": ("#....", "#....", "####.", "#...#", "#...#", "#...#", "####.", ".....", "....."),
    "e": (".....", ".....", ".###.", "#...#", "#####", "#....", ".####", ".....", "....."),
    "i": ("..#..", ".....", ".##..", "..#..", "..#..", "..#..", ".###.", ".....", "....."),
    "l": (".##..", "..#..", "..#..", "..#..", "..#..", "..#..", ".###.", ".....", "....."),
    "m": (".....", ".....", "##.#.", "#.#.#", "#.#.#", "#.#.#", "#...#", ".....", "....."),
    "o": (".....", ".....", ".###.", "#...#", "#...#", "#...#", ".###.", ".....", "....."),
    "p": (".....", ".....", "####.", "#...#", "#...#", "#...#", "####.", "#....", "#...."),
    "t": ("..#..", "..#..", "#####", "..#..", "..#..", "..#.#", "...#.", ".....", "....."),
}


def render_ppm(path: Path, bg: tuple[int, int, int], label: str) -> None:
    """Write a 640x360 PPM frame with `label` centered inside a dark badge."""
    scale = 8
    gw, gh, gap = 5 * scale, 9 * scale, 1 * scale
    tw = len(label) * gw + max(0, len(label) - 1) * gap
    x0, y0 = (W - tw) // 2, (H - gh) // 2
    bx0, by0, bx1, by1 = x0 - 36, y0 - 22, x0 + tw + 36, y0 + gh + 22
    dark = tuple(int(c * 0.22) for c in bg)

    buf = bytearray(bg) * (W * H)
    for y in range(by0, by1):
        row = y * W * 3
        for x in range(bx0, bx1):
            c = (240, 240, 240) if (y - by0 < 2 or by1 - y <= 2 or x - bx0 < 2 or bx1 - x <= 2) else dark
            i = row + x * 3
            buf[i:i + 3] = bytes(c)

    for idx, ch in enumerate(label):
        glyph = FONT[ch]
        gx = x0 + idx * (gw + gap)
        for gy_i, bits in enumerate(glyph):
            for gx_i, bit in enumerate(bits):
                if bit != "#":
                    continue
                px, py = gx + gx_i * scale, y0 + gy_i * scale
                for yy in range(py, py + scale):
                    row = yy * W * 3
                    for xx in range(px, px + scale):
                        i = row + xx * 3
                        buf[i:i + 3] = b"\xff\xff\xff"

    path.write_bytes(f"P6\n{W} {H}\n255\n".encode("ascii") + buf)


if not shutil.which("ffmpeg"):
    sys.exit("ffmpeg not found on PATH")
OUT.mkdir(parents=True, exist_ok=True)
with tempfile.TemporaryDirectory() as tmp:
    tmp_dir = Path(tmp)
    for stem, (rgb, hz, label) in ADS.items():
        ppm = tmp_dir / f"{stem}.ppm"
        render_ppm(ppm, rgb, label)
        out = OUT / f"{stem}.mp4"
        subprocess.run(["ffmpeg", "-hide_banner", "-v", "error", "-y",
                        "-loop", "1", "-framerate", str(R), "-i", str(ppm),
                        "-f", "lavfi", "-i", f"sine=frequency={hz}:sample_rate=48000:duration={D}:beep_factor=4",
                        "-t", str(D), "-shortest", "-c:v", "libx264", "-preset", "ultrafast",
                        "-pix_fmt", "yuv420p", "-c:a", "aac", str(out)], check=True)
        print("wrote", out)
print("next:  cd mychannel && fastchan prepare && fastchan serve")
