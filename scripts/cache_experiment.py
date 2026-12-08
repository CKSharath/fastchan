"""Compare proxy and origin traffic for 50 simulated viewers of each feed."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
from pathlib import Path
import re
import socket
import subprocess
from tempfile import TemporaryDirectory
import time
from urllib.parse import urljoin
from urllib.request import urlopen

from fastchan.config import load
from fastchan.media import load_catalog
from fastchan.monitor import parse
from fastchan.timeline import build
from scripts.check_channel import origin, phased_origin, save_json


@contextmanager
def proxy(nginx, upstream, directory):
    with socket.socket() as reserve:
        reserve.bind(("127.0.0.1", 0))
        port = reserve.getsockname()[1]
    directory.joinpath("logs").mkdir()
    directory.joinpath("temp").mkdir()
    directory.joinpath("nginx.conf").write_text(f"""
daemon off;
master_process off;
error_log logs/error.log warn;
pid logs/nginx.pid;
events {{ worker_connections 512; }}
http {{
  log_format counts '$uri|$status|$upstream_cache_status|$upstream_addr';
  access_log logs/access.log counts;
  proxy_cache_path cache levels=1:2 keys_zone=fastchan:10m max_size=100m inactive=5m;
  server {{
    listen 127.0.0.1:{port};
    location = /ready {{ access_log off; return 204; }}
    location / {{
      proxy_pass {upstream};
      proxy_cache fastchan;
      proxy_cache_key $request_uri;
      proxy_cache_valid 200 1m;
      proxy_cache_lock on;
    }}
  }}
}}
""", encoding="utf-8")
    process = subprocess.Popen([nginx, "-p", directory.as_posix() + "/", "-c", "nginx.conf"])
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(50):
            try:
                urlopen(base + "/ready", timeout=1).close()
                break
            except OSError:
                if process.poll() is not None:
                    raise RuntimeError(f"Nginx exited with status {process.returncode}")
                time.sleep(0.1)
        else:
            raise RuntimeError("Nginx did not start")
        yield base
    finally:
        process.terminate()
        process.wait(timeout=10)


def viewer(base, feed, number, seconds):
    def fetch(uri):
        with urlopen(urljoin(base, uri), timeout=12) as result:
            return result.read()

    time.sleep(number * 0.025)
    url = f"/{feed}/live.m3u8"
    if feed != "channel":
        url += f"?session={feed}-{number}&geo=IN&device=mobile"
    seen_segments = set()
    seen_assets = set()
    start = time.monotonic()
    poll = 0
    while time.monotonic() - start < seconds:
        text = fetch(url).decode("utf-8")
        playlist = parse(text, base + url)
        for i, segment in enumerate(playlist.segs):
            sequence = playlist.media_seq + i
            if sequence not in seen_segments:
                fetch(segment["uri"])
                seen_segments.add(sequence)
        for asset_list in re.findall(r'X-ASSET-LIST="([^"]+)"', text):
            if asset_list in seen_assets:
                continue
            seen_assets.add(asset_list)
            for asset in json.loads(fetch(asset_list))["ASSETS"]:
                asset_url = urljoin(base, asset["URI"])
                ad = parse(fetch(asset_url).decode("utf-8"), asset_url)
                for segment in ad.segs:
                    fetch(segment["uri"])
        poll += 1
        time.sleep(max(0, start + 2 * poll - time.monotonic()))


def summarize(log):
    grouped = defaultdict(Counter)
    for line in log.splitlines():
        uri, status, cache, upstream = line.split("|")
        if uri == "/sgai/assets.json":
            group = "asset_list"
        elif uri.startswith("/vod/ad/"):
            group = "ad_playlist"
        elif uri.startswith("/ssai/ad/"):
            group = "viewer_ad_segment"
        elif uri.endswith(".m3u8"):
            group = "live_playlist"
        else:
            group = "shared_media_segment"
        grouped[group].update(["requests", cache.lower()])
        if upstream != "-":
            grouped[group]["origin_requests"] += 1
        if status != "200":
            grouped[group]["errors"] += 1
    return {
        group: {**count, "hit_rate": round(count["hit"] / count["requests"], 4)}
        for group, count in sorted(grouped.items())
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--nginx", default="nginx")
    parser.add_argument("--seconds", type=int, default=24)
    args = parser.parse_args()
    output = args.out.resolve()
    output.mkdir(parents=True, exist_ok=True)
    version = subprocess.run([args.nginx, "-v"], text=True, capture_output=True, check=True).stderr.strip()
    ch = load(args.config)
    cat = load_catalog(ch)
    tl = build(ch, cat)
    results = {}
    for feed in ("channel", "ssai", "sgai"):
        with TemporaryDirectory(prefix="fastchan-nginx-") as directory:
            work = Path(directory)
            app = phased_origin(ch, cat, tl)
            with origin(app) as upstream, proxy(args.nginx, upstream, work) as base:
                with ThreadPoolExecutor(max_workers=50) as pool:
                    list(pool.map(lambda number: viewer(base, feed, number, args.seconds), range(50)))
            log = work.joinpath("logs/access.log").read_text(encoding="utf-8")
            output.joinpath(f"{feed}-access.log").write_text(log, encoding="utf-8")
            results[feed] = summarize(log)
            print(feed, results[feed], flush=True)
    save_json(output / "summary.json", {"nginx": version, "viewers": 50, "poll_interval_s": 2,
                                        "seconds_per_viewer": args.seconds, "feeds": results})


if __name__ == "__main__":
    main()
