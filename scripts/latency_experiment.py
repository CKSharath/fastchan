"""Measure fresh-player startup and programme-date-time latency in Chrome."""

import argparse
import csv
import json
from pathlib import Path
import re
from statistics import median
from tempfile import NamedTemporaryFile, TemporaryDirectory

from playwright.sync_api import sync_playwright

from fastchan.config import load
from fastchan.media import prepare
from fastchan.server import App
from fastchan.timeline import build
from scripts.browser_checks import CDN
from scripts.check_channel import origin, save_json


def measure(browser, base, script):
    context = browser.new_context()
    try:
        if script:
            context.route(CDN, lambda route: route.fulfill(path=script, content_type="application/javascript"))
        page = context.new_page()
        page.add_init_script("""(() => {
          window.measurement = new Promise((resolve) => {
            document.addEventListener('playing', (event) => {
              const v = event.target;
              if (v.tagName !== 'VIDEO') return;
              const request = performance.getEntriesByName(location.origin + '/channel/live.m3u8')[0];
              const startup = request ? performance.now() - request.startTime : null;
              v.requestVideoFrameCallback(() => {
                const pdt = hls.playingDate;
                resolve({startup_ms: startup, latency_ms: pdt ? Date.now() - +pdt : null});
              });
            }, {capture: true, once: true});
          });
        })()""")
        page.goto(base, wait_until="load")
        page.wait_for_function("document.querySelector('video').currentTime > 0.1", timeout=25000)
        result = page.evaluate("window.measurement")
        assert result["startup_ms"] is not None and result["latency_ms"] is not None and result["latency_ms"] >= 0, result
        return result
    finally:
        context.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--hls-script", type=Path)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    config = args.config.read_text(encoding="utf-8")
    rows = []
    with TemporaryDirectory(prefix="fastchan-latency-") as directory, sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        version = browser.version
        for segment in (2, 4, 6):
            text = re.sub(r"(?m)^work_dir\s*=.*$", f'work_dir = {json.dumps((Path(directory) / str(segment)).as_posix())}', config)
            text = re.sub(r"(?m)^segment_duration\s*=.*$", f"segment_duration = {segment}", text)
            with NamedTemporaryFile(mode="w", encoding="utf-8", suffix=".toml", dir=args.config.resolve().parent,
                                    delete=False) as file:
                file.write(text)
            temp_config = Path(file.name)
            try:
                ch = load(temp_config)
                cat = prepare(ch, log=lambda _: None)
            finally:
                temp_config.unlink()
            for window in (4, 6):
                ch["channel"]["window_segments"] = window
                app = App(ch, cat, build(ch, cat))
                app.ads.beacon_log = None
                with origin(app) as base:
                    for trial in range(1, 4):
                        result = measure(browser, base, args.hls_script)
                        rows.append({"segment_s": segment, "window_segments": window, "trial": trial, **result})
                print(f"{segment}s × {window}: three runs", flush=True)
        browser.close()
    with (args.out / "latency-trials.csv").open("w", newline="", encoding="utf-8") as file:
        csv_rows = csv.DictWriter(file, rows[0])
        csv_rows.writeheader()
        csv_rows.writerows(rows)
    summary = []
    for segment in (2, 4, 6):
        for window in (4, 6):
            group = [row for row in rows if (row["segment_s"], row["window_segments"]) == (segment, window)]
            summary.append({"segment_s": segment, "window_segments": window, **{
                key: {"median": median(values), "min": min(values), "max": max(values)}
                for key in ("startup_ms", "latency_ms") for values in [[row[key] for row in group]]
            }})
    save_json(args.out / "latency-summary.json", {"chrome": version, "trials_per_config": 3, "settings": summary})


if __name__ == "__main__":
    main()
